namespace Core.Models;

/// <summary>
/// Formulas of the traditional methods, identical at every school. A method whose
/// <see cref="AdmissionMethod.FormulaExpr"/> equals one of these (and is Verified) is
/// directly comparable with a raw THPT combo total or ĐGNL HCM score.
/// Must match STANDARD_METHODS in etl/etl_methods.py.
/// </summary>
public static class StandardFormulas
{
    public const string Thpt = "thpt";
    public const string DgnlHcm = "dgnl";
}
