"""
설정 로드/저장.

경로·옵션은 config.json 에 저장됩니다.
UI: python config_ui.py 또는 app.py → 설정
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path


def _app_dir() -> Path:
    """exe/스크립트 기준 디렉터리. config.json 은 여기 옆에 둡니다."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = _app_dir()
CONFIG_FILE = BASE_DIR / "config.json"

FINAL_COLUMNS = [
    "Date", "Year", "Month", "Day", "Line",
    "PartNumber", "Usage", "Placed", "Wasted",
    "PickupError", "RecognitionError", "SplicingError", "ProErr", "Etc",
    "Package", "WeekNum", "Cost", "ErrorRate", "Spec", "cost2",
]

# 한화: C라인 1~3호기, D라인 1~3호기
HANWHA_FOLDER_KEYS = [
    "HANWHA_C1", "HANWHA_C2", "HANWHA_C3",
    "HANWHA_D1", "HANWHA_D2", "HANWHA_D3",
]
HANWHA_LINE_BY_KEY = {
    "HANWHA_C1": "C", "HANWHA_C2": "C", "HANWHA_C3": "C",
    "HANWHA_D1": "D", "HANWHA_D2": "D", "HANWHA_D3": "D",
}

PATH_KEYS = [
    *HANWHA_FOLDER_KEYS,
    "ASM_RAW",
    "A_OUTBOX",
    "B_OUTBOX",
    "MERGE_DIR",
    "PARTMASTER",
    "ARCHIVE_HANWHA",
    "ARCHIVE_ASM",
    "ARCHIVE_OUTBOX",
    "STATE_DB",
    "MERGE_DB",
]

# A PC (한화) UI / 디렉터리 생성에 쓰는 키만
PATH_KEYS_A = [
    *HANWHA_FOLDER_KEYS,
    "A_OUTBOX",
    "PARTMASTER",
    "ARCHIVE_HANWHA",
    "STATE_DB",
]

FILE_KEYS = {"PARTMASTER", "STATE_DB", "MERGE_DB"}
FILE_KEYS_A = {"PARTMASTER", "STATE_DB"}

DEFAULTS = {
    "HANWHA_C1": str(BASE_DIR / "HANWHA" / "C" / "1"),
    "HANWHA_C2": str(BASE_DIR / "HANWHA" / "C" / "2"),
    "HANWHA_C3": str(BASE_DIR / "HANWHA" / "C" / "3"),
    "HANWHA_D1": str(BASE_DIR / "HANWHA" / "D" / "1"),
    "HANWHA_D2": str(BASE_DIR / "HANWHA" / "D" / "2"),
    "HANWHA_D3": str(BASE_DIR / "HANWHA" / "D" / "3"),
    "ASM_RAW": str(BASE_DIR / "ASM"),
    "A_OUTBOX": str(BASE_DIR / "A_OUTBOX"),
    "B_OUTBOX": str(BASE_DIR / "B_OUTBOX"),
    "MERGE_DIR": str(BASE_DIR / "MERGE"),
    "PARTMASTER": str(BASE_DIR / "archive" / "partmaster.csv"),
    "ARCHIVE_HANWHA": str(BASE_DIR / "archive" / "HANWHA"),
    "ARCHIVE_ASM": str(BASE_DIR / "archive" / "ASM"),
    "ARCHIVE_OUTBOX": str(BASE_DIR / "archive" / "OUTBOX_MERGED"),
    "STATE_DB": str(BASE_DIR / "MERGE" / "collector_state.db"),
    "MERGE_DB": str(BASE_DIR / "MERGE" / "SMTPnPLog.db"),
    "MOVE_RAW_TO_ARCHIVE": False,
    "PROCESS_FROM_DATE": date.today().isoformat(),
    # 폴링 주기 (초)
    "HANWHA_POLL_SEC": 600,      # 10분 — 한화 6폴더 스캔
    "ASM_POLL_SEC": 10800,       # 3시간 — ASM day.xlsx
    "MERGE_POLL_SEC": 600,       # 10분 — outbox → DB (한화 주기와 동일 권장)
    "LOOP_TICK_SEC": 30,         # UI/중지 반응용 짧은 대기
    "STABLE_CHECKS": 2,
    "STABLE_INTERVAL_SEC": 0.5,
}


def _migrate_legacy(data: dict) -> dict:
    """구 HANWHA_RAW 단일 폴더 → 6개 호기 폴더로 이관."""
    out = dict(data)
    legacy = out.pop("HANWHA_RAW", None)
    if legacy and "HANWHA_C1" not in out:
        base = Path(legacy)
        out["HANWHA_C1"] = str(base / "C" / "1")
        out["HANWHA_C2"] = str(base / "C" / "2")
        out["HANWHA_C3"] = str(base / "C" / "3")
        out["HANWHA_D1"] = str(base / "D" / "1")
        out["HANWHA_D2"] = str(base / "D" / "2")
        out["HANWHA_D3"] = str(base / "D" / "3")
    return out


def _load_raw() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {}
    data = _migrate_legacy(data)
    return {**DEFAULTS, **data}


def save_config(data: dict) -> None:
    out = {**DEFAULTS, **data}
    out.pop("HANWHA_RAW", None)
    out.pop("POLL_INTERVAL_SEC", None)  # 구 단일 폴링 키 제거
    for k, v in list(out.items()):
        if isinstance(v, Path):
            out[k] = str(v)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)


def ensure_config_file() -> dict:
    raw = _load_raw()
    need_save = not CONFIG_FILE.exists()
    if CONFIG_FILE.exists():
        existing = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if "PROCESS_FROM_DATE" not in existing or "HANWHA_C1" not in existing:
            need_save = True
    if need_save:
        save_config(raw)
    return raw


def parse_process_from_date(value) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return datetime.strptime(text, "%Y-%m-%d").date()


def hanwha_watch_targets() -> list[tuple[str, Path, str]]:
    """[(config_key, folder_path, line), ...]"""
    return [
        (key, PATHS[key], HANWHA_LINE_BY_KEY[key])
        for key in HANWHA_FOLDER_KEYS
    ]


_raw = ensure_config_file()

PATHS: dict[str, Path] = {k: Path(_raw[k]) for k in PATH_KEYS}
MOVE_RAW_TO_ARCHIVE: bool = bool(_raw.get("MOVE_RAW_TO_ARCHIVE", False))
PROCESS_FROM_DATE: date | None = parse_process_from_date(_raw.get("PROCESS_FROM_DATE"))
HANWHA_POLL_SEC: float = float(_raw.get("HANWHA_POLL_SEC", 600))
ASM_POLL_SEC: float = float(_raw.get("ASM_POLL_SEC", 10800))
MERGE_POLL_SEC: float = float(_raw.get("MERGE_POLL_SEC", 600))
LOOP_TICK_SEC: float = float(_raw.get("LOOP_TICK_SEC", 30))
STABLE_CHECKS: int = int(_raw.get("STABLE_CHECKS", 2))
STABLE_INTERVAL_SEC: float = float(_raw.get("STABLE_INTERVAL_SEC", 0.5))


def reload_config() -> None:
    global PATHS, MOVE_RAW_TO_ARCHIVE, PROCESS_FROM_DATE
    global HANWHA_POLL_SEC, ASM_POLL_SEC, MERGE_POLL_SEC, LOOP_TICK_SEC
    global STABLE_CHECKS, STABLE_INTERVAL_SEC, _raw
    _raw = _load_raw()
    PATHS = {k: Path(_raw[k]) for k in PATH_KEYS}
    MOVE_RAW_TO_ARCHIVE = bool(_raw.get("MOVE_RAW_TO_ARCHIVE", False))
    PROCESS_FROM_DATE = parse_process_from_date(_raw.get("PROCESS_FROM_DATE"))
    HANWHA_POLL_SEC = float(_raw.get("HANWHA_POLL_SEC", 600))
    ASM_POLL_SEC = float(_raw.get("ASM_POLL_SEC", 10800))
    MERGE_POLL_SEC = float(_raw.get("MERGE_POLL_SEC", 600))
    LOOP_TICK_SEC = float(_raw.get("LOOP_TICK_SEC", 30))
    STABLE_CHECKS = int(_raw.get("STABLE_CHECKS", 2))
    STABLE_INTERVAL_SEC = float(_raw.get("STABLE_INTERVAL_SEC", 0.5))


def ensure_directories(*, role: str = "a") -> None:
    """role=a 이면 한화에 필요한 폴더만 생성. all/b 는 전체."""
    if role == "a":
        dir_keys = [*HANWHA_FOLDER_KEYS, "A_OUTBOX", "ARCHIVE_HANWHA"]
        for key in dir_keys:
            PATHS[key].mkdir(parents=True, exist_ok=True)
        PATHS["STATE_DB"].parent.mkdir(parents=True, exist_ok=True)
        return

    dir_keys = [
        *HANWHA_FOLDER_KEYS,
        "ASM_RAW", "A_OUTBOX", "B_OUTBOX", "MERGE_DIR",
        "ARCHIVE_HANWHA", "ARCHIVE_ASM", "ARCHIVE_OUTBOX",
    ]
    for key in dir_keys:
        PATHS[key].mkdir(parents=True, exist_ok=True)
    PATHS["STATE_DB"].parent.mkdir(parents=True, exist_ok=True)
    PATHS["MERGE_DB"].parent.mkdir(parents=True, exist_ok=True)
