using Microsoft.EntityFrameworkCore;
using Core.Models;
using TimTruong.ApiService.DataAccess;
using TimTruong.ApiService.DTOs;

namespace TimTruong.ApiService.Services;

/// <summary>
/// Service implementation for generating university and major recommendations
/// </summary>
public class RecommendationService : IRecommendationService
{
    private readonly ApplicationDbContext _context;
    private readonly ILogger<RecommendationService> _logger;

    public RecommendationService(ApplicationDbContext context, ILogger<RecommendationService> logger)
    {
        _context = context;
        _logger = logger;
    }

    public async Task<RecommendationResponse> GetRecommendationsAsync(RecommendationRequest request)
    {
        _logger.LogInformation(
            "Getting recommendations for {ExamType} with score {Score}",
            request.ExamType,
            request.Score);

        var formula = request.ExamType == ExamType.THPTQG ? StandardFormulas.Thpt : StandardFormulas.DgnlHcm;
        // Only filter by combo for THPT when one is supplied.
        var combo = request.ExamType == ExamType.THPTQG ? request.SubjectCombination : null;

        var matchingMajorIds = await FindMatchingMajorIdsAsync(formula, combo, request.Score);

        // Two queries (EF can't inline a shared projection nested in another projection):
        // one maps each matching major to its university, the other builds the full DTOs
        // via the shared MajorProjections.ToDto so the shape matches the majors endpoint.
        var matching = _context.Majors.Where(m => matchingMajorIds.Contains(m.Id));

        var majorUniversities = await matching
            .Select(m => new { MajorId = m.Id, University = m.University })
            .ToListAsync();

        var majorDtos = await matching
            .Select(MajorProjections.ToDto)
            .ToListAsync();

        var universityByMajorId = majorUniversities.ToDictionary(x => x.MajorId, x => x.University);

        var groupedByUniversity = majorDtos
            .GroupBy(dto => universityByMajorId[dto.Id].Id)
            .Select(g =>
            {
                var university = universityByMajorId[g.First().Id];
                return new UniversityRecommendation(
                    UniversityId: university.Id,
                    UniversityName: university.Name,
                    UniversityCode: university.Code,
                    UniversityType: university.Type.ToString(),
                    UniversityImageUrl: university.ImageUrl,
                    Majors: g.OrderBy(m => m.Name).ToList()
                );
            })
            .OrderBy(u => u.UniversityName)
            .ToList();

        _logger.LogInformation(
            "Found {UniversityCount} universities with {MajorCount} matching majors",
            groupedByUniversity.Count,
            majorDtos.Count);

        return new RecommendationResponse(groupedByUniversity);
    }

    /// <summary>
    /// A major qualifies when, for some method of its school that (a) uses the requested
    /// standard formula and (b) still exists in the school's latest known year, the most
    /// recent published cutoff is within the student's score.
    /// (b) stops a school that dropped a method (UIT moved from THPT to a composite in 2026)
    /// from being matched on the dropped method's old cutoffs. Older cutoffs are only used
    /// within the same method code, e.g. before this year's cutoffs are published.
    /// Comparing only the latest year avoids over-recommending on older, usually lower cutoffs.
    /// Done in memory: the cutoff table is small (thousands of rows).
    /// </summary>
    private async Task<List<int>> FindMatchingMajorIdsAsync(string formula, SubjectCombination? combo, decimal score)
    {
        var latestYearByUniversity = await _context.AdmissionMethods
            .GroupBy(am => am.UniversityId)
            .Select(g => new { UniversityId = g.Key, Year = g.Max(am => am.Year) })
            .ToDictionaryAsync(x => x.UniversityId, x => x.Year);

        var currentStandardMethods = (await _context.AdmissionMethods
                .Where(am => am.FormulaStatus == FormulaStatus.Verified && am.FormulaExpr == formula)
                .Select(am => new { am.UniversityId, am.Year, am.Code })
                .ToListAsync())
            .Where(am => latestYearByUniversity[am.UniversityId] == am.Year)
            .Select(am => (am.UniversityId, am.Code))
            .ToHashSet();

        var cutoffs = await _context.AdmissionRequirements
            .Where(r => r.Score != null
                && r.AdmissionMethod.FormulaStatus == FormulaStatus.Verified
                && r.AdmissionMethod.FormulaExpr == formula)
            .Select(r => new Cutoff(
                r.MajorId,
                r.AdmissionMethod.UniversityId,
                r.AdmissionMethod.Code,
                r.AdmissionMethod.Year,
                r.Score!.Value,
                r.SubjectCombinations))
            .ToListAsync();

        return MatchMajors(cutoffs, currentStandardMethods, combo, score);
    }

    /// <summary>A published cutoff of a method already known to use the requested formula.</summary>
    public record Cutoff(int MajorId, int UniversityId, string MethodCode, int Year, decimal Score, List<SubjectCombination> SubjectCombinations);

    /// <summary>
    /// Pure matching step of <see cref="FindMatchingMajorIdsAsync"/>. <paramref name="currentMethods"/>
    /// holds (UniversityId, MethodCode) of the methods offered in each school's latest year.
    /// </summary>
    public static List<int> MatchMajors(
        IEnumerable<Cutoff> cutoffs,
        IReadOnlySet<(int UniversityId, string MethodCode)> currentMethods,
        SubjectCombination? combo,
        decimal score) =>
        cutoffs
            .Where(c => currentMethods.Contains((c.UniversityId, c.MethodCode))
                && (combo == null || c.SubjectCombinations.Count == 0 || c.SubjectCombinations.Contains(combo.Value)))
            .GroupBy(c => (c.MajorId, c.MethodCode))
            .Where(g =>
            {
                var latestYear = g.Max(c => c.Year);
                return g.Where(c => c.Year == latestYear).Min(c => c.Score) <= score;
            })
            .Select(g => g.Key.MajorId)
            .Distinct()
            .ToList();
}
