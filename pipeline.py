"""A(한화) / B(ASM + merge) 처리 파이프라인."""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from config import FINAL_COLUMNS
import config as cfg
from db_store import Store
from file_utils import (
    atomic_write_csv,
    is_after_or_on,
    list_files,
    move_to_archive,
    safe_stem,
    wait_until_stable,
)
from your_module import (
    load_partmaster,
    merge_partmaster_by_cpn,
    normalize_dataframe,
    parse_asm_excel_file,
    parse_samsung_log_file,
)

logger = logging.getLogger(__name__)

# 한화 장비에서 나오는 무시 파일 (대소문자 무시)
# TOTAL.LOG = 합계 로그(처리 제외). ttt.log 는 과거 오기로 남겨 둠.
HANWHA_SKIP_NAMES = frozenset({"total.log", "ttt.log"})


def _hanwha_skip_reason(path: Path) -> str | None:
    """처리 제외 사유. None 이면 후보."""
    if path.name.lower() in HANWHA_SKIP_NAMES:
        return "name"
    try:
        if path.stat().st_size == 0:
            return "empty"
    except OSError:
        return "stat"
    return None


class PartMasterCache:
    def __init__(self, path: Path):
        self.path = path
        self._df = None
        self._mtime = None

    def get(self) -> pd.DataFrame:
        mtime = self.path.stat().st_mtime
        if self._df is None or self._mtime != mtime:
            self._df = load_partmaster(self.path)
            self._mtime = mtime
            logger.info("PartMaster loaded: %s rows", len(self._df))
        return self._df


def _state_store() -> Store:
    return Store(cfg.PATHS["STATE_DB"])


def _merge_store() -> Store:
    return Store(cfg.PATHS["MERGE_DB"])


def _maybe_archive_raw(path: Path, archive_root: Path, relative_to: Path) -> None:
    if not cfg.MOVE_RAW_TO_ARCHIVE:
        return
    _safe_archive(path, archive_root, relative_to)


def _safe_archive(path: Path, archive_root: Path, relative_to: Path | None = None) -> None:
    try:
        move_to_archive(path, archive_root, relative_to)
    except PermissionError:
        logger.warning("Archive skipped (file locked): %s", path)
    except Exception:
        logger.exception("Archive failed: %s", path)


def process_hanwha_file(
    path: Path,
    partmaster: PartMasterCache,
    store: Store,
    line: str,
    raw_root: Path,
) -> Path | None:
    """한화 .log → A_OUTBOX csv. line 은 호기 폴더 설정(C/D)에서 지정."""
    skip = _hanwha_skip_reason(path)
    if skip:
        return None
    if not is_after_or_on(path, cfg.PROCESS_FROM_DATE):
        return None
    if store.is_processed(path):
        return None
    if not wait_until_stable(path):
        logger.warning("Unstable file skipped: %s", path)
        return None

    df = parse_samsung_log_file(str(path))
    if df.empty:
        logger.warning("No feeder data: %s", path.name)
        store.mark_processed(path, role="hanwha", rows=0)
        _maybe_archive_raw(path, cfg.PATHS["ARCHIVE_HANWHA"], raw_root)
        return None

    df = merge_partmaster_by_cpn(df, cfg.PATHS["PARTMASTER"], partmaster.get())
    df = normalize_dataframe(df, source="hanwha")
    df["Line"] = line

    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    out_name = f"hanwha_{line}_{safe_stem(path.name)}_{stamp}.csv"
    out_path = cfg.PATHS["A_OUTBOX"] / out_name
    atomic_write_csv(df, out_path)

    store.mark_processed(path, role="hanwha", rows=len(df))
    _maybe_archive_raw(path, cfg.PATHS["ARCHIVE_HANWHA"], raw_root)
    logger.info("A outbox <- %s [Line=%s] (%d rows)", out_name, line, len(df))
    return out_path


def process_asm_file(path: Path, partmaster: PartMasterCache, store: Store) -> Path | None:
    """ASM day.xlsx → B_OUTBOX csv."""
    if not is_after_or_on(path, cfg.PROCESS_FROM_DATE):
        return None
    if store.is_processed(path):
        return None
    if not wait_until_stable(path):
        logger.warning("Unstable file skipped: %s", path)
        return None

    df = parse_asm_excel_file(str(path))
    if df.empty:
        logger.warning("No ASM data: %s", path.name)
        store.mark_processed(path, role="asm", rows=0)
        _maybe_archive_raw(path, cfg.PATHS["ARCHIVE_ASM"], cfg.PATHS["ASM_RAW"])
        return None

    df = merge_partmaster_by_cpn(df, cfg.PATHS["PARTMASTER"], partmaster.get())
    df = normalize_dataframe(df, source="asm")

    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    out_name = f"asm_{safe_stem(path.name)}_{stamp}.csv"
    out_path = cfg.PATHS["B_OUTBOX"] / out_name
    atomic_write_csv(df, out_path)

    store.mark_processed(path, role="asm", rows=len(df))
    _maybe_archive_raw(path, cfg.PATHS["ARCHIVE_ASM"], cfg.PATHS["ASM_RAW"])
    logger.info("B outbox <- %s (%d rows)", out_name, len(df))
    return out_path


def merge_outbox_file(path: Path, state: Store, merge_db: Store) -> bool:
    """Outbox csv/parquet → MERGE_DB(pnp_log)."""
    if state.is_processed(path):
        return False
    if not wait_until_stable(path):
        return False
    suffix = path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(path)
    elif suffix == ".parquet":
        df = pd.read_parquet(path)
    else:
        return False
    for col in FINAL_COLUMNS:
        if col not in df.columns:
            if col in ("Package", "Spec", "Date", "Line", "PartNumber"):
                df[col] = ""
            elif col == "cost2":
                df[col] = pd.NA
            else:
                df[col] = 0
    df = df[FINAL_COLUMNS]

    total = merge_db.append_pnp_log(df, source_file=path.name)
    state.mark_processed(path, role="merge", rows=len(df))
    _safe_archive(path, cfg.PATHS["ARCHIVE_OUTBOX"])
    logger.info("MERGE_DB <- %s (+%d rows, total %d)", path.name, len(df), total)
    return True


def scan_hanwha(partmaster: PartMasterCache) -> dict:
    store = _state_store()
    stats = {
        "found": 0,
        "processed": 0,
        "skip_date": 0,
        "skip_done": 0,
        "skip_ttt": 0,
        "skip_empty": 0,
    }
    for key, folder, line in cfg.hanwha_watch_targets():
        if not folder.exists():
            logger.warning("Hanwha folder missing (%s Line=%s): %s", key, line, folder)
            continue
        for path in list_files(folder, (".log",)):
            stats["found"] += 1
            try:
                skip = _hanwha_skip_reason(path)
                if skip == "name":
                    stats["skip_ttt"] += 1
                    continue
                if skip == "empty":
                    stats["skip_empty"] += 1
                    continue
                if skip:
                    continue
                if not is_after_or_on(path, cfg.PROCESS_FROM_DATE):
                    stats["skip_date"] += 1
                    continue
                if store.is_processed(path):
                    stats["skip_done"] += 1
                    continue
                if process_hanwha_file(path, partmaster, store, line=line, raw_root=folder):
                    stats["processed"] += 1
            except Exception:
                logger.exception("Hanwha failed [%s]: %s", key, path)
    if stats["skip_ttt"] or stats["skip_empty"]:
        logger.info(
            "Hanwha skip: name(TOTAL/ttt)=%d empty(0KB)=%d",
            stats["skip_ttt"],
            stats["skip_empty"],
        )
    return stats


def _is_asm_day_file(path: Path) -> bool:
    name = path.name.lower()
    return path.suffix.lower() in {".xlsx", ".xls"} and "day" in name


def scan_asm(partmaster: PartMasterCache) -> dict:
    store = _state_store()
    stats = {"found": 0, "day": 0, "processed": 0, "skip_date": 0, "skip_done": 0, "skip_not_day": 0}
    for path in list_files(cfg.PATHS["ASM_RAW"], (".xlsx", ".xls")):
        stats["found"] += 1
        if not _is_asm_day_file(path):
            stats["skip_not_day"] += 1
            continue
        stats["day"] += 1
        try:
            if not is_after_or_on(path, cfg.PROCESS_FROM_DATE):
                stats["skip_date"] += 1
                continue
            if store.is_processed(path):
                stats["skip_done"] += 1
                continue
            if process_asm_file(path, partmaster, store):
                stats["processed"] += 1
        except Exception:
            logger.exception("ASM failed: %s", path)
    return stats


def scan_merge() -> int:
    state = _state_store()
    merge_db = _merge_store()
    count = 0
    for root in (cfg.PATHS["A_OUTBOX"], cfg.PATHS["B_OUTBOX"]):
        for path in list_files(root, (".csv", ".parquet")):
            try:
                if merge_outbox_file(path, state, merge_db):
                    count += 1
            except Exception:
                logger.exception("Merge failed: %s", path)
    return count
