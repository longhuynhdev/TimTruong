using System.ComponentModel.DataAnnotations;

namespace Core.Models;

/// <summary>
/// A score conversion table shared by schools, e.g. the VNU-HCM percentile table mapping
/// ĐGNL scores to THPT-equivalent scores. Formulas reference it by <see cref="Key"/>; the
/// year comes from the method using it.
/// </summary>
public class ConversionTable
{
    [Key]
    public int Id { get; set; }

    [Required]
    [MaxLength(100)]
    public string Key { get; set; } = string.Empty;

    [Required]
    public int Year { get; set; }

    /// <summary>JSON array of [x, y] pairs sorted by x; values in between are interpolated linearly.</summary>
    [Required]
    public string Points { get; set; } = "[]";

    [MaxLength(500)]
    public string? SourceUrl { get; set; }
}
