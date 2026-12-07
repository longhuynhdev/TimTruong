namespace Core.Models;

/// <summary>
/// Trust level of <see cref="AdmissionMethod.FormulaExpr"/>. Only <see cref="Verified"/>
/// formulas may be used to compute or recommend. Stored as integer; append only.
/// </summary>
public enum FormulaStatus
{
    None,
    Draft,
    Verified,
}
