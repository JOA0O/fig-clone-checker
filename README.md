<p align="center">
  <img src="assets/app-icon.png" width="96" height="96" alt="FigCloneChecker App Icon" />
</p>

<h1 align="center">FigCloneChecker</h1>

<p align="center">
  <strong>Offline Pure-CPU Biomedical Image, Narrow WB/RT-PCR Strip &amp; PDF Vector Spectra Forensics Tool</strong><br/>
  <sub>科研论文图像复用、WB 窄条带与矢量谱图克隆本地取证工具 · RootSIFT + MAGSAC++ · WB Strip NCC · Copy-Move · Sherloq Inspector · XRD/FTIR Vector NCC</sub>
</p>

<p align="center">
  <strong>English</strong> &nbsp;|&nbsp; <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/JOA0O/fig-clone-checker/releases"><img src="https://img.shields.io/badge/release-v1.4.0-0F2942?style=flat-square" alt="Release v1.4.0" /></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square" alt="Python 3.10+" />
  <a href="docs/BENCHMARK.en.md"><img src="https://img.shields.io/badge/Bench--30_Accuracy-100%25_(30%2F30)-2E7D32?style=flat-square" alt="Benchmark 100%" /></a>
  <a href="docs/BENCHMARK.en.md"><img src="https://img.shields.io/badge/Authentic_FPR-0.0%25-059669?style=flat-square" alt="FPR 0%" /></a>
  <img src="https://img.shields.io/badge/runtime-Pure_CPU_Offline-475569?style=flat-square" alt="Pure CPU Offline" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MITNC--1.1-475569?style=flat-square" alt="License: MITNC-1.1" /></a>
</p>

---

**FigCloneChecker** is a **100% offline, zero-GPU, pure-CPU** image, Western blot narrow-strip, and vector-spectra forensics tool designed for academic authors and journal research-integrity editors—completing the local Research Integrity suite alongside **[RefIntegrityChecker](https://github.com/JOA0O/ref-integrity-checker)** and **[NumIntegrityChecker](https://github.com/JOA0O/num-integrity-checker)**.

> **中文简介**：面向生物医学与材料期刊编辑及作者投稿前自检的 **100% 本地纯 CPU、零显卡、免安装** 图像与谱图查重取证工具（与 `RefIntegrityChecker`、`NumIntegrityChecker` 组成科研诚信本地三件套）。**v1.4.0** 基于真实期刊校样大样本实战加固，集成 **RootSIFT + MAGSAC++**、**高密三通道荧光/三联体/半尺幅缩略图防误报**、**暗底居中白字标题栏与台式标尺拦截**、**高低倍横向/纵向放大选框与机理示意图/GA 智能豁免**、**P0 WB/RT-PCR 窄条带双通道密集 NCC（含漂白膜背景门控与渐变文字按钮拦截）**、**单图内 Copy-Move**、**Sherloq 风格 6 路照妖镜** 及 **PDF 矢量谱图（XRD/FTIR）平移克隆检测**，附带**几何校正叠合滑块**、多 Sheet 彩色 Excel 与嵌红框图 Word 报告。完整中文文档请见 **[README.zh-CN.md](README.zh-CN.md)**。

---

## System Architecture

![FigCloneChecker Architecture](docs/architecture.en.svg)

---

## What's New in `v1.4.0`

- **Confluent 3-Channel Fluorescence, Split-Channel Triads & Touching-Seam Splitting**: Upgrades `_is_dark_fluoro_panel` & `_is_legitimate_fluoro_merge` to exclude white scale-bar/label halos, support dense confluent monolayers & 3-color RGB merges, recognize sparse-puncta merges (`Live + faint Dead`, `DAPI + sparse dots`) and full-FOV rescaled single-channel thumbnails (`0.40×–2.50×`), adds **Rule M3 (Verified Split-Channel + Merge Triad)** for co-localized nuclear stains (e.g., `Olig2 + DAPI + Merge` in the same row/column), makes **Rule M2** symmetric across horizontal rows & vertical columns, raises compound split depth to `5`, and splits `0-px` touching `[R | G | B | Merge]` strips automatically.
- **Dark-Panel Top/Bottom Title Banners, Benchtop Rulers & Gradient UI Buttons**: Masks centered white/yellow typography banners in the top/bottom 20% of dark fluorescence panels + adds robust `p90–p10` inner-spread gating (blocking 1-outlier box stretch); rejects periodic millimeter rulers (`is_periodic_ruler_or_bar_graphic`), tightly cropped vertical bar charts, low-saturation pastel vector cartoons (`S3`), and silver-gradient `"Merge"` typography banners inside WB strip extraction (`sharp_ink >= 0.45`).
- **Horizontal SEM Magnification Steps & Bleached Light-Film WB Gate**: Extends `_is_legitimate_zoom_inset` to directly adjacent horizontal magnification sequences (`2 μm → 1 μm → 500 nm`), and adds horizontal gradient (`Sobel_x`) + top/bottom membrane-background gating for overexposed/bleached grainless Bio-Rad WB strips—slashing real-manuscript proof alerts by **>60%** while keeping **17/20** recall on real retracted fraud papers unchanged.

### Previous Highlights (`v1.3.0`)

- **Zoom-In Callout Inset Exemption (`_is_legitimate_zoom_inset`)**: Automatically detects drawn solid/dashed ROI callout boxes (black, white, or colored) on low-magnification overview panels—as well as aligned vertical magnification stacks and dual-scale-bar captions—so legitimate histology/EM zoom insets (`1 mm → 500 μm`) never trigger false `CROP_RESCALE` alerts while unmarked fraudulent crops (`F11_crop_rescale_shift`) remain 100% caught.
- **Graphical Abstract (GA) & Pastel-Gradient Schematic Guard**: Combines PDF Page-1 Abstract-adjacent GA & whole-figure schematic caption layout analysis with a pure-pixel zero-sensor-noise (`3×3` median residual) + 2nd-order planar Laplacian classifier to filter BioRender/Illustrator pastel-gradient mechanism diagrams and vector clip-art icons—eliminating both intra-schematic icon Copy-Move FPs and cross-page GA↔Figure 1 Schematic reuse FPs (with a photographic-tissue pixel safeguard so stained tissue photos labeled `"Schematic representation..."` are never skipped).
- **Same-FOV Multi-Modal & Multi-Channel Grid Exemption (`SEM + EDS` & Fluorescence Stacks)**: Exempts upright `1.0×` same-parent `SEM/Brightfield ↔ Pseudo-Color Overlay`, companion-SEM `EDS/EDX` elemental mapping sets (`Merge / C / N / O / ...`), co-localized black-background `Phalloidin + DAPI` merges, and multi-column zero-expression control rows (`Live / Dead=0 / Merge`), while preserving 100% recall on fraudulent `Green ↔ Red` channel swaps (`F12`).
- **Thick-Framed WB Narrow-Strip Trimming**: Anti-aliased lookahead black-box border peeling prevents `300 DPI` thick rectangular frames from inflating narrow-strip NCC.

### Core Foundations (`v1.2.0` & Earlier)

- **P0 Western Blot & RT-PCR Narrow-Strip Engine (`figcheck/wb_strip.py`)**: Conventional keypoint matchers starve on `25–120 px` narrow gel bands. FigCloneChecker now morphologically isolates both light-film dark-band WBs and dark-background bright-band RT-PCR gels from compound figures and runs dual-channel (**dense 2D + high-pass band-contour/grain detail**) `TM_CCOEFF_NORMED` matching across exact/shifted, H-flip, V-flip, 180° rotation, polarity-inverted, and partial (≥3-lane) splices—exporting 3-row proof plates and aligned overlay pairs.
- **P1 Small-Panel & Fine-Seam Recall Boost**: Adds a 1 px fine-gutter divider fallback and a 0 px-gap dark-fluorescence/brightfield modality seam splitter, plus automatic `2×` cubic upsampling with low-contrast fluorescence SIFT (`contrastThreshold=0.020`) and adaptive inlier gating for `<220 px` subpanels.
- **Anti-Overfitting Hardening (`v1.1.0+`)**: Trims white text headers/footers, automatically skips charts, legends, hatched bars, HPLC grids, discrete-color heatmap tables, and `RETRACTED` watermarks, masks all four corners' labels and white/black/yellow scale bars, gates matches on photographic content & anisotropy (`<= 1.45`), and filters legitimate Single-Channel vs. Merge fluorescence pairs.
- **Paper-by-Paper Batch Mode**: Scanning a folder of multiple PDFs isolates each manuscript by default (`cross_doc_compare=False`, with an explicit **Cross-Document Check** toggle), presenting clean `◀ Prev / Next ▶` paper cards, per-paper KPIs, Excel summary sheet, and per-paper Word sections.

---

## Six Local-CPU Forensic Engines

| Engine | What It Detects | Open-Source / Algorithmic Basis | Built-in Anti-False-Positive Guard |
|---|---|---|---|
| **1. Lossless Extractor & Fine-Seam Splitter** | Compound PDF / DOCX figures (`Fig. 2a–f`) & multi-paper folders | PyMuPDF raw extraction + layout/caption GA detector + zero-noise gradient schematic classifier | Rejects charts, legends, pastel BioRender schematics, Page-1 GAs & watermarks; auto-masks 4 corners' tags & scale bars |
| **2. Cross-Panel Reuse (`O(2)` + P1 2×)** | Exact reuse, arbitrary rotation, H/V flips, unmarked crop/zoom, brightness & fluorescence green↔red swaps (including `<220 px` dim panels) | `researchintegrity/copy-move-detection-keypoint` (**RootSIFT + `cv2.USAC_MAGSAC`**) | ROI callout-box zoom-inset filter + SEM/EDS & fluorescence multi-channel grid filter + photographic box gate + **post-warp pixel NCC** |
| **3. P0 WB / RT-PCR Narrow-Strip NCC** | Cloned, flipped, 180°-rotated, inverted, or ≥3-lane spliced narrow gel strips (`22–135 px` tall) | Morphological strip isolation + dual-channel dense & high-pass `TM_CCOEFF_NORMED` | Rejects featureless/flat boxes & multi-color plots; requires both full-band and high-pass grain/contour correlation |
| **4. Intra-Panel Copy-Move** | Translated AND rotated region cloning inside a single microscopy or gel panel | RootSIFT distant self-KNN + `estimateAffinePartial2D` RANSAC | Requires disjoint source/target hulls ($\text{IoU} \le 0.16$) + warped patch NCC $\ge 0.52$ |
| **5. WB Splice & Sherloq Filters** | Hard vertical lane splice seams, erased zero-noise flat patches, plus 6 live views (CLAHE, Inferno, ELA, Noise Map, Gradient) | `GuidoBartoli/sherloq` | Flank-verified texture check skips white-background charts, borders & bar edges; requires persistent step ($\ge 65\%$ height, $Z \ge 7.0$) |
| **6. PDF Vector Spectra Clones** | Vertically shifted, re-colored, or linearly scaled XRD / FTIR / Raman / release curves directly inside PDFs | PyMuPDF `page.get_drawings()` + high-pass detrended NCC | Rejects axes, boxes, and smooth straight lines; matches microscopic noise spikes ($r > 0.985$ or detrended NCC $> 0.85$) |

---

## Benchmark Results (`FigClone-Bench-30`)

Evaluated on **`FigClone-Bench-30`** (inspired by `phillipecardenuto/rsiil` synthetic compound-figure benchmarking; 100% offline, deterministic, copyright-free):

| Metric | Measured Result |
|---|---|
| **Offline Unit Tests** (`tests/test_core.py`) | **9 / 9 passed** (`~1.3 s`) |
| **Bench-30 Exact Accuracy** | **30 / 30 (100.0%)** (`2.15 s`) |
| **Forgery Precision / Recall** | **100.0% / 100.0%** (`15 / 15` caught) |
| **Authentic Scientific Figures FPR** | **0.0% (0 / 15)** (scale-bar controls, fluorescence, clean WB, compound PDF, 4 distinct XRD curves, similar cell textures, 3 independent narrow WB strips, zoom callout inset, pastel mechanism schematic, Page-1 GA cross-page repeat, SEM+EDS & thick-framed WBs, confluent RGB triad + 0-px seam, dark-panel banner + mm ruler, horizontal SEM zoom + UI buttons, bleached clean Bio-Rad WBs) |

> Full 30-case breakdown & reproduction steps: **[Benchmark Report (docs/BENCHMARK.en.md)](docs/BENCHMARK.en.md)** ([中文版](docs/BENCHMARK.md)).

---

## Quick Start

### Option 1: Standalone Windows EXE (Zero Python / Zero GPU Required)
1. Download `FigCloneChecker-v1.4.0-win64.exe` from **[GitHub Releases](https://github.com/JOA0O/fig-clone-checker/releases)** (~98 MB, 100% offline, ~2 s cold start).
2. Double-click to open the Win11 Fluent Desktop App—drag & drop a PDF, DOCX, image folder, or multi-paper directory, try the **Built-in 4-Case Forensics Sandbox**, inspect hits with the **Aligned Overlay Slider / Split Wipe / 6 Live WB Filters**, or run `--cli` for headless automation.

### Option 2: Run from Python Source (Windows / macOS / Linux)
```bash
git clone https://github.com/JOA0O/fig-clone-checker.git
cd fig-clone-checker
pip install -r requirements.txt

# Launch Modern Win11 Fluent Desktop App (build React UI once)
cd frontend && npm install && npm run build && cd ..
python desktop_app.py

# Headless CLI (single PDF, folder of papers, or pair of images)
python check_figures.py "manuscript.pdf"
python check_figures.py "./author_papers_folder" -o "./fig_audit_out" --recursive
python check_figures.py "./author_papers_folder" --cross-doc   # enable cross-paper check

# Verify offline unit tests & 26-case benchmark
python tests/test_core.py
python benchmarks/run_benchmark.py
```

---

## Disclaimer

> Automated image similarity, narrow-strip NCC, splice seam, and vector-spectra flags are **screening signals** requiring expert visual verification against original uncropped raw data (microscopy TIFFs, uncropped WB exposure films, and raw instrument spectra).

## License

Released under the **[MIT + No Capture License (MITNC-1.1)](LICENSE)** — Copyright © 2026 JOA0O.
