namespace Core.Models;

/// <summary>
/// Display/filter grouping of an <see cref="AdmissionMethod"/>. Stored as integer:
/// keep the order stable and only append new members at the end.
/// </summary>
public enum MethodCategory
{
    Thpt,
    DgnlHcm,
    HocBa,
    TongHop,
    Other,
}
