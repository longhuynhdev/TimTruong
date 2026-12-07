"""Trích xuất điểm chuẩn từ ẢNH → CSV long-format bằng Vision-LLM (2-pass consensus).
Cần methods/{Year}.toml của trường-năm (danh sách phương thức theo đề án) trước khi chạy:
model chỉ được gán điểm vào các MethodCode khai báo ở đó.
Dùng:
  uv run extract_admissions.py                                    # xử lý mọi (trường, năm) có images/
  uv run extract_admissions.py QST-HCMUS/2025                     # chỉ 1 trường-năm (hoặc QST-HCMUS-2025)
  uv run extract_admissions.py QST-HCMUS                          # mọi năm của 1 trường
  uv run extract_admissions.py QST-HCMUS/2025 --note "cột cuối là ĐGNL, bỏ dòng Tổng"
  uv run extract_admissions.py QST-HCMUS/2025 --source-url "https://..."  # nguồn công bố điểm → cột SourceUrl
  uv run extract_admissions.py QST-HCMUS/2025 -y                  # ghi đè CSV cũ không hỏi

Scaffolding chung (định vị target, nạp ảnh, gọi model, merge, ghi CSV) ở extract_common.
"""

import json
import os
from os.path import join

from dotenv import load_dotenv

import extract_common as common
import vision
import etl_methods
from enums import SUBJECT_COMBINATION

load_dotenv(join(common.BASE_DIR, ".env"))

CATEGORY = "admissions"
PROMPT_PATH = join(common.BASE_DIR, "prompts", "admission_extract.txt")

# Tên cột CSV (tiếng Anh, đồng bộ với etl_majors / etl_major_years / etl_admissions).
COL_UNI = "UniversityCode"
COL_CODE = "MajorCode"
COL_NAME = "MajorName"
COL_METHOD = "MethodCode"
COL_COMBOS = "SubjectCombinations"
COL_SCORE = "Score"
COL_NOTE = "Note"
COL_SOURCE = "SourceUrl"

# Note/SourceUrl không do LLM emit — điền qua --source-url hoặc tay khi review.
HEADER = [COL_UNI, COL_CODE, COL_NAME, COL_METHOD, COL_COMBOS, COL_SCORE, COL_NOTE, COL_SOURCE]

# Khoá JSON model trả về → cột CSV tương ứng.
JSON_TO_COL = {
    "code": COL_CODE,
    "name": COL_NAME,
    "method_code": COL_METHOD,
    "subject_combinations": COL_COMBOS,
    "score": COL_SCORE,
}


def load_methods(year_dir: str):
    """methods/{Year}.toml của trường-năm → {code: method row}. (None, lỗi) nếu thiếu/không hợp lệ."""
    school_dir = os.path.dirname(os.path.dirname(year_dir))
    path = join(school_dir, "methods", f"{os.path.basename(year_dir)}.toml")
    if not os.path.isfile(path):
        return None, f"chưa có {os.path.relpath(path, common.BASE_DIR)} — khai báo phương thức theo đề án trước"
    rows, errors = etl_methods.load_file(path)
    if errors:
        return None, f"{os.path.relpath(path, common.BASE_DIR)} lỗi: " + "; ".join(errors)
    return {r["code"]: r for r in rows}, None


def load_prompt(uni_code: str, methods: dict, extra: str = "") -> str:
    valid = ", ".join(sorted(SUBJECT_COMBINATION.keys()))
    method_lines = "\n".join(
        f"- {code}: {m['name']} (thang {m['max_score']:g}). {m['description']}" for code, m in methods.items()
    )
    return common.load_prompt(
        PROMPT_PATH,
        uni_code=uni_code,
        methods=method_lines,
        valid_combinations=valid,
        extra_instructions=common.build_extra_block(extra),
    )


def normalize_combos(row: dict) -> None:
    """'a01; A00,A00' → 'A00;A01' để so khớp giữa các pass không phụ thuộc thứ tự."""
    parts = row[COL_COMBOS].replace(",", ";").split(";")
    row[COL_COMBOS] = ";".join(sorted({p.strip().upper() for p in parts if p.strip()}))


def keep_pred(row: dict) -> bool:
    return bool(row[COL_CODE] or row[COL_METHOD])


def row_key(row: dict):
    return (row[COL_CODE], row[COL_METHOD], row[COL_COMBOS])


def make_validator(methods: dict):
    def validate_row(row: dict):
        """Trả về list cảnh báo cho 1 dòng (rỗng = hợp lệ)."""
        warns = []
        method = methods.get(row[COL_METHOD])
        if method is None:
            warns.append(f"MethodCode lạ '{row[COL_METHOD]}' (có: {', '.join(methods)})")

        for combo in filter(None, row[COL_COMBOS].split(";")):
            if combo not in SUBJECT_COMBINATION:
                warns.append(f"Tổ hợp lạ '{combo}' (chưa có trong enum)")

        if not row[COL_SCORE]:
            warns.append("thiếu Điểm")
            return warns
        try:
            diem = float(row[COL_SCORE])
        except ValueError:
            warns.append(f"Điểm không phải số: '{row[COL_SCORE]}'")
            return warns
        if method is not None and not (0 <= diem <= float(method["max_score"])):
            warns.append(f"Điểm {diem:g} ngoài thang [0, {method['max_score']:g}] của {row[COL_METHOD]}")
        return warns
    return validate_row


def process_target(year_dir: str, args):
    label = common.target_label(year_dir)
    uni_code = common.parse_uni_code(common.school_of(year_dir))
    out_csv = common.output_csv_path(year_dir, CATEGORY)
    if not common.confirm_overwrite(out_csv, label, args.yes):
        print(f"  SKIP '{label}' — giữ CSV hiện có")
        return
    note = args.note

    methods, err = load_methods(year_dir)
    if err:
        print(f"  SKIP '{label}' — {err}")
        return

    images = common.load_images(join(year_dir, "images"))
    if not images:
        print(f"  SKIP '{label}' — không có ảnh")
        return

    prompt = load_prompt(uni_code, methods, note)
    note_msg = " + hướng dẫn riêng" if note else ""
    print(
        f"  '{label}' (mã {uni_code}): {len(images)} ảnh{note_msg} → gọi model {common.NUM_PASSES} lần ({vision.active_model()})..."
    )
    passes = []
    for i in range(common.NUM_PASSES):
        text = vision.call_model(prompt, images)
        try:
            rows = common.parse_json_text(text, uni_code, COL_UNI, JSON_TO_COL, keep_pred)
        except (json.JSONDecodeError, TypeError) as e:
            print(f"    pass {i + 1}: LỖI parse JSON ({e}); bỏ qua pass này")
            continue
        for r in rows:
            normalize_combos(r)
        print(f"    pass {i + 1}: {len(rows)} dòng")
        passes.append(rows)

    if not passes:
        print(f"  SKIP '{label}' — không pass nào parse được")
        return

    rows, flags = common.merge_passes(passes, row_key, make_validator(methods), diverge_fields=[COL_SCORE])
    for r in rows:
        r[COL_NOTE] = ""
        r[COL_SOURCE] = args.source_url
    review_path, n_flag = common.write_outputs(out_csv, rows, flags, HEADER)
    print(f"    → {os.path.relpath(out_csv, common.BASE_DIR)} ({len(rows)} dòng)")
    if n_flag:
        print(f"    ⚠ {n_flag} dòng cần review: {os.path.relpath(review_path, common.BASE_DIR)}")
    else:
        print("    ✓ không có dòng cần review")


def run():
    common.run_cli(
        CATEGORY,
        description="Trích xuất điểm chuẩn từ ảnh → CSV bằng Vision-LLM (2-pass). Provider qua LLM_PROVIDER.",
        targets_help="trường-năm cần xử lý: 'QST-HCMUS/2025' hay 'QST-HCMUS-2025' (1 năm), 'QST-HCMUS' (mọi năm); bỏ trống = tất cả",
        note_help="hướng dẫn riêng nối vào prompt cho lần chạy này (vd 'cột cuối là ĐGNL, bỏ dòng Tổng')",
        process_target=process_target,
    )


if __name__ == "__main__":
    run()
