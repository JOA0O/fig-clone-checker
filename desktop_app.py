#!/usr/bin/env python3
"""
FigCloneChecker v1.3.0 — Modern Windows 11 Fluent Desktop Application
Powered by React + Vite + Tailwind CSS inside a frameless pywebview window,
backed by pure-CPU OpenCV RootSIFT + MAGSAC++ + WB/RT-PCR Strip NCC + WB Forensics + PDF Vector Spectra engines.

Modes:
  - Default        : Launch native frameless Windows 11 Fluent desktop window
  - <file/folder>  : Launch desktop window prefilled with dropped path
  - --cli ...      : Run headless CLI mode (delegates directly to check_figures.py)
  - --web          : Run local Flask UI server and open in default browser
"""

from __future__ import annotations

import ctypes
from datetime import datetime
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Any
import uuid

import cv2
import numpy as np


def get_user_state_dir() -> Path:
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "FigCloneChecker"
    else:
        base = Path.home() / ".fig-clone-checker"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


class _SafeFileStream:
    def __init__(self, log_file: Path) -> None:
        self._path = log_file
        self._lock = threading.Lock()
        self.encoding = "utf-8"

    def write(self, msg: str) -> int:
        if not msg:
            return 0
        try:
            with self._lock, open(self._path, "a", encoding="utf-8", errors="replace") as f:
                f.write(msg)
        except Exception:
            pass
        return len(msg)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def _ensure_safe_stdio() -> Path:
    log_path = get_user_state_dir() / "app.log"
    if "--cli" not in sys.argv:
        stream = _SafeFileStream(log_path)
        if sys.stdout is None:
            sys.stdout = stream  # type: ignore[assignment]
        if sys.stderr is None:
            sys.stderr = stream  # type: ignore[assignment]
    return log_path


APP_LOG_PATH = _ensure_safe_stdio()

from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from werkzeug.serving import make_server

from check_figures import main as cli_main
from figcheck import __version__
from figcheck.extractor import (
    ExtractedFigureDoc,
    ExtractedPanel,
    SUPPORTED_DOC_EXTS,
    VectorCurve,
    collect_input_files,
    extract_figures_from_file,
    read_image_unicode,
)
from figcheck.forensics import render_forensic_filter
from figcheck.pipeline import run_pipeline
from figcheck.reporter import build_excel_report, build_word_report


def get_frontend_dist_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "frontend" / "dist"
    return Path(__file__).resolve().parent / "frontend" / "dist"


def get_app_icon_path() -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "assets" / "app-icon.ico")
    candidates.append(get_app_dir() / "assets" / "app-icon.ico")
    candidates.append(Path(__file__).resolve().parent / "assets" / "app-icon.ico")
    for p in candidates:
        if p.exists() and p.is_file():
            return p
    return None


def _show_win_error(title: str, message: str) -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
        except Exception:
            pass


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "JOA0O.FigCloneChecker.Desktop.1"
            )
        except Exception:
            pass


CONFIG_PATH = get_user_state_dir() / "settings.json"
HISTORY_PATH = get_user_state_dir() / "history.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "sensitivity": "standard",
    "auto_split": True,
    "check_intra_copymove": True,
    "check_wb_retouch": True,
    "check_wb_strips": True,
    "check_vector_spectra": True,
    "filter_charts": True,
    "filter_smart_fp": True,
    "cross_doc_compare": False,
    "recursive": False,
    "default_output_dir": "",
}


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    if CONFIG_PATH.exists():
        try:
            loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update({k: loaded[k] for k in DEFAULT_SETTINGS if k in loaded})
        except Exception:
            pass
    return data


def save_settings(payload: dict[str, Any]) -> dict[str, Any]:
    cur = load_settings()
    for k in DEFAULT_SETTINGS:
        if k in payload:
            cur[k] = payload[k]
    if cur.get("sensitivity") not in ("relaxed", "standard", "strict"):
        cur["sensitivity"] = "standard"
    CONFIG_PATH.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return cur


def load_history() -> list[dict[str, Any]]:
    if HISTORY_PATH.exists():
        try:
            items = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(items, list):
                return items[:50]
        except Exception:
            pass
    return []


def append_history(entry: dict[str, Any]) -> None:
    items = load_history()
    items.insert(0, entry)
    HISTORY_PATH.write_text(json.dumps(items[:50], ensure_ascii=False, indent=2), encoding="utf-8")


def _synth_demo_texture(seed: int, size: tuple[int, int] = (320, 320)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = size
    low = cv2.resize(rng.normal(120, 24, (h // 16, w // 16)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    mid = cv2.resize(rng.normal(0, 16, (h // 6, w // 6)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    fine = rng.normal(0, 5, (h, w)).astype(np.float32)
    gray = np.clip(low + mid + fine + 55, 25, 245).astype(np.uint8)
    bgr = np.stack([
        np.clip(gray * 0.96 + 8, 0, 255).astype(np.uint8),
        np.clip(gray * 0.84, 0, 255).astype(np.uint8),
        np.clip(gray * 0.94 + 10, 0, 255).astype(np.uint8),
    ], axis=2)
    for _ in range(55):
        cx, cy = int(rng.integers(16, w - 16)), int(rng.integers(16, h - 16))
        rx, ry = int(rng.integers(5, 14)), int(rng.integers(4, 12))
        cv2.ellipse(
            bgr, (cx, cy), (rx, ry), float(rng.uniform(0, 180)), 0, 360,
            (int(rng.integers(90, 170)), int(rng.integers(38, 92)), int(rng.integers(75, 148))), -1, cv2.LINE_AA
        )
    return cv2.GaussianBlur(bgr, (3, 3), 0.5)


def _synth_demo_wb(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = 140, 380
    bg = np.repeat(np.linspace(212, 224, w, dtype=np.float32)[None, :], h, axis=0) + rng.normal(0, 5.2, (h, w)).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for lane in range(6):
        cx = 36 + lane * 60
        bg -= float(rng.uniform(80, 130)) * np.exp(-(((xx - cx) ** 2) / (2 * 14.0 ** 2) + ((yy - 68.0) ** 2) / (2 * 9.0 ** 2)))
    bg[:, 192:] = np.clip(bg[:, 192:] - 26.0, 10, 250)
    gel = np.clip(bg, 10, 250).astype(np.uint8)
    gel[20:54, 96:162] = 216
    return cv2.cvtColor(gel, cv2.COLOR_GRAY2BGR)


def _build_demo_result(demo_dir: Path) -> dict[str, Any]:
    """Generate a fast 4-finding interactive demo showcasing all 4 detection engines & Overlay Slider."""
    im_a = _synth_demo_texture(301, (320, 320))
    im_b = cv2.flip(cv2.rotate(im_a, cv2.ROTATE_90_CLOCKWISE), 1)
    im_cm = _synth_demo_texture(302, (380, 380))
    im_cm[210:330, 220:340] = im_cm[35:155, 40:160]
    im_wb = _synth_demo_wb(303)

    # Demo shifted XRD vector curves
    rng = np.random.default_rng(304)
    xs = np.linspace(80.0, 500.0, 120)
    y1 = 120.0 + 62.0 * np.exp(-((xs - 195.0) / 14.0) ** 2) + 46.0 * np.exp(-((xs - 340.0) / 17.0) ** 2) + rng.normal(0, 2.0, len(xs))
    y2 = y1 + 85.0
    c1 = VectorCurve("P3_XRD_Ctrl", "Demo_Manuscript", 3, np.column_stack([xs, y1]), (0.06, 0.16, 0.26), (80, 120, 500, 200))
    c2 = VectorCurve("P3_XRD_Scaffold", "Demo_Manuscript", 3, np.column_stack([xs, y2]), (0.86, 0.15, 0.15), (80, 205, 500, 285))

    doc = ExtractedFigureDoc(
        doc_id="Demo_Manuscript",
        source_path="<built-in demo>",
        file_type="pdf",
        panels=[
            ExtractedPanel("Fig1_Control", "Demo_Manuscript", "<demo>", 1, "Fig1", 1, 320, 320, im_a, "microscopy_like"),
            ExtractedPanel("Fig2_Treat_FlipRot", "Demo_Manuscript", "<demo>", 2, "Fig2", 1, 320, 320, im_b, "microscopy_like"),
            ExtractedPanel("Fig3_Micro_CopyMove", "Demo_Manuscript", "<demo>", 2, "Fig3", 1, 380, 380, im_cm, "microscopy_like"),
            ExtractedPanel("Fig4_WB_Blot", "Demo_Manuscript", "<demo>", 3, "Fig4", 1, 380, 140, im_wb, "western_blot_like"),
        ],
        vector_curves=[c1, c2],
        raw_image_count=4,
    )
    return run_pipeline([doc], evidence_dir=demo_dir)


class BackendState:
    def __init__(self, initial_path: str = "") -> None:
        self.initial_path = initial_path
        self.jobs: dict[str, dict[str, Any]] = {}
        self.jobs_lock = threading.Lock()
        self.work_tmp = Path(tempfile.mkdtemp(prefix="figclone_work_"))
        self.upload_dir = self.work_tmp / "uploads"
        self.demo_dir = self.work_tmp / "demo_evidence"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.demo_dir.mkdir(parents=True, exist_ok=True)
        self._demo_cache: dict[str, Any] | None = None

    def get_demo(self) -> dict[str, Any]:
        if self._demo_cache is None:
            self._demo_cache = _build_demo_result(self.demo_dir)
        return self._demo_cache

    def create_job(self) -> str:
        jid = uuid.uuid4().hex[:12]
        with self.jobs_lock:
            self.jobs[jid] = {
                "job_id": jid,
                "status": "running",
                "logs": [],
                "result": None,
                "error": None,
                "outputs": {},
            }
        return jid

    def log_job(self, jid: str, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        with self.jobs_lock:
            if jid in self.jobs:
                self.jobs[jid]["logs"].append(f"[{ts}] {msg}")

    def finish_job(self, jid: str, result: dict[str, Any], outputs: dict[str, str]) -> None:
        with self.jobs_lock:
            if jid in self.jobs:
                self.jobs[jid]["status"] = "done"
                self.jobs[jid]["result"] = result
                self.jobs[jid]["outputs"] = outputs

    def fail_job(self, jid: str, err: str) -> None:
        with self.jobs_lock:
            if jid in self.jobs:
                self.jobs[jid]["status"] = "error"
                self.jobs[jid]["error"] = err
                self.jobs[jid]["logs"].append(f"[ERROR] {err}")

    def get_job(self, jid: str) -> dict[str, Any] | None:
        with self.jobs_lock:
            j = self.jobs.get(jid)
            return dict(j) if j else None


def _pick_via_tk(is_folder: bool) -> str:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        if is_folder:
            return filedialog.askdirectory(title="Select Manuscript / Figure Folder") or ""
        return (
            filedialog.askopenfilename(
                title="Select PDF, DOCX, or Image",
                filetypes=[
                    ("Supported Files", "*.pdf *.docx *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp"),
                    ("PDF Documents", "*.pdf"),
                    ("Word Documents", "*.docx"),
                    ("Images", "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp"),
                    ("All Files", "*.*"),
                ],
            )
            or ""
        )
    finally:
        root.destroy()


def create_app(state: BackendState) -> Flask:
    dist_dir = get_frontend_dist_dir()
    app = Flask(__name__, static_folder=str(dist_dir), static_url_path="")

    @app.route("/")
    def index() -> Any:
        if (dist_dir / "index.html").exists():
            return send_from_directory(str(dist_dir), "index.html")
        return jsonify({"error": "Frontend dist not built yet."}), 500

    @app.route("/<path:asset_path>")
    def serve_assets(asset_path: str) -> Any:
        full = dist_dir / asset_path
        if full.exists() and full.is_file():
            return send_from_directory(str(dist_dir), asset_path)
        if (dist_dir / "index.html").exists():
            return send_from_directory(str(dist_dir), "index.html")
        return jsonify({"error": "Not found"}), 404

    @app.get("/api/bootstrap")
    def api_bootstrap() -> Any:
        return jsonify({
            "version": __version__,
            "initial_path": state.initial_path,
            "settings": load_settings(),
            "history": load_history(),
            "demo_result": state.get_demo(),
            "supported_exts": sorted(SUPPORTED_DOC_EXTS),
        })

    @app.get("/api/image")
    def api_serve_local_image() -> Any:
        p = Path(request.args.get("path", ""))
        if not p.exists() or not p.is_file():
            return jsonify({"error": "Image not found"}), 404
        return send_file(str(p), mimetype="image/png")

    @app.get("/api/filter-image")
    def api_filter_image() -> Any:
        """Render Sherloq-style forensic filter (original|clahe|false_color|ela|noise_map|gradient) on the fly."""
        p = Path(request.args.get("path", ""))
        mode = request.args.get("mode", "original")
        if not p.exists() or not p.is_file():
            return jsonify({"error": "Image not found"}), 404
        bgr = read_image_unicode(p)
        if bgr is None:
            return jsonify({"error": "Cannot decode image"}), 400
        # Cap display size for instantaneous UI responsiveness
        h, w = bgr.shape[:2]
        if max(h, w) > 960:
            sc = 960.0 / float(max(h, w))
            bgr = cv2.resize(bgr, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
        out = render_forensic_filter(bgr, mode)
        ok, buf = cv2.imencode(".png", out)
        if not ok:
            return jsonify({"error": "Encode failed"}), 500
        return Response(buf.tobytes(), mimetype="image/png")

    @app.get("/api/settings")
    def api_get_settings() -> Any:
        return jsonify(load_settings())

    @app.post("/api/settings")
    def api_save_settings() -> Any:
        return jsonify(save_settings(request.get_json(silent=True) or {}))

    @app.get("/api/history")
    def api_history() -> Any:
        return jsonify({"items": load_history()})

    @app.post("/api/history/load")
    def api_history_load() -> Any:
        jp = Path(str((request.get_json(silent=True) or {}).get("json_path") or ""))
        if not jp.exists():
            return jsonify({"error": f"Audit JSON not found: {jp}"}), 404
        return jsonify({"result": json.loads(jp.read_text(encoding="utf-8"))})

    @app.post("/api/upload")
    def api_upload() -> Any:
        files = request.files.getlist("files")
        if not files:
            return jsonify({"error": "No files uploaded"}), 400
        bdir = state.upload_dir / datetime.now().strftime("%H%M%S_%f")
        bdir.mkdir(parents=True, exist_ok=True)
        saved: list[str] = []
        for f in files:
            dest = bdir / Path(f.filename or "image.png").name
            f.save(str(dest))
            saved.append(str(dest))
        return jsonify({"path": saved[0] if len(saved) == 1 else str(bdir), "files": saved})

    @app.post("/api/run/batch")
    def api_run_batch() -> Any:
        payload = request.get_json(silent=True) or {}
        input_str = str(payload.get("input_path") or "").strip()
        if not input_str:
            return jsonify({"error": "Please select or drop a PDF, DOCX, image, or folder."}), 400
        target = Path(input_str)
        if not target.exists():
            return jsonify({"error": f"Path not found: {target}"}), 404

        s = load_settings()
        recursive = bool(payload.get("recursive", s["recursive"]))
        auto_split = bool(payload.get("auto_split", s["auto_split"]))
        check_cm = bool(payload.get("check_intra_copymove", s["check_intra_copymove"]))
        check_wb = bool(payload.get("check_wb_retouch", s["check_wb_retouch"]))
        check_wb_strips = bool(payload.get("check_wb_strips", s["check_wb_strips"]))
        check_sp = bool(payload.get("check_vector_spectra", s["check_vector_spectra"]))
        filter_charts = bool(payload.get("filter_charts", s["filter_charts"]))
        filter_smart_fp = bool(payload.get("filter_smart_fp", s.get("filter_smart_fp", True)))
        cross_doc = bool(payload.get("cross_doc_compare", s["cross_doc_compare"]))
        sensitivity = str(payload.get("sensitivity") or s["sensitivity"])

        out_str = str(payload.get("output_dir") or s.get("default_output_dir") or "").strip()
        if out_str:
            out_dir = Path(out_str)
        else:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            parent = target.parent if target.is_file() else target
            if str(state.upload_dir) in str(parent):
                out_dir = get_user_state_dir() / "reports" / f"fig_audit_{stamp}"
            else:
                out_dir = parent / f"fig_audit_{stamp}"

        jid = state.create_job()

        def _worker() -> None:
            try:
                files = collect_input_files(target, recursive=recursive)
                if not files:
                    state.fail_job(jid, f"No supported PDF/DOCX/image files found in {target}")
                    return
                state.log_job(jid, f"Found {len(files)} file(s). Extracting lossless figures & vector curves...")
                docs = []
                for idx, fp in enumerate(files, 1):
                    state.log_job(jid, f"[{idx}/{len(files)}] Extracting {fp.name} ...")
                    docs.append(extract_figures_from_file(fp, auto_split=auto_split, extract_vectors=check_sp))

                ev_dir = out_dir / "evidence"
                result = run_pipeline(
                    docs,
                    sensitivity=sensitivity,
                    check_intra_copymove=check_cm,
                    check_wb_retouch=check_wb,
                    check_wb_strips=check_wb_strips,
                    check_vector_spectra=check_sp,
                    filter_charts=filter_charts,
                    filter_smart_fp=filter_smart_fp,
                    cross_doc_compare=cross_doc,
                    evidence_dir=ev_dir,
                    progress_cb=lambda m: state.log_job(jid, m),
                )

                out_dir.mkdir(parents=True, exist_ok=True)
                jp = out_dir / "图像与谱图复用取证明细.json"
                xp = out_dir / "科研图像复用与克隆检测明细表.xlsx"
                wp = out_dir / "科研图像复用与克隆统计取证报告.docx"
                state.log_job(jid, "Building 5-sheet color-coded Excel & illustrated Word report...")
                jp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                build_excel_report(result, xp)
                build_word_report(result, wp)

                outputs = {
                    "output_dir": str(out_dir),
                    "json_path": str(jp),
                    "excel_path": str(xp),
                    "word_path": str(wp),
                }
                result["outputs"] = outputs
                sm = result["summary"]
                append_history({
                    "id": jid,
                    "timestamp": sm["generated_at"],
                    "input_name": target.name,
                    "input_path": str(target),
                    "total_docs": sm["total_docs"],
                    "total_panels": sm["total_panels"],
                    "total_vector_curves": sm["total_vector_curves"],
                    "HIGH_CLONE": sm["HIGH_CLONE"],
                    "SUSPICIOUS": sm["SUSPICIOUS"],
                    "outputs": outputs,
                })
                state.log_job(jid, f"Reports & visual proof plates saved to: {out_dir}")
                state.finish_job(jid, result, outputs)
            except Exception as exc:
                state.fail_job(jid, f"{exc}\n{traceback.format_exc()}")

        threading.Thread(target=_worker, daemon=True).start()
        return jsonify({"job_id": jid})

    @app.post("/api/run/compare")
    def api_run_compare() -> Any:
        """Direct 1-image (Copy-Move + WB 照妖镜) or 2-image (Compare A vs B) quick sandbox."""
        files = request.files.getlist("files")
        if not files:
            return jsonify({"error": "Upload 1 image (Copy-Move / WB) or 2 images (Compare A vs B)."}), 400
        bdir = state.upload_dir / f"cmp_{datetime.now().strftime('%H%M%S_%f')}"
        ev_dir = bdir / "evidence"
        bdir.mkdir(parents=True, exist_ok=True)
        docs = []
        for f in files[:6]:
            dest = bdir / Path(f.filename or "img.png").name
            f.save(str(dest))
            docs.append(extract_figures_from_file(dest, auto_split=False, extract_vectors=False))
        res = run_pipeline(
            docs,
            sensitivity=load_settings()["sensitivity"],
            filter_charts=False,
            cross_doc_compare=True,
            evidence_dir=ev_dir,
        )
        return jsonify({"result": res})

    @app.get("/api/job/<jid>")
    def api_job(jid: str) -> Any:
        job = state.get_job(jid)
        return jsonify(job) if job else (jsonify({"error": "Job not found"}), 404)

    @app.post("/api/open-path")
    def api_open_path() -> Any:
        target = Path(str((request.get_json(silent=True) or {}).get("path") or ""))
        if not target.exists():
            return jsonify({"error": f"Path not found: {target}"}), 404
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return jsonify({"ok": True})

    return app


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_port(port: int, timeout_sec: float = 5.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return True
        except OSError:
            time.sleep(0.05)
    return False


_ACTIVE_WINDOW: Any = None
_WINDOW_MAXIMIZED: bool = False


class DesktopWindowBridge:
    """Zero-attribute pywebview JS-to-Python bridge (eliminates COM reflection freeze)."""

    def minimize(self) -> None:
        if _ACTIVE_WINDOW is not None:
            _ACTIVE_WINDOW.minimize()

    def toggle_maximize(self) -> bool:
        global _WINDOW_MAXIMIZED
        if _ACTIVE_WINDOW is None:
            return False
        if _WINDOW_MAXIMIZED:
            _ACTIVE_WINDOW.restore()
            _WINDOW_MAXIMIZED = False
        else:
            _ACTIVE_WINDOW.maximize()
            _WINDOW_MAXIMIZED = True
        return _WINDOW_MAXIMIZED

    def close(self) -> None:
        if _ACTIVE_WINDOW is not None:
            _ACTIVE_WINDOW.destroy()

    def pick_file(self) -> str:
        if _ACTIVE_WINDOW is None:
            return _pick_via_tk(is_folder=False)
        import webview

        ft = (
            "Supported Files (*.pdf;*.docx;*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp;*.webp)",
            "PDF Documents (*.pdf)",
            "Word Documents (*.docx)",
            "Images (*.png;*.jpg;*.jpeg;*.tif;*.tiff)",
            "All Files (*.*)",
        )
        res = _ACTIVE_WINDOW.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=ft)
        return str(res[0]) if res and len(res) > 0 else ""

    def pick_folder(self) -> str:
        if _ACTIVE_WINDOW is None:
            return _pick_via_tk(is_folder=True)
        import webview

        res = _ACTIVE_WINDOW.create_file_dialog(webview.FOLDER_DIALOG)
        return str(res[0]) if res and len(res) > 0 else ""


def main() -> int:
    if "--cli" in sys.argv:
        sys.argv.remove("--cli")
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        return cli_main()

    _set_windows_app_id()
    web_mode = "--web" in sys.argv
    if web_mode:
        sys.argv.remove("--web")

    initial = ""
    if len(sys.argv) >= 2 and Path(sys.argv[1]).exists():
        initial = str(Path(sys.argv[1]).resolve())

    state = BackendState(initial_path=initial)
    flask_app = create_app(state)
    port = _pick_free_port()
    url = f"http://127.0.0.1:{port}/"

    http_server = make_server("127.0.0.1", port, flask_app, threaded=True)
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    _wait_for_port(port, timeout_sec=5.0)

    if web_mode:
        import webbrowser

        print(f"FigCloneChecker Web UI running at {url}")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            http_server.shutdown()
            return 0

    try:
        global _ACTIVE_WINDOW
        import webview

        icon_path = get_app_icon_path()
        wv_storage = get_user_state_dir() / "webview2_cache"
        wv_storage.mkdir(parents=True, exist_ok=True)

        bridge = DesktopWindowBridge()
        win = webview.create_window(
            title=f"FigCloneChecker v{__version__}",
            url=url,
            width=1400,
            height=860,
            min_size=(1080, 680),
            frameless=True,
            easy_drag=False,
            focus=True,
            js_api=bridge,
            background_color="#F8FAFC",
        )
        _ACTIVE_WINDOW = win
        webview.start(
            debug=False,
            private_mode=False,
            storage_path=str(wv_storage),
            icon=str(icon_path) if icon_path else None,
        )
        http_server.shutdown()
        return 0
    except Exception:
        err_trace = traceback.format_exc()
        crash_log = get_user_state_dir() / "crash.log"
        crash_log.write_text(
            f"[{datetime.now().isoformat()}] Modern WebView2 startup failed:\n{err_trace}\n",
            encoding="utf-8",
        )
        try:
            from gui_app import main as tk_main

            return tk_main()
        except Exception:
            _show_win_error("FigCloneChecker Startup Error", f"Failed to launch UI. See:\n{crash_log}")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
