"""설정 UI (A PC / 한화) — 찾아보기로 경로 선택 후 config.json 저장."""
from __future__ import annotations

import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import config as cfg


LABELS = {
    "HANWHA_C1": "한화 C라인 1호기",
    "HANWHA_C2": "한화 C라인 2호기",
    "HANWHA_C3": "한화 C라인 3호기",
    "HANWHA_D1": "한화 D라인 1호기",
    "HANWHA_D2": "한화 D라인 2호기",
    "HANWHA_D3": "한화 D라인 3호기",
    "A_OUTBOX": "A Outbox (한화 처리 결과)",
    "PARTMASTER": "PartMaster CSV 파일",
    "ARCHIVE_HANWHA": "한화 Archive 폴더",
    "STATE_DB": "처리 이력 DB (collector_state.db)",
}


class ConfigApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SMT PnP Collector A — 설정")
        self.root.geometry("820x520")
        self.root.minsize(700, 440)

        data = cfg.ensure_config_file()
        self.vars: dict[str, tk.StringVar] = {}
        self.move_var = tk.BooleanVar(value=bool(data.get("MOVE_RAW_TO_ARCHIVE", False)))
        self.hanwha_poll_var = tk.StringVar(
            value=str(int(float(data.get("HANWHA_POLL_SEC", 600)) // 60))
        )
        self.from_date_var = tk.StringVar(
            value=str(data.get("PROCESS_FROM_DATE", date.today().isoformat()))
        )

        canvas = tk.Canvas(root, highlightthickness=0)
        scroll = ttk.Scrollbar(root, orient="vertical", command=canvas.yview)
        frm = ttk.Frame(canvas, padding=12)
        frm.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=frm, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Label(
            frm,
            text="한화(A PC) 경로 설정",
            font=("", 12, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        ttk.Label(
            frm,
            text="ASM·MERGE 설정은 B PC의 config.json에서 수정합니다.",
            foreground="#555",
        ).pack(anchor="w", pady=(0, 8))

        rows = ttk.Frame(frm)
        rows.pack(fill=tk.BOTH, expand=True)

        for i, key in enumerate(cfg.PATH_KEYS_A):
            ttk.Label(rows, text=LABELS.get(key, key), width=28).grid(
                row=i, column=0, sticky="w", pady=3
            )
            var = tk.StringVar(value=str(data.get(key, cfg.DEFAULTS[key])))
            self.vars[key] = var
            ent = ttk.Entry(rows, textvariable=var, width=68)
            ent.grid(row=i, column=1, sticky="ew", padx=6, pady=3)
            is_file = key in cfg.FILE_KEYS_A
            ttk.Button(
                rows,
                text="찾아보기",
                width=10,
                command=lambda k=key, f=is_file: self._browse(k, f),
            ).grid(row=i, column=2, pady=3)

        rows.columnconfigure(1, weight=1)

        opts = ttk.LabelFrame(frm, text="옵션", padding=8)
        opts.pack(fill=tk.X, pady=12)

        date_row = ttk.Frame(opts)
        date_row.pack(anchor="w", fill=tk.X)
        ttk.Label(date_row, text="처리 시작일 (YYYY-MM-DD)").pack(side=tk.LEFT)
        ttk.Entry(date_row, textvariable=self.from_date_var, width=14).pack(
            side=tk.LEFT, padx=8
        )
        ttk.Button(date_row, text="오늘", width=6, command=self._set_today).pack(
            side=tk.LEFT
        )
        ttk.Label(
            opts,
            text="※ 이 날짜(포함) 이후 파일만 처리. 비우면 전체. 파일명 날짜 기준.",
            foreground="#555",
        ).pack(anchor="w", pady=(4, 8))

        ttk.Checkbutton(
            opts,
            text="처리 후 한화 RAW 원본을 Archive로 이동 (끄면 원본 유지)",
            variable=self.move_var,
        ).pack(anchor="w")

        poll_frm = ttk.Frame(opts)
        poll_frm.pack(anchor="w", pady=(8, 0))
        ttk.Label(poll_frm, text="한화 폴링(분)").pack(side=tk.LEFT)
        ttk.Entry(poll_frm, textvariable=self.hanwha_poll_var, width=8).pack(
            side=tk.LEFT, padx=6
        )
        ttk.Label(
            opts,
            text="※ 기본 10분. A Outbox CSV는 B PC가 MERGE합니다.",
            foreground="#555",
        ).pack(anchor="w", pady=(6, 0))

        btns = ttk.Frame(frm)
        btns.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btns, text="기본값 복원", command=self._reset_defaults).pack(side=tk.LEFT)
        ttk.Button(btns, text="저장", command=self._save).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(btns, text="닫기", command=root.destroy).pack(side=tk.RIGHT)

        ttk.Label(
            frm,
            text=f"저장 위치: {cfg.CONFIG_FILE}",
            foreground="#555",
        ).pack(anchor="w", pady=(10, 0))

    def _set_today(self) -> None:
        self.from_date_var.set(date.today().isoformat())

    def _browse(self, key: str, is_file: bool) -> None:
        current = self.vars[key].get()
        if is_file:
            if key == "STATE_DB":
                # 경로만 지정 — 파일 덮어쓰기 없음. "다른 이름으로 저장" 경고를 피하기 위해 열기 대화상자 사용.
                path = filedialog.askopenfilename(
                    title="처리 이력 DB 선택 (없으면 경로를 직접 입력, 실행 시 자동 생성)",
                    initialdir=str(Path(current).parent) if current else None,
                    filetypes=[("SQLite DB", "*.db"), ("All", "*.*")],
                )
            else:
                path = filedialog.askopenfilename(
                    title=LABELS.get(key, key),
                    initialdir=_parent(current),
                    filetypes=[("CSV", "*.csv"), ("All", "*.*")],
                )
        else:
            path = filedialog.askdirectory(
                title=LABELS.get(key, key),
                initialdir=current if current else None,
            )
        if path:
            self.vars[key].set(path)

    def _reset_defaults(self) -> None:
        if not messagebox.askyesno("확인", "A PC 기본 경로로 되돌릴까요?"):
            return
        for key in cfg.PATH_KEYS_A:
            self.vars[key].set(cfg.DEFAULTS[key])
        self.move_var.set(False)
        self.hanwha_poll_var.set(str(int(cfg.DEFAULTS["HANWHA_POLL_SEC"] // 60)))
        self.from_date_var.set(date.today().isoformat())

    def _save(self) -> None:
        try:
            hanwha_min = float(self.hanwha_poll_var.get())
            if hanwha_min <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("오류", "폴링 간격(분)은 0보다 큰 숫자여야 합니다.")
            return

        from_date = self.from_date_var.get().strip()
        if from_date:
            try:
                cfg.parse_process_from_date(from_date)
            except ValueError:
                messagebox.showerror("오류", "처리 시작일은 YYYY-MM-DD 형식이어야 합니다.")
                return

        for key in cfg.PATH_KEYS_A:
            if not self.vars[key].get().strip():
                messagebox.showerror("오류", f"경로가 비어 있습니다: {LABELS.get(key, key)}")
                return

        # 기존 config의 B/기타 키는 유지하고 A 관련만 덮어씀
        data = dict(cfg._load_raw())
        for key in cfg.PATH_KEYS_A:
            data[key] = self.vars[key].get().strip()
        data["MOVE_RAW_TO_ARCHIVE"] = self.move_var.get()
        data["PROCESS_FROM_DATE"] = from_date
        data["HANWHA_POLL_SEC"] = hanwha_min * 60

        cfg.save_config(data)
        cfg.reload_config()
        messagebox.showinfo("저장", f"설정을 저장했습니다.\n{cfg.CONFIG_FILE}")


def _parent(path: str) -> str | None:
    try:
        p = Path(path)
        return str(p.parent if p.suffix else p)
    except Exception:
        return None


def main() -> None:
    root = tk.Tk()
    try:
        root.call("tk", "scaling", 1.2)
    except Exception:
        pass
    ConfigApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
