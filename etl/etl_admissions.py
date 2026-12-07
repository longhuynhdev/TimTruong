"""ETL điểm chuẩn: data/schools/{Code}-{Short}/admissions/{Year}/{School}-Admissions-{Year}.csv → bảng AdmissionRequirements.

Mỗi dòng = điểm chuẩn của 1 ngành theo 1 phương thức (MethodCode, khai báo trong methods/{Year}.toml,
nạp bằng etl_methods.py trước). SubjectCombinations: các tổ hợp cách nhau bởi ';', để trống = mọi tổ hợp.
"""

import argparse
import csv
import glob
import os
import re
from decimal import Decimal, InvalidOperation

from db import get_connection
from enums import parse_subject_combination

SCHOOLS_DIR = os.path.join(os.path.dirname(__file__), "data", "schools")

COL_CODE = "MajorCode"
COL_METHOD = "MethodCode"
COL_COMBOS = "SubjectCombinations"
COL_SCORE = "Score"
COL_SOURCE = "SourceUrl"

INSERT_SQL = """
    INSERT INTO "AdmissionRequirements"
        ("MajorId", "AdmissionMethodId", "Score", "SubjectCombinations", "SourceUrl")
    VALUES (%(major_id)s, %(method_id)s, %(score)s, %(combos)s, %(source_url)s)
"""
UPDATE_SQL = """
    UPDATE "AdmissionRequirements"
       SET "Score" = %(score)s, "SourceUrl" = %(source_url)s
     WHERE "Id" = %(id)s
"""


def parse_uni_code(path: str) -> str:
    """'.../schools/DLS-ULSA2/admissions/2025/DLS-ULSA2-Admissions-2025.csv' → 'DLS' (đầu tên thư mục trường)."""
    school = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path))))
    return school.split("-", 1)[0].strip()


def parse_year(path: str):
    """'.../admissions/2025/QSC-UIT-Admissions-2025.csv' → 2025 (tên thư mục năm). None nếu không hợp lệ."""
    yr = os.path.basename(os.path.dirname(path))
    return int(yr) if yr.isdigit() else None


def csv_path(school: str, year: str) -> str:
    """'.../{school}/admissions/{year}/{school}-Admissions-{year}.csv'."""
    return os.path.join(SCHOOLS_DIR, school, "admissions", year, f"{school}-Admissions-{year}.csv")


def resolve_files(args_list):
    """CLI args → list file điểm. 1 trường-năm: 'QSC-UIT/2025' hoặc 'QSC-UIT-2025';
    'QSC-UIT' = mọi năm. Bỏ trống = tất cả file Admissions."""
    if not args_list:
        return sorted(glob.glob(os.path.join(SCHOOLS_DIR, "*", "admissions", "*", "*-Admissions-*.csv")))
    files = []
    for raw in args_list:
        spec = raw.strip().strip("/")
        school = year = None
        if "/" in spec:
            school, year = spec.split("/", 1)
        else:
            # 'QSC-UIT-2025' → (trường 'QSC-UIT', năm '2025') nếu file tồn tại;
            # thư mục trường không bao giờ kết thúc bằng '-{4 chữ số}' nên không nhập nhằng.
            m = re.match(r"^(.+)-(\d{4})$", spec)
            if m and os.path.isfile(csv_path(m.group(1), m.group(2))):
                school, year = m.group(1), m.group(2)
        if school is not None:
            f = csv_path(school, year)
            if os.path.isfile(f):
                files.append(f)
            else:
                print(f"  SKIP '{spec}' — không thấy {os.path.relpath(f, SCHOOLS_DIR)}")
        else:
            found = sorted(glob.glob(os.path.join(SCHOOLS_DIR, spec, "admissions", "*", "*-Admissions-*.csv")))
            if found:
                files.extend(found)
            else:
                print(f"  SKIP '{spec}' — không thấy file điểm nào (dùng SCHOOL/YEAR, SCHOOL-YEAR hoặc SCHOOL)")
    return files


def load_file(path: str):
    """Đọc 1 CSV → list dòng đã chuẩn hoá/convert. Trả (rows, errors)."""
    rows, errors = [], []
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = {COL_CODE, COL_METHOD, COL_COMBOS, COL_SCORE} - set(reader.fieldnames or [])
        if missing:
            return [], [f"thiếu cột {sorted(missing)} (định dạng mới: MethodCode, SubjectCombinations)"]
        for lineno, raw in enumerate(reader, start=2):
            code = (raw.get(COL_CODE) or "").strip()
            if not code:
                continue

            method = (raw.get(COL_METHOD) or "").strip()
            if not method:
                errors.append(f"dòng {lineno} ({code}): thiếu MethodCode — bỏ")
                continue

            combos, bad = set(), []
            for part in (raw.get(COL_COMBOS) or "").split(";"):
                if not part.strip():
                    continue
                combo = parse_subject_combination(part)
                if combo == "UNKNOWN":
                    bad.append(part.strip())
                else:
                    combos.add(combo)
            if bad:
                errors.append(f"dòng {lineno} ({code}): tổ hợp lạ {bad} — bỏ (mở rộng enum trước)")
                continue

            score_raw = (raw.get(COL_SCORE) or "").strip()
            if not score_raw:
                score = None  # phương thức có xét nhưng chưa công bố điểm (ngành mới / chưa tới mùa)
            else:
                try:
                    score = Decimal(score_raw)
                except (InvalidOperation, ValueError):
                    errors.append(f"dòng {lineno} ({code}): điểm không hợp lệ '{score_raw}' — bỏ")
                    continue

            rows.append({
                "line": lineno,
                "code": code,
                "method": method,
                "combos": sorted(combos),
                "score": score,
                "source_url": (raw.get(COL_SOURCE) or "").strip() or None,
            })
    return rows, errors


def find_overlaps(rows):
    """Cùng ngành + phương thức thì các dòng không được chung tổ hợp; dòng 'mọi tổ hợp'
    (SubjectCombinations rỗng) phải đứng một mình. Trả list lỗi."""
    errors, by_key = [], {}
    for r in rows:
        by_key.setdefault((r["code"], r["method"]), []).append(r)
    for (code, method), group in by_key.items():
        if len(group) < 2:
            continue
        lines = ", ".join(str(r["line"]) for r in group)
        if any(not r["combos"] for r in group):
            errors.append(f"{code} {method}: dòng {lines} — dòng 'mọi tổ hợp' không được đi cùng dòng khác")
            continue
        seen = {}
        for r in group:
            for c in r["combos"]:
                if c in seen:
                    errors.append(f"{code} {method}: tổ hợp {c} lặp ở dòng {seen[c]} và {r['line']}")
                seen[c] = r["line"]
    return errors


def process_uni(cur, uni_id, year, rows, src=""):
    """Upsert AdmissionRequirements cho 1 trường-năm. Trả (ins, upd, deleted, skipped)
    hoặc None khi file tham chiếu phương thức chưa nạp.

    `src` = nhãn file nguồn (vd 'QSC-UIT/admissions/2024/QSC-UIT-Admissions-2024.csv') để in trong cảnh báo."""
    cur.execute(
        'SELECT "Code", "Id" FROM "AdmissionMethods" WHERE "UniversityId" = %s AND "Year" = %s',
        (uni_id, year),
    )
    method_id_by_code = dict(cur.fetchall())
    unknown = sorted({r["method"] for r in rows} - set(method_id_by_code))
    if unknown:
        # A typo here would otherwise drop every row of that method; refuse the whole file.
        print(f"  SKIP [{src}] MethodCode {unknown} không có trong methods/{year}.toml đã nạp (chạy etl_methods trước)")
        return None

    # Khớp mã đúng nguyên văn + qua OldCode (mã năm cũ → ngành đã đổi mã).
    cur.execute('SELECT "Id", "Code", "OldCode" FROM "Majors" WHERE "UniversityId" = %s', (uni_id,))
    major_id_by_code = {}
    for id_, code, oldcode in cur.fetchall():
        if code:
            major_id_by_code[code] = id_
        if oldcode:
            major_id_by_code[oldcode] = id_

    valid, skipped = [], 0
    for r in rows:
        major_id = major_id_by_code.get(r["code"])
        if major_id is None:
            print(f"  SKIP [{src}] mã ngành '{r['code']}' — không có Major khớp (chạy etl_majors trước)")
            skipped += 1
            continue
        valid.append({**r, "major_id": major_id, "method_id": method_id_by_code[r["method"]]})

    if not valid:
        return 0, 0, 0, skipped

    # Phạm vi đồng bộ: các ngành có trong file × các phương thức của trường-năm này.
    cur.execute(
        '''SELECT ar."Id", ar."MajorId", ar."AdmissionMethodId", ar."SubjectCombinations"
             FROM "AdmissionRequirements" ar
            WHERE ar."MajorId" = ANY(%s) AND ar."AdmissionMethodId" = ANY(%s)''',
        (list({r["major_id"] for r in valid}), list(method_id_by_code.values())),
    )
    existing = {(mid, am, tuple(sorted(sc))): id_ for id_, mid, am, sc in cur.fetchall()}

    ins = upd = 0
    csv_keys = set()
    for r in valid:
        key = (r["major_id"], r["method_id"], tuple(r["combos"]))
        csv_keys.add(key)
        if key in existing:
            cur.execute(UPDATE_SQL, {"id": existing[key], "score": r["score"], "source_url": r["source_url"]})
            upd += 1
        else:
            cur.execute(INSERT_SQL, r)
            ins += 1

    # Orphan: dòng cũ trong phạm vi nhưng không còn trong CSV
    deleted = 0
    for key, id_ in existing.items():
        if key not in csv_keys:
            cur.execute('DELETE FROM "AdmissionRequirements" WHERE "Id" = %s', (id_,))
            deleted += 1

    return ins, upd, deleted, skipped


def run(args_list=None):
    files = resolve_files(args_list)
    if not files:
        print(f"Không thấy file Admissions nào trong {SCHOOLS_DIR}/*/admissions/*/")
        return
    print(f"Tìm thấy {len(files)} file điểm chuẩn")

    tot_ins = tot_upd = tot_del = tot_skip = 0
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT "Id", "Code" FROM "Universities"')
        uni_id_by_code = {code: id_ for id_, code in cur.fetchall()}

        for path in files:
            src = os.path.relpath(path, SCHOOLS_DIR)
            uni_code = parse_uni_code(path)
            uni_id = uni_id_by_code.get(uni_code)
            if uni_id is None:
                print(f"  SKIP '{src}' — không có University Code '{uni_code}'")
                continue

            year = parse_year(path)
            if year is None:
                print(f"  SKIP '{src}' — thư mục năm không hợp lệ (cần data/schools/{{Code}}-{{ShortName}}/admissions/{{Năm}}/{{...}}-Admissions-{{Năm}}.csv)")
                continue

            rows, errors = load_file(path)
            for e in errors:
                print(f"  [{src}] {e}")
            overlaps = find_overlaps(rows)
            if overlaps:
                print(f"  SKIP [{src}] tổ hợp chồng chéo — không nạp file này:")
                for e in overlaps:
                    print(f"    {e}")
                continue
            result = process_uni(cur, uni_id, year, rows, src)
            if result is None:
                continue
            ins, upd, deleted, skipped = result
            print(f"  {uni_code} {year}: +{ins} ~{upd} -{deleted} (skip {skipped})")
            tot_ins += ins
            tot_upd += upd
            tot_del += deleted
            tot_skip += skipped

        conn.commit()

    print(f"Done — inserted: {tot_ins}, updated: {tot_upd}, deleted: {tot_del}, skipped: {tot_skip}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="ETL điểm chuẩn: data/schools/{Code}-{Short}/admissions/{Year}/{School}-Admissions-{Year}.csv → AdmissionRequirements.",
    )
    parser.add_argument(
        "targets", nargs="*",
        help="trường-năm: 'QSC-UIT/2025' hay 'QSC-UIT-2025' (1 năm), 'QSC-UIT' (mọi năm); bỏ trống = tất cả",
    )
    args = parser.parse_args()
    run(args.targets)
