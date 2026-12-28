#!/usr/bin/env python3
"""Lightweight Tkinter fallback GUI for FigCloneChecker."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from figcheck import __version__
from figcheck.extractor import collect_input_files, extract_figures_from_file
from figcheck.pipeline import run_pipeline
from figcheck.reporter import build_excel_report, build_word_report


class FigCloneTkApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"FigCloneChecker v{__version__} — 科研图像与谱图复用本地取证工具")
        self.root.geometry("820x540")
        self.input_var = tk.StringVar()
        self.sens_var = tk.StringVar(value="standard")
        self.last_out_dir: Path | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        frm = ttk.LabelFrame(self.root, text="选择 PDF / Word / 图片或文件夹")
        frm.pack(fill="x", padx=10, pady=8)
        r1 = ttk.Frame(frm)
        r1.pack(fill="x", padx=8, pady=6)
        ttk.Entry(r1, textvariable=self.input_var).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(r1, text="选文件", command=self._pick_file).pack(side="left", padx=2)
        ttk.Button(r1, text="选目录", command=self._pick_folder).pack(side="left", padx=2)
        self.btn_run = ttk.Button(r1, text="开始查重取证", command=self._run)
        self.btn_run.pack(side="left", padx=(6, 0))

        self.txt = scrolledtext.ScrolledText(self.root, font=("Consolas", 9), state="disabled")
        self.txt.pack(fill="both", expand=True, padx=10, pady=6)

        bot = ttk.Frame(self.root)
        bot.pack(fill="x", padx=10, pady=(0, 8))
        self.btn_open = ttk.Button(bot, text="打开取证报告目录", command=self._open_out, state="disabled")
        self.btn_open.pack(side="right")

    def _log(self, msg: str) -> None:
        self.root.after(0, self._append, msg)

    def _append(self, msg: str) -> None:
        self.txt.configure(state="normal")
        self.txt.insert("end", msg + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _pick_file(self) -> None:
        p = filedialog.askopenfilename(filetypes=[("Supported", "*.pdf *.docx *.png *.jpg *.jpeg *.tif *.tiff"), ("All", "*.*")])
        if p:
            self.input_var.set(p)

    def _pick_folder(self) -> None:
        p = filedialog.askdirectory()
        if p:
            self.input_var.set(p)

    def _open_out(self) -> None:
        if self.last_out_dir and self.last_out_dir.exists():
            os.startfile(str(self.last_out_dir))  # type: ignore[attr-defined]

    def _run(self) -> None:
        raw = self.input_var.get().strip()
        if not raw:
            messagebox.showwarning("提示", "请先选择 PDF、DOCX、图片或目录。")
            return
        self.btn_run.configure(state="disabled")

        def _worker() -> None:
            try:
                target = Path(raw)
                files = collect_input_files(target)
                out_dir = (target.parent if target.is_file() else target) / f"fig_audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                docs = [extract_figures_from_file(f) for f in files]
                res = run_pipeline(docs, sensitivity=self.sens_var.get(), evidence_dir=out_dir / "evidence", progress_cb=self._log)
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "图像与谱图复用取证明细.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
                build_excel_report(res, out_dir / "科研图像复用与克隆检测明细表.xlsx")
                build_word_report(res, out_dir / "科研图像复用与克隆统计取证报告.docx")
                self.last_out_dir = out_dir
                self._log(f"完成！报告保存在：{out_dir}")
                self.root.after(0, lambda: self.btn_open.configure(state="normal"))
            except Exception as exc:
                self._log(f"[ERROR] {exc}")
            finally:
                self.root.after(0, lambda: self.btn_run.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()


def main() -> int:
    root = tk.Tk()
    FigCloneTkApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
