#!/usr/bin/env python3
"""Sync public Google Sheet CSV (입법예고_목록) into data.js for GitHub Pages.

Zero external dependencies (Python 3 standard library only).
Always keeps `&headers=1` on the gviz CSV endpoint to preserve labels for date and numeric columns.
Filters out low-relevance rows (`기타 교육위(참고)`, `무관`) and non-http(s) links.
Outputs `updatedDate` as YYYY-MM-DD taken from the sheet's latest `최종확인일시`
(never fabricated: empty string when the sheet has no check date) and `syncedAt`
as the KST sync time (YYYY-MM-DD HH:MM KST).

Fail-closed guards (data.js is never overwritten on failure):
  * required CSV header columns must be present
  * refuses to write when the new active bill count is 0 (empty sheet / all closed)
  * refuses to write when the previous data.js had >= 5 bills and the new count
    dropped below 50% of it (accidental sheet truncation / bad filter)
  * intentional legitimate resets can override the count guards with
    `--allow-drop` or the `ALLOW_DROP=1` environment variable.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

SHEET_ID = "1znYCJL9MIixPOK0spZtOm9ZNHqeXTgAa2eJZGVU5XbY"
SHEET_TAB_ENCODED = "%EC%9E%85%EB%B2%95%EC%98%88%EA%B3%A0_%EB%AA%A9%EB%A1%9D"
CSV_URL = (
    f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq"
    f"?tqx=out:csv&headers=1&sheet={SHEET_TAB_ENCODED}"
)

EXPECTED_HEADERS = [
    "의안번호",
    "관련구분",
    "소관위원회",
    "법률안명",
    "대표발의",
    "예고시작일",
    "마감일",
    "의견수",
    "핵심요약",
    "의견등록링크",
    "최초등록일",
    "최종확인일시",
    "진행상태",
]

EXCLUDED_CATEGORIES = {"기타 교육위(참고)", "무관"}
KST = timezone(timedelta(hours=9))
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
HTTP_URL_RE = re.compile(r"^https?://", re.IGNORECASE)

# Drop guard: only kicks in once the previous data.js had at least this many bills,
# and refuses a new count below MIN_KEEP_RATIO (50%) of the previous count.
MIN_GUARD_PREVIOUS_COUNT = 5
MIN_KEEP_RATIO = 0.5

TRUTHY_ENV_VALUES = {"1", "true", "yes", "on"}


def fetch_csv_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; GitHub-Actions-Sheet-Sync/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return raw.decode("utf-8-sig")


def is_excluded_category(category: str) -> bool:
    cat = (category or "").strip()
    if not cat:
        return True
    if cat in EXCLUDED_CATEGORIES:
        return True
    if "참고" in cat or "무관" in cat:
        return True
    return False


def is_safe_http_url(url: str) -> bool:
    return bool(HTTP_URL_RE.match((url or "").strip()))


def parse_int_opinions(raw: str) -> int:
    cleaned = (raw or "").replace(",", "").strip()
    if not cleaned:
        return 0
    try:
        return int(float(cleaned))
    except ValueError:
        return 0


def extract_date_only(raw: str) -> str:
    match = DATE_RE.search(raw or "")
    return match.group(1) if match else ""


def parse_rows(csv_text: str, today_kst: str | None = None) -> tuple[list[dict], str]:
    """Parse the sheet CSV into (bills, latest_checked_date).

    `latest_checked_date` is the latest `최종확인일시` date found on kept rows,
    or "" when the sheet has no such date (never fabricated as today).
    """
    reader = csv.reader(io.StringIO(csv_text))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise ValueError("CSV 응답이 비어 있습니다.")

    headers = [h.strip() for h in rows[0]]
    col_idx = {name: i for i, name in enumerate(headers)}
    missing = [h for h in EXPECTED_HEADERS if h not in col_idx]
    if missing:
        raise ValueError(f"필수 열이 누락되었습니다: {', '.join(missing)}")

    if not today_kst:
        today_kst = datetime.now(KST).strftime("%Y-%m-%d")

    bills: list[dict] = []
    latest_date = ""

    for row in rows[1:]:
        def get_cell(name: str) -> str:
            idx = col_idx[name]
            return row[idx].strip() if idx < len(row) else ""

        bill_id = get_cell("의안번호")
        if not bill_id:
            continue

        category = get_cell("관련구분")
        if is_excluded_category(category):
            continue

        status = get_cell("진행상태").strip()
        if status == "마감":
            continue

        end_date = get_cell("마감일").strip()
        end_ymd = extract_date_only(end_date)
        if end_ymd and end_ymd < today_kst:
            continue

        url = get_cell("의견등록링크")
        if not is_safe_http_url(url):
            continue

        checked_at = get_cell("최종확인일시")
        checked_date = extract_date_only(checked_at)
        if checked_date and checked_date > latest_date:
            latest_date = checked_date

        bills.append(
            {
                "id": bill_id,
                "category": category,
                "committee": get_cell("소관위원회"),
                "title": get_cell("법률안명"),
                "proposer": get_cell("대표발의"),
                "start": get_cell("예고시작일"),
                "end": get_cell("마감일"),
                "opinions": parse_int_opinions(get_cell("의견수")),
                "summary": get_cell("핵심요약"),
                "url": url,
                "firstAdded": get_cell("최초등록일"),
                "lastChecked": checked_at,
                "status": status or "진행중",
            }
        )

    return bills, latest_date


def read_previous_data(output_path: str) -> tuple[int | None, str]:
    """Return (bill_count, updatedDate) from an existing data.js, or (None, "") if unreadable."""
    if not os.path.exists(output_path):
        return None, ""
    try:
        with open(output_path, "r", encoding="utf-8") as f:
            text = f.read()
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("JSON 본문을 찾을 수 없음")
        payload = json.loads(text[start : end + 1])
        if not isinstance(payload, dict) or not isinstance(payload.get("bills"), list):
            raise ValueError("BILLS_DATA 형식이 아님")
        updated = str(payload.get("updatedDate") or "").strip()
        return len(payload["bills"]), updated
    except Exception as exc:  # noqa: BLE001 - corrupt previous file must not crash the guard
        print(
            f"WARNING: 기존 {output_path}를 읽지 못해 이전 법안 수를 확인할 수 없습니다 ({exc}).",
            file=sys.stderr,
        )
        return None, ""


def drop_guard_reason(new_count: int, previous_count: int | None) -> str:
    """Return a refusal reason when the new bill count looks unsafe, else ""."""
    if new_count == 0:
        return (
            "새로 반영할 유효 법안이 0건입니다 "
            "(시트가 비었거나 모두 마감/제외 처리됨). 기존 data.js를 덮어쓰지 않았습니다."
        )
    if (
        previous_count is not None
        and previous_count >= MIN_GUARD_PREVIOUS_COUNT
        and new_count * 2 < previous_count
    ):
        pct = round(new_count / previous_count * 100, 1)
        return (
            f"법안 수가 {previous_count}건 → {new_count}건({pct}%)으로 50% 미만으로 급감했습니다. "
            "시트 잘림이나 필터 오류일 수 있어 기존 data.js를 덮어쓰지 않았습니다."
        )
    return ""


def now_kst_str() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")


def allow_drop_from_env() -> bool:
    return os.environ.get("ALLOW_DROP", "").strip().lower() in TRUTHY_ENV_VALUES


def write_data_js(
    bills: list[dict],
    updated_date: str,
    synced_at: str,
    output_path: str,
) -> None:
    payload = {
        "updatedDate": updated_date,
        "syncedAt": synced_at,
        "sourceSheetId": SHEET_ID,
        "bills": bills,
    }
    js_content = (
        "// Auto-generated by scripts/sync_sheet.py — do not edit manually.\n"
        f"window.BILLS_DATA = {json.dumps(payload, ensure_ascii=False, indent=2)};\n"
    )
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    tmp_path = output_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(js_content)
    os.replace(tmp_path, output_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync Google Sheet CSV into data.js")
    parser.add_argument(
        "--output",
        default="data.js",
        help="Output JS file path (default: data.js)",
    )
    parser.add_argument(
        "--input-csv",
        default="",
        help="Optional local CSV file path for offline testing",
    )
    parser.add_argument(
        "--today",
        default="",
        help="Optional YYYY-MM-DD override for KST today during testing",
    )
    parser.add_argument(
        "--allow-drop",
        action="store_true",
        help=(
            "Explicitly allow overwriting data.js when the new bill count is 0 or "
            "dropped below 50%% of the previous count (intentional reset). "
            "The ALLOW_DROP=1 environment variable does the same."
        ),
    )
    args = parser.parse_args(argv)

    try:
        if args.input_csv:
            with open(args.input_csv, "r", encoding="utf-8-sig") as f:
                csv_text = f.read()
        else:
            csv_text = fetch_csv_text(CSV_URL)
        bills, updated_date = parse_rows(csv_text, today_kst=args.today or None)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc} — data.js를 덮어쓰지 않았습니다.", file=sys.stderr)
        return 1

    previous_count, _previous_updated = read_previous_data(args.output)
    reason = drop_guard_reason(len(bills), previous_count)
    if reason:
        if args.allow_drop or allow_drop_from_env():
            print(f"WARNING: 안전장치 무시됨(--allow-drop/ALLOW_DROP) — {reason}", file=sys.stderr)
        else:
            print(
                f"ERROR: {reason} "
                "의도한 초기화라면 --allow-drop 옵션 또는 ALLOW_DROP=1 환경변수로 다시 실행하세요.",
                file=sys.stderr,
            )
            return 1

    synced_at = now_kst_str()
    try:
        write_data_js(bills, updated_date, synced_at, args.output)
    except OSError as exc:
        print(f"ERROR: data.js를 쓰지 못했습니다: {exc}", file=sys.stderr)
        return 1

    print(
        f"Synced {len(bills)} relevant bills to {args.output} "
        f"(updatedDate={updated_date or '없음'}, syncedAt={synced_at})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
