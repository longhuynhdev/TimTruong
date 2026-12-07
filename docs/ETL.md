# ETL — Command Reference

All commands run from `etl/` with [uv](https://docs.astral.sh/uv/) (Python 3.14). uv creates the venv automatically.

## 1. Pick the target database

Every script writes to the database in `etl/.env` (`POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DATABASE`, `POSTGRES_USER`, `POSTGRES_PASSWORD`). Copy `.env.example` to start.

> ⚠️ **Check `.env` before running.** Loaders sync the database to the CSVs, so rows missing from a CSV are **deleted** (see the table below). Pointing `.env` at a shared/production DB means you are editing production.

To hit the **local Aspire Postgres** without editing `.env`, override the variables in your shell (`.env` never overrides variables that are already set):

```shell
export POSTGRES_HOST=localhost POSTGRES_PORT=5432 POSTGRES_DATABASE=timtruongdb POSTGRES_USER=postgres
export POSTGRES_PASSWORD=$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.aspire/secrets/42e67c03-d051-4e37-8bd4-82c0acd10361/Development.json')))['Parameters:postgres-password'])")
```

(The AppHost must have run at least once so the container and password exist.)

## 2. Load data (CSV → DB)

Run in this order. Majors and methods look up universities by code; admissions need majors and methods.

| # | Command | Reads | Writes | Removes rows not in CSV |
|---|---------|-------|--------|-------------------------|
| 1 | `uv run etl_universities.py` | `data/_shared/universities.csv` | Universities | Universities |
| 2 | `uv run etl_campuses.py` | `data/_shared/campuses.csv` | Campuses (upsert by UniCode + Name, keeps Ids) | Campuses (their photos become general university photos) |
| 3 | `uv run etl_majors.py [TARGET ...]` | `data/schools/*/majors/{Year}/*-Majors-{Year}.csv` | Majors, MajorYears | MajorYears of that school/year |
| 4 | `uv run etl_conversion_tables.py` | `data/_shared/conversion_tables/{Year}/{Key}.toml` | ConversionTables | Tables without a file |
| 5 | `uv run etl_methods.py [TARGET ...]` | `data/schools/*/methods/{Year}.toml` | AdmissionMethods | Methods of that school/year missing from the file, unless they still have cutoffs |
| 6 | `uv run etl_admissions.py [TARGET ...]` | `data/schools/*/admissions/{Year}/*-Admissions-{Year}.csv` | AdmissionRequirements | Requirements of the file's majors under that school/year's methods |
| 7 | `uv run etl_dormitories.py` | `data/_shared/dormitories.csv` | Dormitories + links | Stale links, orphan dorms |
| 8 | `uv run etl_rankings.py` | `data/_shared/university_rankings.csv` | UniversityRankings | Orphan rankings |
| 9 | `uv run etl_images.py [--dry-run]` | `data/_shared/{university,dormitory}_images.csv` | R2 bucket, UniversityImages, DormitoryImages | All image rows not in CSV (R2 objects are kept) |

Every loader is idempotent (upsert), so re-running is safe.

> ⚠️ Scripts 1, 4, 7 and 8 take **no arguments**. Even `--help` runs them immediately. `etl_campuses.py` refuses arguments, and refuses to run when its CSV is empty but the DB has campuses.

A short Vietnamese run-order cheat sheet is in `etl/README.md`.

### Admission methods & cutoffs (`etl_methods.py`, `etl_admissions.py`)

Design and rationale: [`ADMISSION_METHODS.md`](ADMISSION_METHODS.md).

`data/schools/{Code}-{Short}/methods/{Year}.toml` lists every method the school uses that year
(from its đề án). Traditional methods are one line:

```toml
[[methods]]
standard = "THPT"        # or "DGNL"; optional: code = "...", source = "..."
```

Anything else (composite, học bạ, …) is written out. `code` must stay the same across years while
the method is unchanged: charts and recommendations only connect cutoffs sharing a code.

```toml
[[methods]]
code = "TONGHOP"
name = "Phương thức 2 - Xét tuyển tổng hợp"
category = "TONG_HOP"          # THPT | DGNL_HCM | HOC_BA | TONG_HOP | OTHER — display only
max_score = 100                # scale of every cutoff of this method
description = "Công thức bằng lời, theo văn bản của trường"
source = "https://..."

[methods.formula]              # optional
status = "draft"               # "verified" is refused until the formula engine exists
expr = "..."
examples = [ { inputs = { thpt = 30, hb = 30, dgnl = 1200, bonus = 0 }, expected = 100 } ]
```

An invalid file is not loaded at all; the loader prints why.

Admissions CSV columns: `UniversityCode,MajorCode,MajorName,MethodCode,SubjectCombinations,Score,Note,SourceUrl`.

- `MethodCode` must be declared in the same school-year's `methods/{Year}.toml` and loaded first;
  otherwise the whole file is skipped.
- `SubjectCombinations`: combos separated by `;` (e.g. `A00;A01`). Empty = every combo of the
  major (one cutoff for all combos, or a method without combos).
- `Score` empty = method offered, cutoff not published yet.
- Within one major and method, rows may not share a combo, and an "every combo" row must be alone.

### Facility & dormitory photos (`etl_images.py`)

Photos are stored in Cloudflare R2 (public bucket behind a custom domain). The DB stores only the object key; the API builds the URL from `Storage:PublicBaseUrl` (`server/TimTruong.ApiService/appsettings.json`). The API never talks to R2.

1. Add a row per photo, in display order:
   - `data/_shared/university_images.csv`: `UniCode,CampusName,SourceUrl,Caption`. Leave `CampusName` empty for a general photo; otherwise it must match `Campuses.Name` of that university.
   - `data/_shared/dormitory_images.csv`: `DormitoryName,SourceUrl,Caption`. `DormitoryName` must match `dormitories.csv`.
2. `uv run etl_images.py --dry-run` downloads every `SourceUrl` into `data/_shared/images/` (git-ignored cache) and checks it. If a site blocks the download, the script prints a file name: save the photo yourself under that name and re-run.
3. `uv run etl_images.py` resizes (max 1600px) and converts to WebP, uploads new photos to `images/<content hash>.webp`, then replaces both tables with the CSV contents.

If any row fails, nothing is written to the DB. Needs `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` in `.env`, and it runs after `etl_universities.py`, `etl_campuses.py` and `etl_dormitories.py`.

## 3. Extract new data from images (image → CSV, Vision-LLM)

Use this when a school publishes a new admission plan (đề án) or a new list of cut-off scores (điểm chuẩn) as images.

1. For admissions, declare the school-year's methods first (`methods/{Year}.toml`, above): the
   model may only assign scores to those method codes.
2. Put the screenshots in the matching `images/` folder (git-ignored):
   - `data/schools/{Code}-{Short}/majors/{Year}/images/`
   - `data/schools/{Code}-{Short}/admissions/{Year}/images/`
3. Extract:
   ```shell
   uv run extract_majors.py QSC-UIT/2026 -s "<source url>"
   uv run extract_admissions.py QSC-UIT/2025 -s "<source url>"
   ```
4. Review the generated CSV. If any rows were flagged, a `*.review.md` file next to it lists them (also git-ignored). Fix the CSV by hand.
5. Load it with section 2 (`etl_majors.py`, or `etl_methods.py` then `etl_admissions.py`, with the same target).

Needs an LLM key in `.env`: `LLM_PROVIDER=gemini` + `GEMINI_API_KEY`, or `LLM_PROVIDER=openai` + `OPENAI_API_KEY`/`OPENAI_BASE_URL`/`OPENAI_MODEL` (any OpenAI-compatible endpoint).

### Extract flags

| Flag | Meaning |
|------|---------|
| `-s, --source-url URL` | Fill every row's source-URL column(s) |
| `--tuition-source-url URL` | *(majors only)* Overrides `-s` for `TuitionSourceUrl` |
| `--quota-source-url URL` | *(majors only)* Overrides `-s` for `QuotaSourceUrl` |
| `-n, --note "..."` | Extra instruction appended to the prompt for this run, e.g. `"cột cuối là ĐGNL, bỏ dòng Tổng"` |
| `-y, --yes` | Overwrite an existing CSV without asking |

## TARGET syntax

Used by `extract_*`, `etl_majors.py`, `etl_methods.py` and `etl_admissions.py`. Leave it out to process everything.

| Form | Scope |
|------|-------|
| `QSC-UIT` | All years of one school |
| `QSC-UIT/2026` or `QSC-UIT-2026` | One school, one year |
| `QSC-UIT QST-HCMUS/2025` | Several targets at once |

## Adding a new school

1. Add a row to `data/_shared/universities.csv` and run `etl_universities.py`.
2. Create `data/schools/{Code}-{Short}/` (e.g. `DSG-STU`) and follow section 3.
3. Track progress in `data/sources.csv` (not loaded into the DB): one row per school and year with
   `MajorsStatus` / `MethodsStatus` / `AdmissionsStatus` = `todo` | `draft` | `blocked` | `verified`.
