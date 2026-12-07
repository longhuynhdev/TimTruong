using System.Linq.Expressions;
using Core.Models;
using TimTruong.ApiService.DTOs;

namespace TimTruong.ApiService.Services;

/// <summary>
/// Shared EF-translatable projections for <see cref="Major"/>, so the majors
/// listing and the recommendation endpoint produce the exact same shape.
/// Use at the top level of a query (e.g. <c>_context.Majors.Select(MajorProjections.ToDto)</c>);
/// EF Core cannot inline a referenced expression when nested inside another projection.
/// </summary>
public static class MajorProjections
{
    /// <summary>
    /// Projects a major with its full per-year offering data and every admission
    /// requirement (all years, combos and methods). Years and requirements are
    /// ordered newest-first, matching how schools publish điểm chuẩn.
    /// </summary>
    public static readonly Expression<Func<Major, MajorWithRequirementsDto>> ToDto = m => new MajorWithRequirementsDto(
        m.Id,
        m.Name,
        m.Code,
        m.Years
            .OrderByDescending(my => my.Year)
            .Select(my => new MajorYearDto(
                my.Year,
                my.TuitionFeeMin,
                my.TuitionFeeMax,
                my.TuitionFeeUnit.HasValue ? my.TuitionFeeUnit.Value.ToString() : null,
                my.EnrollmentQuota,
                my.Note,
                my.TuitionSourceUrl,
                my.QuotaSourceUrl
            ))
            .ToList(),
        m.AdmissionRequirements
            .OrderByDescending(r => r.AdmissionMethod.Year)
            .ThenBy(r => r.AdmissionMethod.Code)
            .Select(r => new AdmissionRequirementDto(
                r.Id,
                r.AdmissionMethod.Year,
                new AdmissionMethodDto(
                    r.AdmissionMethod.Code,
                    r.AdmissionMethod.Name,
                    r.AdmissionMethod.Category,
                    r.AdmissionMethod.MaxScore,
                    r.AdmissionMethod.Description,
                    r.AdmissionMethod.FormulaExpr,
                    r.AdmissionMethod.FormulaStatus,
                    r.AdmissionMethod.SourceUrl
                ),
                r.AdmissionMethod.FormulaStatus != FormulaStatus.Verified ? null
                    : r.AdmissionMethod.FormulaExpr == StandardFormulas.Thpt ? ExamType.THPTQG
                    : r.AdmissionMethod.FormulaExpr == StandardFormulas.DgnlHcm ? ExamType.ĐGNL
                    : null,
                r.Score,
                r.SubjectCombinations,
                r.SourceUrl
            ))
            .ToList()
    );
}
