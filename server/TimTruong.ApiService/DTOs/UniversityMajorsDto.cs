using Core.Models;

namespace TimTruong.ApiService.DTOs;

/// <summary>
/// A major with its admission requirements for a university
/// </summary>
public record MajorWithRequirementsDto(
    int Id,
    string Name,
    string? Code,
    List<MajorYearDto> Years,
    List<AdmissionRequirementDto> AdmissionRequirements
);

/// <summary>
/// A major's per-year offering data (tuition, quota).
/// <c>TuitionFeeMax</c> is null for a concrete amount, set for a range.
/// </summary>
public record MajorYearDto(
    int Year,
    decimal? TuitionFeeMin,
    decimal? TuitionFeeMax,
    string? TuitionFeeUnit,
    int? EnrollmentQuota,
    string? Note,
    string? TuitionSourceUrl,
    string? QuotaSourceUrl
);

/// <summary>
/// The admission method a cutoff belongs to. Repeated on every requirement of the
/// method so the client needs no second lookup.
/// </summary>
public record AdmissionMethodDto(
    string Code,
    string Name,
    MethodCategory Category,
    decimal MaxScore,
    string Description,
    string? FormulaExpr,
    FormulaStatus FormulaStatus,
    string? SourceUrl
);

/// <summary>
/// An admission requirement entry. <c>QuickExam</c> is set only when the method's score
/// is directly comparable with what the quick search asks for (THPT total / ĐGNL score).
/// An empty <c>SubjectCombinations</c> means the cutoff applies to every combination.
/// </summary>
public record AdmissionRequirementDto(
    int Id,
    int Year,
    AdmissionMethodDto Method,
    ExamType? QuickExam,
    decimal? Score,
    List<SubjectCombination> SubjectCombinations,
    string? SourceUrl
);

/// <summary>
/// Response for GET /api/v1/universities/{id}/majors
/// </summary>
public record UniversityMajorsDto(
    int UniversityId,
    string UniversityName,
    string UniversityCode,
    List<MajorWithRequirementsDto> Majors
);
