# Admission Methods & Scoring Formulas — Design

Status: **Phase 1 implemented** (method model, ETL, UI, quick-mode recommendations). Phases 2–3 proposed.
Supersedes the `ExamType` (THPTQG / ĐGNL) model; `ExamType` now only names the quick-search input.

## 1. Problem

`AdmissionRequirement.ExamType` assumes every cutoff is either a THPT combo total (/30) or a raw
ĐGNL HCM score (/1200). Since 2026 this no longer holds:

- All VNU-HCM member schools (UIT, HCMUS, QSY, HCMUT, UEL, HCMIU, …) admit **only** through a
  composite method ("xét tuyển tổng hợp"): `w1·THPT + w2·ĐGNL + w3·học bạ + bonus + priority`,
  normalized to a 100-point scale. Weights, normalization and edge-case rules differ per school.
- Other schools (e.g. STU) still run several separate methods, each with its own cutoff and scale,
  including học bạ and "học bạ + THPT" combinations.

Consequences for the current code:

- Composite cutoffs cannot be stored at all (the extraction prompt drops them).
- `RecommendationService` falls back to the latest year that has a cutoff for the requested exam
  type, so UIT is matched on its 2025 THPT cutoff although UIT no longer uses that method.
- A row with `SubjectCombination = null` ("same cutoff for every combo") never matches when the
  student picks a combo.
- `MaxScore` is not stored; `MajorScoreChart` labels every non-THPT series "Đánh giá năng lực".

An extra enum value (`TongHop`) does not fix this: a label cannot say *how* a school computes its
score. The computation must be **data**, attached to a school, a year and a method.

## 2. Observed formulas (2026)

| School | Formula | Source |
|---|---|---|
| HCMUS PT2 | `HL = max(0.8·THPT + 0.2·HB, 0.8·conv(ĐGNL) + 0.2·HB)` on /30; ĐGNL converted with the VNU-HCM percentile table (linear interpolation); THPT and HB combos chosen independently (best one); bonus ≤ 1.5, shrinking above 28.5; priority shrinking above 22.5; published as `×100/30`; per-major eligibility thresholds | official |
| UIT | 47.5% THPT + 47.5% ĐGNL + 5% HB on /100; missing ĐGNL replaced by a converted value | secondary |
| HCMUT | 70% ĐGNL + 20% THPT + 10% HB on /100 (possibly Math ×2) | secondary |
| UEL (draft) | with ĐGNL 20/30/50, without ĐGNL 50/50 | secondary |
| STU | five separate methods (PT01.01, PT01.02 học bạ; PT02 THPT; PT03 ĐGNL; PT04 học bạ + THPT) | official |

Common shape: weighted sum of normalized components + bonus + priority. Differences: weights,
normalization (linear vs. percentile table), missing-component policy (max / substitute /
alternative formula), combo selection, per-major thresholds. Fixed weight columns cannot express
HCMUS, so formulas are expressions.

## 3. Concepts

```
① Score components   national, closed, rarely change   → defined in code
② Method + formula    per university × year              → data
③ Cutoff              per major × method (× combos)      → data, on the method's scale
```

- **Category** (`THPT`, `DGNL_HCM`, `HOC_BA`, `TONG_HOP`, `OTHER`, extendable) is for display and
  filtering only. It never drives computation.
- **Method code** is stable across years for the same method (`THPT` 2023–2025, `TONGHOP` 2026).
  It is the lineage key: charts connect points only within one code, and fallbacks to an older
  cutoff are allowed only within one code.
- Traditional THPT / ĐGNL methods are just trivial formulas (`thpt`, `dgnl`), provided as
  **standard templates** so they are written once, not per school.

## 4. Database schema

```
AdmissionMethods                                   (new)
  Id
  UniversityId, Year
  Code             varchar(50)   stable across years (lineage)
  Name             varchar(200)  as published, e.g. "Phương thức 2 - Xét tuyển tổng hợp"
  Category         enum
  MaxScore         decimal       scale of every cutoff of this method
  Description      text          formula in words; always required
  FormulaExpr      text null     see §6
  FormulaStatus    enum          None | Draft | Verified
  FormulaExamples  jsonb null    [{ inputs: {...}, expected: 85.40 }]
  SourceUrl        varchar(500)
  UNIQUE (UniversityId, Year, Code)

AdmissionRequirements                              (changed)
  Id, MajorId
  AdmissionMethodId                 replaces ExamType; year comes from the method
  SubjectCombinations int[]         empty = every combo of the major
  Score decimal null                null = method offered (from đề án), cutoff not published yet
  SourceUrl
  UNIQUE (MajorId, AdmissionMethodId, SubjectCombinations)

ConversionTables                                   (new, shared across schools)
  Id
  Key              e.g. "DHQG-HCM_DGNL-THPT" (file name; the year is a separate column)
  Year
  Points           jsonb   [[x, y], ...] sorted by x, linear interpolation between points
  SourceUrl
```

A major's admission methods are known from the đề án (spring) before cutoffs (August), so
`Score = null` rows keep their current meaning.

## 5. ETL files

```
etl/data/_shared/conversion_tables/{Year}/{Key}.toml          source, points = [[x, y], ...]
etl/data/schools/{Code}-{Short}/methods/{Year}.toml           new: one per school-year
etl/data/schools/{Code}-{Short}/admissions/{Year}/*.csv        changed columns
```

Methods use TOML (read by Python's built-in `tomllib`, stricter than YAML) because formulas span
lines and carry examples; cutoffs stay CSV.

```toml
# etl/data/schools/QST-HCMUS/methods/2026.toml
[[methods]]
code = "TONGHOP"
name = "Phương thức 2 - Xét tuyển tổng hợp"
category = "TONG_HOP"
max_score = 100
source = "https://tuyensinh.hcmus.edu.vn/2026-thong-bao-ve-phuong-thuc-xet-tuyen-2/"
description = """
Học lực = max(0,8×THPT + 0,2×Học bạ ; 0,8×ĐGNL quy đổi + 0,2×Học bạ), thang 30.
Điểm xét = Học lực + Điểm cộng (≤ 1,5) + Ưu tiên; công bố ×100/30.
"""

[methods.formula]
status = "draft"
expr = """
min(30, best(0.8*thpt + 0.2*hb,
             0.8*convert("DHQG-HCM_DGNL-THPT", dgnl) + 0.2*hb) + bonus) * 100/30
"""
examples = [ { inputs = { thpt = 30, hb = 30, dgnl = 1200, bonus = 0 }, expected = 100 } ]

# Standard methods need no formula of their own:
[[methods]]
code = "THPT"
standard = "THPT"          # category THPT, max_score 30, expr "thpt", verified
```

Admissions CSV:

```
UniversityCode,MajorCode,MajorName,MethodCode,SubjectCombinations,Score,Note,SourceUrl
QST,7480107,Trí tuệ nhân tạo,TONGHOP,,95.60,,https://tuyensinh.hcmus.edu.vn/2026-diem-chuan/
QSC,7480101,Khoa học máy tính,THPT,A00;A01,27.5,,https://...
```

`SubjectCombinations` is `;`-separated; empty means every combo of the major. `MethodCode` must
exist in the same school-year's `methods/{Year}.toml`, otherwise the loader rejects the file.
2023–2025 CSVs are converted mechanically (`Method=THPTQG` → `THPT`, `ĐGNL` → `DGNL`, generated
`methods/{Year}.toml` with standard methods only).

`etl/data/sources.csv` gains a `MethodsStatus` column next to `MajorsStatus` / `AdmissionsStatus`.

## 6. Formula language

A whitelisted subset of arithmetic expressions. No attributes, indexing, lambdas, comparisons or
user-defined names.

**Grammar:** numbers, `+ - * /`, unary `-`, parentheses, calls to built-in functions, variables
from the vocabulary, string literals (table keys only).

**Variables** (combo-context variables are evaluated for one subject combination at a time):

| Variable | Meaning | Range |
|---|---|---|
| `thpt` | THPT exam total of the current combo | 0–30 |
| `hb` | sum over the combo's 3 subjects of the grade 10–12 yearly averages | 0–30 |
| `dgnl` | ĐGNL HCM total | 0–1200 |
| `thpt_<subject>`, `hb_<subject>` | per-subject scores (e.g. `thpt_toan`) | 0–10 |
| `bonus` | school bonus points, entered by the student | ≥ 0 |
| `uu_tien_level` | priority level from khu vực / đối tượng (Bộ GD&ĐT) | 0–2.75 |

The vocabulary grows only by code change (new national exam, new component), never per school.

**Built-ins:**

| Function | Semantics |
|---|---|
| `best(a, b, ...)` | max of the defined arguments; null if none defined |
| `coalesce(a, b, ...)` | first defined argument |
| `min(a, b)`, `max(a, b)` | as usual |
| `convert(key, x)` | piecewise-linear lookup in `ConversionTables[key]` of the method's year; error outside the table |
| `uu_tien30(total, level)` | Bộ GD&ĐT rule: `level` if `total < 22.5`, else `(30 − total) / 7.5 × level` |

**Missing inputs:** a missing variable is `null`, and arithmetic on `null` yields `null`. Missing-
data policies are therefore explicit: `best` (HCMUS), `coalesce` (UIT substitution, UEL
alternative formula), or a `null` result meaning "cannot compute" (never guessed).

**Combo selection:** for a cutoff row with a single combo, the formula is evaluated for that
combo. For a row covering several combos (or all), it is evaluated per combo and the maximum is
taken, which matches the published "tổ hợp có lợi nhất" rule.

**Single evaluator:** parsing and evaluation live in C# (`Core`), used by the API for both the
calculator and recommendations. Python ETL only loads the text and examples. A test project reads
every `methods/*.toml` directly and runs §7's checks, so `dotnet test` validates all data without
a database. Whether to use NCalc or a ~150-line own parser is decided by a small spike.

## 7. Correctness rules

1. **Closed vocabulary.** Unknown variables, functions or syntax fail at load / test time.
2. **Scale belongs to the method.** Cutoffs carry no scale; a 100-point composite can never be
   compared with a 30-point THPT total. A school publishing two scales (HCMUS /30 and /100) is
   stored on one; the /30 figure there is a rescale of the composite, **not** a THPT score.
3. **Automatic checks** for every formula:
   - its examples (prefer worked examples from the school's own documents);
   - all components at maximum → result equals `MaxScore`;
   - all components at zero → result is 0 (without bonus / priority);
   - if the school picks the most favourable option, adding a component never lowers the result.
4. **Status gate.** Only `Verified` formulas are used for calculation and recommendations.
   `Verified` requires passing checks **and** a human comparison with the official document.
   Formulas from secondary sources stay `Draft`. Unverified methods show description + source.
   Until the engine exists, `etl_methods.py` refuses `verified` for anything but standard methods.
5. **Lineage.** Recommendations use the methods of the latest year whose methods are known. A
   method without a cutoff in that year may fall back to an older cutoff **with the same code**
   only.

## 8. Recommendations

- **Quick mode** (current UI: category + score + combo): matches methods whose formula is a
  standard template (`THPT`, `DGNL`), following the lineage rule; a row matches a combo when its
  `SubjectCombinations` contains it or is empty.
- **Full mode** (later): the student enters per-subject THPT scores, học bạ averages, ĐGNL,
  priority level and bonus. Every `Verified` method is evaluated and compared with its cutoff.
  Results are labelled "ước tính" with the source link.
- Majors whose school only offers non-computable methods are listed separately with their
  description, not hidden and not guessed.

## 9. Roadmap

**Phase 1 — method model** (unblocks data entry) — *done*
- Migration: create `AdmissionMethods`; create standard `THPT` / `DGNL` methods for every
  (university, year) in the current data; move `ExamType` / `SubjectCombination` into
  `AdmissionMethodId` / `SubjectCombinations`; add `ConversionTables`.
- ETL: TOML methods loader, new admissions CSV format, converter for 2023–2025 files, extraction
  prompt that keeps every method.
- API / client: cutoffs grouped by method with scale, description and source; chart series per
  method code; quick-mode recommendations with the lineage rule and the combo fix.
- Formula text is captured as `Draft` while reading each đề án, so each document is read once.

**Phase 2 — formula engine**
- C# evaluator, built-ins, `dotnet test` over all TOML files.
- Per-school score calculator; full-mode recommendations on `Verified` formulas.

**Phase 3 — only when data requires it**
- Per-major eligibility thresholds (`eligibility` boolean expression).
- Structured bonus rules (certificates, awards, priority schools).
- Per-major formula overrides on `AdmissionRequirements`.

## 10. Out of scope

- Edge-case rules inside a school's computation (e.g. HCMUS substituting missing grade-10 scores
  with Math): the calculator asks for the resulting numbers instead.
- Direct-admission methods (tuyển thẳng, ưu tiên xét tuyển) beyond a description.

## 11. Open questions

- Official weights for UIT, HCMUT, UEL and the other VNU-HCM schools (current figures are from
  secondary sources).
- Whether học bạ needs semester-level variables for any school.
- How non-VNU schools apply the Bộ GD&ĐT percentile tables; to be checked school by school.
- Rename `AdmissionRequirements` to `AdmissionCutoffs`? Clearer, but more churn.
- Evaluating formulas in C# means `dotnet test` needs a TOML reader (e.g. Tomlyn) in Phase 2.
