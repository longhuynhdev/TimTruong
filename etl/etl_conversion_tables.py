"""ETL bảng quy đổi điểm: data/_shared/conversion_tables/{Year}/{Key}.toml → bảng ConversionTables.

Mỗi file 1 bảng, vd 2026/DHQG-HCM_DGNL-THPT.toml:
    source = "https://..."
    points = [[0, 0], [600, 18.0], [1139, 30]]    # [x, y], x tăng dần; giữa 2 điểm nội suy tuyến tính
Công thức tham chiếu bảng bằng Key (tên file); năm lấy theo năm của phương thức.
Đồng bộ toàn bộ: bảng không còn file sẽ bị xoá. Không nhận tham số.
"""

import glob
import json
import os
import re
import sys
import tomllib

from db import get_connection

TABLES_DIR = os.path.join(os.path.dirname(__file__), "data", "_shared", "conversion_tables")
KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


def load_file(path: str):
    """Trả (row, None) hoặc (None, lỗi)."""
    year_dir = os.path.basename(os.path.dirname(path))
    key = os.path.splitext(os.path.basename(path))[0]
    if not year_dir.isdigit():
        return None, "thư mục phải là năm, vd conversion_tables/2026/"
    if not KEY_RE.match(key):
        return None, f"tên file '{key}' chỉ gồm chữ, số, '_', '.', '-'"
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        return None, f"TOML lỗi: {e}"
    extra = set(data) - {"source", "points"}
    if extra:
        return None, f"khoá lạ {sorted(extra)}"
    points = data.get("points")
    if not isinstance(points, list) or len(points) < 2:
        return None, "'points' cần ít nhất 2 điểm [x, y]"
    for p in points:
        if not (isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p)):
            return None, f"điểm không hợp lệ {p!r} (cần [x, y])"
    xs = [p[0] for p in points]
    if any(b <= a for a, b in zip(xs, xs[1:])):
        return None, "x phải tăng dần nghiêm ngặt"
    return {
        "key": key,
        "year": int(year_dir),
        "points": json.dumps(points),
        "source": data.get("source"),
    }, None


def run():
    files = sorted(glob.glob(os.path.join(TABLES_DIR, "*", "*.toml")))
    rows, failed = [], 0
    for path in files:
        row, err = load_file(path)
        if err:
            failed += 1
            print(f"  LỖI '{os.path.relpath(path, TABLES_DIR)}': {err}")
        else:
            rows.append(row)
    if failed:
        # Syncing with a file missing would delete its table, so a bad file stops the run.
        print(f"Dừng — {failed} file lỗi, chưa ghi gì vào DB")
        sys.exit(1)

    with get_connection() as conn, conn.cursor() as cur:
        for r in rows:
            cur.execute(
                '''INSERT INTO "ConversionTables" ("Key", "Year", "Points", "SourceUrl")
                   VALUES (%(key)s, %(year)s, %(points)s, %(source)s)
                   ON CONFLICT ("Key", "Year") DO UPDATE
                   SET "Points" = EXCLUDED."Points", "SourceUrl" = EXCLUDED."SourceUrl"''',
                r,
            )
        cur.execute('SELECT "Id", "Key", "Year" FROM "ConversionTables"')
        keep = {(r["key"], r["year"]) for r in rows}
        deleted = 0
        for id_, key, year in cur.fetchall():
            if (key, year) not in keep:
                cur.execute('DELETE FROM "ConversionTables" WHERE "Id" = %s', (id_,))
                deleted += 1
        conn.commit()
    print(f"Done — upserted: {len(rows)}, deleted: {deleted}")


if __name__ == "__main__":
    run()
