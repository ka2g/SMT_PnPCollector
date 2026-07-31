"""파일 안정화, 이동, parquet I/O 유틸."""
from __future__ import annotations

import logging
import re
import shutil
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


def wait_until_stable(
    path: Path,
    checks: int = 2,
    interval: float = 0.5,
    timeout: float = 60.0,
) -> bool:
    """크기/mtime이 연속 checks회 동일하면 쓰기 완료로 간주."""
    deadline = time.time() + timeout
    last = None
    stable = 0
    while time.time() < deadline:
        try:
            st = path.stat()
            sig = (st.st_size, st.st_mtime_ns)
        except OSError:
            return False
        if sig == last and st.st_size > 0:
            stable += 1
            if stable >= checks:
                return True
        else:
            stable = 0
            last = sig
        time.sleep(interval)
    return False


def safe_stem(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"[^\w\-]+", "_", stem)[:120]


def extract_file_date(path: Path) -> date | None:
    """
    파일명에서 데이터 날짜 추출.
    - 한화: ..._YYYYMMDDHHMMSS_... → YYYYMMDD
    - ASM: (25Jul2026) day.xlsx
    - 실패 시 mtime 날짜
    """
    name = path.name

    m = re.search(r"\((\d{1,2}[A-Za-z]{3}\d{4})\)", name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%d%b%Y").date()
        except ValueError:
            pass

    stamps = re.findall(r"(?<!\d)(\d{14})(?!\d)", name)
    if stamps:
        try:
            return datetime.strptime(stamps[0][:8], "%Y%m%d").date()
        except ValueError:
            pass

    m = re.search(r"(?<!\d)(\d{8})(?!\d)", name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            pass

    try:
        return datetime.fromtimestamp(path.stat().st_mtime).date()
    except OSError:
        return None


def is_after_or_on(path: Path, from_date: date | None) -> bool:
    """from_date 미설정이면 True. 파일 날짜 >= from_date 이면 True."""
    if from_date is None:
        return True
    file_date = extract_file_date(path)
    if file_date is None:
        return False
    return file_date >= from_date


def atomic_write_parquet(df: pd.DataFrame, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(dest)
    return dest


def atomic_write_csv(df: pd.DataFrame, dest: Path) -> Path:
    """Outbox CSV (Node B / Win7 호환). utf-8-sig."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8-sig")
    tmp.replace(dest)
    return dest


def move_to_archive(src: Path, archive_root: Path, relative_to: Path | None = None) -> Path:
    if relative_to and src.is_relative_to(relative_to):
        rel = src.relative_to(relative_to)
    else:
        rel = Path(src.name)
    dest = archive_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        dest = dest.with_name(f"{dest.stem}_{stamp}{dest.suffix}")
    shutil.move(str(src), str(dest))
    return dest


def list_files(root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    if not root.exists():
        return []
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        name = p.name
        if name.startswith("~$") or name.endswith(".tmp"):
            continue
        if p.suffix.lower() in suffixes:
            out.append(p)
    return sorted(out)
