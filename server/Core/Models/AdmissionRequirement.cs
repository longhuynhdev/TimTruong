using System.ComponentModel.DataAnnotations;

namespace Core.Models;

/// <summary>
/// A major's cutoff (điểm chuẩn) under one admission method. The year and the score
/// scale come from <see cref="AdmissionMethod"/>.
/// </summary>
public class AdmissionRequirement
{
    [Key]
    public int Id { get; set; }

    [Required]
    public int MajorId { get; set; }

    [Required]
    public int AdmissionMethodId { get; set; }

    /// <summary>
    /// Cutoff on the method's scale. Null means the method is offered for this major
    /// (known from the đề án) but the cutoff has not been published yet — e.g. a newly
    /// opened major, or before the admission season ends.
    /// </summary>
    public decimal? Score { get; set; }

    /// <summary>
    /// Combinations this cutoff applies to. Empty = every combination of the major
    /// (schools often publish one cutoff for all combos, and ĐGNL has none).
    /// </summary>
    public List<SubjectCombination> SubjectCombinations { get; set; } = [];

    /// <summary>
    /// Source page for this cutoff (the school's điểm chuẩn announcement).
    /// May be shared across many rows of the same school-year.
    /// </summary>
    [MaxLength(500)]
    public string? SourceUrl { get; set; }

    // Navigation properties
    public Major Major { get; set; } = null!;
    public AdmissionMethod AdmissionMethod { get; set; } = null!;
}
