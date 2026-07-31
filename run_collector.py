"""
SMT PnP Data Collector

역할:
  A PC  — python run_collector.py --role a
  B PC  — python run_collector.py --role b
  개발  — python run_collector.py --role all

폴링:
  한화 10분 / ASM 3시간 / MERGE(outbox) 10분
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from config import ensure_directories, reload_config
import config as cfg
from db_store import Store
from pipeline import PartMasterCache, scan_asm, scan_hanwha, scan_merge

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("collector")


class PollScheduler:
    """역할별 스캔을 서로 다른 주기로 실행."""

    def __init__(self) -> None:
        self.last_hanwha = 0.0
        self.last_asm = 0.0
        self.last_merge = 0.0

    def run(self, partmaster: PartMasterCache, role: str, *, force: bool = False) -> None:
        now = time.time()
        n_a = n_b = n_m = 0
        ha = asm = None

        do_hanwha = role in ("a", "all") and (
            force or now - self.last_hanwha >= cfg.HANWHA_POLL_SEC
        )
        do_asm = role in ("b", "all") and (
            force or now - self.last_asm >= cfg.ASM_POLL_SEC
        )
        do_merge = role in ("b", "all") and (
            force or now - self.last_merge >= cfg.MERGE_POLL_SEC
        )

        if do_hanwha:
            logger.info("Hanwha scan start (every %.0f min)", cfg.HANWHA_POLL_SEC / 60)
            ha = scan_hanwha(partmaster)
            n_a = ha["processed"]
            self.last_hanwha = now

        if do_asm:
            logger.info("ASM scan start (every %.0f min)", cfg.ASM_POLL_SEC / 60)
            asm = scan_asm(partmaster)
            n_b = asm["processed"]
            self.last_asm = now

        if do_merge:
            n_m = scan_merge()
            self.last_merge = now

        if n_a or n_b or n_m:
            logger.info("cycle done: hanwha=%d asm=%d merged=%d", n_a, n_b, n_m)
            return

        parts = []
        if ha and ha["found"] and ha["skip_date"]:
            parts.append(f"hanwha found={ha['found']} skip_date={ha['skip_date']}")
        if asm and asm["day"] and asm["skip_date"]:
            parts.append(f"asm day={asm['day']} skip_date={asm['skip_date']}")
        if parts:
            _log_skip_throttle(
                "날짜 필터로 스킵 중 (%s). PROCESS_FROM_DATE=%s"
                % (
                    ", ".join(parts),
                    cfg.PROCESS_FROM_DATE.isoformat() if cfg.PROCESS_FROM_DATE else "(전체)",
                )
            )


def run_once(partmaster: PartMasterCache, role: str) -> None:
    """즉시 1회 전체 스캔 (테스트/--once)."""
    PollScheduler().run(partmaster, role, force=True)


_last_skip_log = 0.0


def _log_skip_throttle(msg: str, interval: float = 30.0) -> None:
    global _last_skip_log
    now = time.time()
    if now - _last_skip_log >= interval:
        logger.info(msg)
        _last_skip_log = now


def _log_paths(role: str) -> None:
    from_date = cfg.PROCESS_FROM_DATE.isoformat() if cfg.PROCESS_FROM_DATE else "(전체)"
    logger.info(
        "role=%s  MOVE_RAW_TO_ARCHIVE=%s  PROCESS_FROM_DATE=%s",
        role,
        cfg.MOVE_RAW_TO_ARCHIVE,
        from_date,
    )
    logger.info(
        "poll: hanwha=%smin  asm=%smin  merge=%smin  tick=%ss",
        int(cfg.HANWHA_POLL_SEC // 60),
        int(cfg.ASM_POLL_SEC // 60),
        int(cfg.MERGE_POLL_SEC // 60),
        int(cfg.LOOP_TICK_SEC),
    )
    if role in ("a", "all"):
        for key, folder, line in cfg.hanwha_watch_targets():
            logger.info("%s (Line %s) = %s", key, line, folder)
        logger.info("A_OUTBOX   = %s", cfg.PATHS["A_OUTBOX"])
    if role in ("b", "all"):
        logger.info("ASM_RAW    = %s", cfg.PATHS["ASM_RAW"])
        logger.info("A_OUTBOX   = %s  (watch for merge)", cfg.PATHS["A_OUTBOX"])
        logger.info("B_OUTBOX   = %s", cfg.PATHS["B_OUTBOX"])
        logger.info("MERGE_DB   = %s", cfg.PATHS["MERGE_DB"])
    logger.info("STATE_DB   = %s", cfg.PATHS["STATE_DB"])
    logger.info("PARTMASTER = %s", cfg.PATHS["PARTMASTER"])


def main() -> int:
    parser = argparse.ArgumentParser(description="SMT PnP Data Collector")
    parser.add_argument(
        "--role",
        choices=("a", "b", "all"),
        default="all",
        help="a=한화(A PC), b=ASM+merge(B PC), all=개발용 통합",
    )
    parser.add_argument("--once", action="store_true", help="한 번만 스캔 후 종료")
    parser.add_argument(
        "--config",
        action="store_true",
        help="설정 UI 실행 후 종료",
    )
    args = parser.parse_args()

    if args.config:
        import config_ui

        config_ui.main()
        return 0

    reload_config()
    ensure_directories(role=args.role)
    _log_paths(args.role)

    if not cfg.PATHS["PARTMASTER"].exists():
        logger.error("PartMaster not found: %s", cfg.PATHS["PARTMASTER"])
        return 1

    if args.role == "b" and not Path(cfg.PATHS["A_OUTBOX"]).exists():
        logger.warning("A_OUTBOX not reachable yet: %s", cfg.PATHS["A_OUTBOX"])

    partmaster = PartMasterCache(cfg.PATHS["PARTMASTER"])

    if args.once:
        run_once(partmaster, args.role)
        if args.role in ("b", "all"):
            merge_db = Store(cfg.PATHS["MERGE_DB"])
            logger.info(
                "MERGE_DB rows=%d lines=%s",
                merge_db.count_pnp(),
                merge_db.line_counts(),
            )
        return 0

    hints = {
        "a": "Watching Hanwha C1~C3, D1~D3...",
        "b": "Watching ASM + merge... day.xlsx → MERGE_DB",
        "all": "Watching Hanwha 6 folders + ASM → MERGE_DB",
    }
    logger.info("%s  (Ctrl+C to stop)", hints[args.role])

    sched = PollScheduler()
    # 시작 직시 1회
    sched.run(partmaster, args.role, force=True)
    try:
        while True:
            reload_config()
            sched.run(partmaster, args.role, force=False)
            time.sleep(cfg.LOOP_TICK_SEC)
    except KeyboardInterrupt:
        logger.info("Stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
