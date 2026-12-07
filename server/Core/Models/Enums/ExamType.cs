
namespace Core.Models;

/// <summary>
/// Score a student types into the quick search: a THPT combo total or an ĐGNL HCM score.
/// Only matched against methods using <see cref="StandardFormulas"/>; it is no longer
/// stored on cutoffs (see <see cref="AdmissionMethod"/>).
/// </summary>
public enum ExamType
{
    THPTQG,
    ĐGNL
}
