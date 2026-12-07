"""ETL phương thức xét tuyển: data/schools/{Code}-{Short}/methods/{Year}.toml → bảng AdmissionMethods.

Mỗi file = mọi phương thức của 1 trường trong 1 năm (theo đề án). Thiết kế: docs/ADMISSION_METHODS.md.
Chạy TRƯỚC etl_admissions.py (điểm chuẩn tham chiếu phương thức qua MethodCode).
"""

import argparse
import glob
import json
import os
import re
import tomllib
from decimal import Decimal

from db import get_connection
from enums import FORMULA_STATUS, METHOD_CATEGORY

SCHOOLS_DIR = os.path.join(os.path.dirname(__file__), "data", "schools")

# Must match server/Core/Models/StandardFormulas.cs and the AdmissionMethods migration,
# which created these exact rows from the old ExamType data.
STANDARD_METHODS = {
    "THPT": {
        "name": "Xét điểm thi tốt nghiệp THPT",
        "category": "THPT",
        "max_score": 30,
        "description": "Tổng điểm 3 môn của tổ hợp xét tuyển trong kỳ thi tốt nghiệp THPT, thang 30.",
        "expr": "thpt",
    },
    "DGNL": {
        "name": "Xét điểm thi đánh giá năng lực ĐHQG-HCM",
        "category": "DGNL_HCM",
        "max_score": 1200,
        "description": "Điểm bài thi đánh giá năng lực do ĐHQG-HCM tổ chức, thang 1200.",
        "expr": "dgnl",
    },
}

METHOD_KEYS = {"code", "name", "category", "max_score", "description", "source", "formula"}
STANDARD_KEYS = {"code", "standard", "source"}
FORMULA_KEYS = {"status", "expr", "examples"}
CODE_RE = re.compile(r"^[A-Z0-9_.]{1,50}$")

UPSERT_SQL = """
    INSERT INTO "AdmissionMethods"
        ("UniversityId", "Year", "Code", "Name", "Category", "MaxScore", "Description",
         "FormulaExpr", "FormulaStatus", "FormulaExamples", "SourceUrl")
    VALUES (%(uni_id)s, %(year)s, %(code)s, %(name)s, %(category)s, %(max_score)s, %(description)s,
            %(expr)s, %(status)s, %(examples)s, %(source)s)
    ON CONFLICT ("UniversityId", "Year", "Code") DO UPDATE SET
        "Name" = EXCLUDED."Name", "Category" = EXCLUDED."Category", "MaxScore" = EXCLUDED."MaxScore",
        "Description" = EXCLUDED."Description", "FormulaExpr" = EXCLUDED."FormulaExpr",
        "FormulaStatus" = EXCLUDED."FormulaStatus", "FormulaExamples" = EXCLUDED."FormulaExamples",
        "SourceUrl" = EXCLUDED."SourceUrl"
    RETURNING (xmax = 0) AS inserted
"""


def resolve_files(args_list):
    """'QSC-UIT/2026' hoặc 'QSC-UIT-2026' = 1 năm; 'QSC-UIT' = mọi năm; bỏ trống = tất cả."""
    if not args_list:
        return sorted(glob.glob(os.path.join(SCHOOLS_DIR, "*", "methods", "*.toml")))
    files = []
    for raw in args_list:
        spec = raw.strip().strip("/")
        m = re.match(r"^(.+?)[/-](\d{4})$", spec)
        if m:
            found = [os.path.join(SCHOOLS_DIR, m.group(1), "methods", f"{m.group(2)}.toml")]
            found = [f for f in found if os.path.isfile(f)]
        else:
            found = sorted(glob.glob(os.path.join(SCHOOLS_DIR, spec, "methods", "*.toml")))
        if not found:
            print(f"  SKIP '{spec}' — không thấy file methods nào")
        files.extend(found)
    return files


def parse_method(raw: dict, idx: int):
    """1 bảng [[methods]] → (row dict, None) hoặc (None, lỗi)."""
    where = f"methods[{idx}]"
    if "standard" in raw:
        extra = set(raw) - STANDARD_KEYS
        if extra:
            return None, f"{where}: phương thức chuẩn chỉ nhận {sorted(STANDARD_KEYS)}, thừa {sorted(extra)}"
        std = STANDARD_METHODS.get(raw["standard"])
        if std is None:
            return None, f"{where}: standard lạ '{raw['standard']}' (có: {sorted(STANDARD_METHODS)})"
        return {
            "code": raw.get("code", raw["standard"]),
            "name": std["name"],
            "category": METHOD_CATEGORY[std["category"]],
            "max_score": Decimal(std["max_score"]),
            "description": std["description"],
            "expr": std["expr"],
            # Standard formulas are the exam scores themselves: nothing to verify per school.
            "status": FORMULA_STATUS["verified"],
            "examples": None,
            "source": raw.get("source"),
        }, None

    extra = set(raw) - METHOD_KEYS
    if extra:
        return None, f"{where}: khoá lạ {sorted(extra)}"
    for key in ("code", "name", "category", "max_score", "description"):
        if key not in raw:
            return None, f"{where}: thiếu '{key}'"
    if raw["category"] not in METHOD_CATEGORY:
        return None, f"{where}: category lạ '{raw['category']}' (có: {sorted(METHOD_CATEGORY)})"
    if not isinstance(raw["max_score"], (int, float)) or raw["max_score"] <= 0:
        return None, f"{where}: max_score phải là số > 0"
    if not str(raw["description"]).strip():
        return None, f"{where}: description rỗng"

    formula = raw.get("formula", {})
    extra = set(formula) - FORMULA_KEYS
    if extra:
        return None, f"{where}.formula: khoá lạ {sorted(extra)}"
    status = formula.get("status", "none")
    if status not in FORMULA_STATUS:
        return None, f"{where}.formula: status lạ '{status}'"
    # Nothing can verify a school-specific formula until the formula engine exists, so the
    # file may not claim it: only standard methods are verified.
    if status == "verified":
        return None, f"{where}.formula: chưa có bộ kiểm thử công thức, chỉ được để 'draft'"
    expr = (formula.get("expr") or "").strip() or None
    if status == "draft" and expr is None:
        return None, f"{where}.formula: status 'draft' cần 'expr'"
    if status == "none" and expr is not None:
        return None, f"{where}.formula: có 'expr' thì status phải là 'draft'"
    examples = formula.get("examples")

    return {
        "code": raw["code"],
        "name": raw["name"].strip(),
        "category": METHOD_CATEGORY[raw["category"]],
        "max_score": Decimal(str(raw["max_score"])),
        "description": " ".join(str(raw["description"]).split()),
        "expr": " ".join(expr.split()) if expr else None,
        "status": FORMULA_STATUS[status],
        "examples": json.dumps(examples, ensure_ascii=False) if examples else None,
        "source": raw.get("source"),
    }, None


def load_file(path: str):
    """Đọc + kiểm tra 1 file. Trả (rows, errors); có lỗi thì không nạp file đó."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        return [], [f"TOML lỗi: {e}"]
    extra = set(data) - {"methods"}
    if extra:
        return [], [f"khoá cấp ngoài lạ {sorted(extra)} (chỉ có [[methods]])"]
    rows, errors, seen = [], [], set()
    for idx, raw in enumerate(data.get("methods", [])):
        row, err = parse_method(raw, idx)
        if err:
            errors.append(err)
            continue
        if not CODE_RE.match(row["code"]):
            errors.append(f"methods[{idx}]: code '{row['code']}' chỉ gồm A-Z, 0-9, '_', '.'")
            continue
        if row["code"] in seen:
            errors.append(f"methods[{idx}]: trùng code '{row['code']}'")
            continue
        seen.add(row["code"])
        rows.append(row)
    if not rows and not errors:
        errors.append("không có phương thức nào")
    return rows, errors


def process(cur, uni_id: int, year: int, rows):
    """Upsert phương thức của 1 trường-năm; xoá phương thức không còn trong file nếu chưa có điểm chuẩn.
    Trả (ins, upd, deleted, kept) — kept = phương thức bị bỏ khỏi file nhưng còn điểm chuẩn nên giữ lại."""
    ins = upd = 0
    for r in rows:
        cur.execute(UPSERT_SQL, {**r, "uni_id": uni_id, "year": year})
        if cur.fetchone()[0]:
            ins += 1
        else:
            upd += 1

    cur.execute(
        '''SELECT am."Id", am."Code", COUNT(ar."Id")
             FROM "AdmissionMethods" am
             LEFT JOIN "AdmissionRequirements" ar ON ar."AdmissionMethodId" = am."Id"
            WHERE am."UniversityId" = %s AND am."Year" = %s AND NOT (am."Code" = ANY(%s))
            GROUP BY am."Id", am."Code"''',
        (uni_id, year, [r["code"] for r in rows]),
    )
    deleted = kept = 0
    for id_, code, n_cutoffs in cur.fetchall():
        if n_cutoffs:
            print(f"    GIỮ '{code}': không còn trong file nhưng còn {n_cutoffs} điểm chuẩn — sửa CSV admissions rồi chạy lại")
            kept += 1
        else:
            cur.execute('DELETE FROM "AdmissionMethods" WHERE "Id" = %s', (id_,))
            deleted += 1
    return ins, upd, deleted, kept


def run(args_list=None):
    files = resolve_files(args_list)
    if not files:
        print(f"Không thấy file methods nào trong {SCHOOLS_DIR}/*/methods/")
        return
    print(f"Tìm thấy {len(files)} file phương thức")

    totals = [0, 0, 0, 0]
    failed = 0
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT "Id", "Code" FROM "Universities"')
        uni_id_by_code = {code: id_ for id_, code in cur.fetchall()}

        for path in files:
            src = os.path.relpath(path, SCHOOLS_DIR)
            school = src.split(os.sep)[0]
            uni_code = school.split("-", 1)[0]
            stem = os.path.splitext(os.path.basename(path))[0]
            if not stem.isdigit():
                print(f"  SKIP '{src}' — tên file phải là năm, vd methods/2026.toml")
                continue
            uni_id = uni_id_by_code.get(uni_code)
            if uni_id is None:
                print(f"  SKIP '{src}' — không có University Code '{uni_code}'")
                continue

            rows, errors = load_file(path)
            if errors:
                failed += 1
                print(f"  LỖI '{src}' — không nạp file này:")
                for e in errors:
                    print(f"    {e}")
                continue
            result = process(cur, uni_id, int(stem), rows)
            print(f"  {uni_code} {stem}: +{result[0]} ~{result[1]} -{result[2]} (giữ {result[3]})")
            totals = [a + b for a, b in zip(totals, result)]

        conn.commit()

    print(f"Done — inserted: {totals[0]}, updated: {totals[1]}, deleted: {totals[2]}, kept: {totals[3]}, file lỗi: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="ETL phương thức xét tuyển: data/schools/{Code}-{Short}/methods/{Year}.toml → AdmissionMethods.",
    )
    parser.add_argument(
        "targets", nargs="*",
        help="'QSC-UIT/2026' hay 'QSC-UIT-2026' (1 năm), 'QSC-UIT' (mọi năm); bỏ trống = tất cả",
    )
    run(parser.parse_args().targets)
