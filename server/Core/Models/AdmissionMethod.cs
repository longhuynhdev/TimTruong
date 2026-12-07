using System.ComponentModel.DataAnnotations;

namespace Core.Models;

/// <summary>
/// One admission method a university uses in one year (from its đề án), e.g. UIT 2026
/// "TONGHOP" on a 100-point scale. How the score is computed differs per school and per
/// year, so it is data here rather than an enum. Every cutoff of the method is on
/// <see cref="MaxScore"/>. Design: docs/ADMISSION_METHODS.md.
/// </summary>
public class AdmissionMethod
{
    [Key]
    public int Id { get; set; }

    [Required]
    public int UniversityId { get; set; }

    [Required]
    public int Year { get; set; }

    /// <summary>
    /// Stable across years while the method stays the same ("THPT" 2023–2025, "TONGHOP" 2026):
    /// trend charts and older-cutoff fallbacks only ever connect rows sharing a code.
    /// </summary>
    [Required]
    [MaxLength(50)]
    public string Code { get; set; } = string.Empty;

    /// <summary>Name as the school publishes it, e.g. "Phương thức 2 - Xét tuyển tổng hợp".</summary>
    [Required]
    [MaxLength(200)]
    public string Name { get; set; } = string.Empty;

    /// <summary>For display and filtering only; never used to compute a score.</summary>
    [Required]
    public MethodCategory Category { get; set; }

    [Required]
    public decimal MaxScore { get; set; }

    /// <summary>The formula in words, always present even when it cannot be computed.</summary>
    [Required]
    public string Description { get; set; } = string.Empty;

    /// <summary>Formula in the restricted expression language; null when not captured yet.</summary>
    public string? FormulaExpr { get; set; }

    public FormulaStatus FormulaStatus { get; set; }

    /// <summary>JSON array of worked examples: [{ "inputs": {...}, "expected": 85.4 }].</summary>
    public string? FormulaExamples { get; set; }

    [MaxLength(500)]
    public string? SourceUrl { get; set; }

    // Navigation properties
    public University University { get; set; } = null!;
    public ICollection<AdmissionRequirement> Requirements { get; set; } = new List<AdmissionRequirement>();
}
