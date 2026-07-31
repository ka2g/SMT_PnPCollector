"""
SMT PnP Collector A — 한화 PC 전용 UI (설정 + 수집)

  python app.py
  빌드: build_exe.bat

최소화/닫기(X) → 시스템 트레이 (작업표시줄 숨김)
트레이 Open / 더블클릭 → 창 복원, Exit → 종료

ASM·MERGE는 B PC의 SMT_PnP_Collector_B.exe (Node)에서 처리합니다.

트레이는 pystray 대신 collector-tray.exe (WinForms) 사용 — A/B 공통.
"""
from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import config as cfg
from config import ensure_directories, reload_config
from pipeline import PartMasterCache
from run_collector import PollScheduler

ROLE_A = "a"
TRAY_APP_ID = "SMT.PnP.Collector.A"
TRAY_TITLE = "SMT PnP Collector A"

QUIT_FLAG = ".collector-a-quit"
SHOW_FLAG = ".collector-a-show"
START_FLAG = ".collector-a-start"
STOP_FLAG = ".collector-a-stop"
STATUS_FILE = ".collector-a-tray-status.txt"
LOG_FILE = "collector-a.log"


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _set_app_user_model_id() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(TRAY_APP_ID)
    except Exception:
        pass


def _promote_tray_helper() -> None:
    """collector-tray.exe 알림 아이콘 항상 표시."""
    try:
        import winreg

        markers = ("collector-tray", "collector-b-tray", "smt_pnp_collector")
        base = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Control Panel\NotifyIconSettings"
        )
        try:
            i = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(base, i)
                except OSError:
                    break
                i += 1
                try:
                    key = winreg.OpenKey(
                        base, sub_name, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
                    )
                except OSError:
                    continue
                try:
                    path, _ = winreg.QueryValueEx(key, "ExecutablePath")
                    pl = str(path).lower()
                    if any(m in pl for m in markers):
                        winreg.SetValueEx(key, "IsPromoted", 0, winreg.REG_DWORD, 1)
                except OSError:
                    pass
                finally:
                    winreg.CloseKey(key)
        finally:
            winreg.CloseKey(base)
    except Exception:
        pass


def _resolve_tray_exe(base: Path) -> Path | None:
    candidates = [
        base / "collector-tray.exe",
        base / "collector-b-tray.exe",
        Path(__file__).resolve().parent / "node-b" / "tray-helper" / "collector-tray.exe",
        Path(__file__).resolve().parent / "node-b" / "tray-helper" / "collector-b-tray.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


class QueueHandler(logging.Handler):
    def __init__(self, q: queue.Queue):
        super().__init__()
        self.q = q

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.q.put(self.format(record))
        except Exception:
            pass


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SMT PnP Collector A (한화)")
        self.root.geometry("700x440")
        self.root.minsize(600, 360)

        self._base = _app_dir()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._log_q: queue.Queue[str] = queue.Queue()
        self._tray_proc: subprocess.Popen | None = None
        self._hiding_to_tray = False
        self._tray_exe = _resolve_tray_exe(self._base)

        reload_config()
        ensure_directories(role=ROLE_A)

        top = ttk.Frame(root, padding=10)
        top.pack(fill=tk.X)
        ttk.Label(
            top,
            text="역할: A (한화 C/D 6폴더 → A_OUTBOX CSV)  ·  ASM·MERGE는 B PC",
            foreground="#333",
        ).pack(side=tk.LEFT)

        btns = ttk.Frame(root, padding=(10, 0))
        btns.pack(fill=tk.X)
        self.btn_start = ttk.Button(btns, text="수집 시작", command=self.start)
        self.btn_start.pack(side=tk.LEFT)
        self.btn_stop = ttk.Button(btns, text="중지", command=self.stop, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="설정", command=self.open_settings).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="트레이로", command=self.hide_to_tray).pack(side=tk.RIGHT)

        self.status_var = tk.StringVar(value="대기 중")
        ttk.Label(root, textvariable=self.status_var, padding=10).pack(anchor="w")

        log_frm = ttk.LabelFrame(root, text="로그", padding=6)
        log_frm.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        self.log_text = tk.Text(log_frm, height=16, wrap=tk.WORD, state=tk.DISABLED)
        scroll = ttk.Scrollbar(log_frm, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self._setup_logging()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.root.bind("<Unmap>", self._on_unmap)
        self.root.after(200, self._drain_logs)
        self.root.after(300, self._start_tray)
        self.root.after(500, self._poll_tray_flags)
        self._append_log(
            f"config: {cfg.CONFIG_FILE}\n"
            f"PROCESS_FROM_DATE={cfg.PROCESS_FROM_DATE}\n"
            f"A_OUTBOX={cfg.PATHS['A_OUTBOX']}\n"
            f"STATE_DB={cfg.PATHS['STATE_DB']}\n"
            "최소화/닫기 → 시스템 트레이. 종료는 트레이 메뉴 Exit."
        )

    def _setup_logging(self) -> None:
        handler = QueueHandler(self._log_q)
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
        )
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        for h in list(root_logger.handlers):
            root_logger.removeHandler(h)
        root_logger.addHandler(handler)
        # 파일 로그 (트레이 Open Log용)
        try:
            fh = logging.FileHandler(self._base / LOG_FILE, encoding="utf-8")
            fh.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
            )
            root_logger.addHandler(fh)
        except Exception:
            pass

    def _append_log(self, msg: str) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, msg.rstrip() + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _drain_logs(self) -> None:
        try:
            while True:
                self._append_log(self._log_q.get_nowait())
        except queue.Empty:
            pass
        self.root.after(200, self._drain_logs)

    def _flag_path(self, name: str) -> Path:
        return self._base / name

    def _clear_flag(self, name: str) -> None:
        p = self._flag_path(name)
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass

    def _write_status(self, text: str) -> None:
        try:
            t = text[:63]
            self._flag_path(STATUS_FILE).write_text(t, encoding="ascii", errors="ignore")
        except OSError:
            pass

    def _start_tray(self) -> None:
        if self._tray_proc is not None:
            return
        if self._tray_exe is None:
            self._append_log(
                "경고: collector-tray.exe 없음 → build_exe.bat 으로 트레이도 함께 빌드/복사하세요."
            )
            return

        for name in (QUIT_FLAG, SHOW_FLAG, START_FLAG, STOP_FLAG):
            self._clear_flag(name)
        self._write_status(TRAY_TITLE)

        try:
            self._tray_proc = subprocess.Popen(
                [
                    str(self._tray_exe),
                    str(self._base),
                    TRAY_TITLE,
                    QUIT_FLAG,
                    STATUS_FILE,
                    LOG_FILE,
                    SHOW_FLAG,
                    START_FLAG,
                    STOP_FLAG,
                ],
                cwd=str(self._base),
                close_fds=True,
            )
            self._append_log(f"트레이 시작: {self._tray_exe.name}")
            self.root.after(1500, _promote_tray_helper)
            self.root.after(5000, _promote_tray_helper)
        except Exception as e:
            self._append_log(f"트레이 시작 실패: {e}")
            self._tray_proc = None

    def _stop_tray(self) -> None:
        self._flag_path(QUIT_FLAG).write_text("1", encoding="ascii")
        proc = self._tray_proc
        self._tray_proc = None
        if proc is not None:
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._clear_flag(QUIT_FLAG)

    def _poll_tray_flags(self) -> None:
        try:
            if self._flag_path(SHOW_FLAG).exists():
                self._clear_flag(SHOW_FLAG)
                self.show_from_tray()
            if self._flag_path(START_FLAG).exists():
                self._clear_flag(START_FLAG)
                self.start()
            if self._flag_path(STOP_FLAG).exists():
                self._clear_flag(STOP_FLAG)
                self.stop()
            if self._flag_path(QUIT_FLAG).exists():
                # 트레이 Exit — 헬퍼가 이미 종료 중일 수 있음
                self._clear_flag(QUIT_FLAG)
                self._tray_proc = None
                self.root.after(0, self.quit_app)
                return
        except Exception:
            pass
        self.root.after(400, self._poll_tray_flags)

    def _on_unmap(self, _event=None) -> None:
        if self.root.state() == "iconic":
            self.hide_to_tray()

    def hide_to_tray(self) -> None:
        if self._tray_proc is None and self._tray_exe is None:
            self.root.iconify()
            return
        if self._tray_proc is None:
            self._start_tray()
        self._hiding_to_tray = True
        self.root.withdraw()
        self._write_status("SMT A · tray")
        _promote_tray_helper()

    def show_from_tray(self) -> None:
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()
        self._hiding_to_tray = False
        self._write_status(TRAY_TITLE)

    def open_settings(self) -> None:
        import config_ui

        win = tk.Toplevel(self.root)
        win.title("설정")
        config_ui.ConfigApp(win)
        win.transient(self.root)
        win.grab_set()
        self.root.wait_window(win)
        reload_config()
        self._append_log(
            f"설정 다시 로드됨. PROCESS_FROM_DATE={cfg.PROCESS_FROM_DATE}  "
            f"A_OUTBOX={cfg.PATHS['A_OUTBOX']}"
        )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        reload_config()
        ensure_directories(role=ROLE_A)
        if not cfg.PATHS["PARTMASTER"].exists():
            messagebox.showerror("오류", f"PartMaster 없음:\n{cfg.PATHS['PARTMASTER']}")
            return

        self._stop.clear()
        self.btn_start.configure(state=tk.DISABLED)
        self.btn_stop.configure(state=tk.NORMAL)
        self.status_var.set("수집 중 (한화)")
        self._write_status("SMT A · collecting")
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.status_var.set("중지 요청…")

    def _worker(self) -> None:
        log = logging.getLogger("collector")
        try:
            partmaster = PartMasterCache(cfg.PATHS["PARTMASTER"])
            sched = PollScheduler()
            log.info(
                "시작 role=a (한화) PROCESS_FROM_DATE=%s  poll=%smin",
                cfg.PROCESS_FROM_DATE,
                int(cfg.HANWHA_POLL_SEC // 60),
            )
            sched.run(partmaster, ROLE_A, force=True)
            while not self._stop.is_set():
                reload_config()
                sched.run(partmaster, ROLE_A, force=False)
                self._stop.wait(cfg.LOOP_TICK_SEC)
            log.info("중지됨")
        except Exception:
            log.exception("수집 오류")
        finally:
            self.root.after(0, self._on_stopped)

    def _on_stopped(self) -> None:
        self.btn_start.configure(state=tk.NORMAL)
        self.btn_stop.configure(state=tk.DISABLED)
        self.status_var.set("대기 중")
        self._write_status(TRAY_TITLE)

    def quit_app(self) -> None:
        if self._thread and self._thread.is_alive():
            if not messagebox.askyesno("종료", "수집이 실행 중입니다. 종료할까요?"):
                self.show_from_tray()
                # 트레이는 Exit 시 이미 닫혔을 수 있음 → 다시 기동
                self._start_tray()
                return
            self._stop.set()
            self._thread.join(timeout=5)
        self._stop_tray()
        self.root.destroy()


def main() -> None:
    _set_app_user_model_id()
    root = tk.Tk()
    try:
        root.call("tk", "scaling", 1.2)
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
