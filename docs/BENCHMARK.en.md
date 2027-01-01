# FigClone-Bench-30 Benchmark Report

[简体中文](BENCHMARK.md) | **English**

**FigClone-Bench-30** is a 100% offline, deterministic, copyright-free synthetic benchmark suite (inspired by `phillipecardenuto/rsiil`) built into `benchmarks/run_benchmark.py`. It evaluates both **recall** across 15 realistic biomedical & materials-science image/spectra forgery modes (including **P0 narrow WB/RT-PCR strips** and **P1 small dim-fluorescence panels with 1 px gutters**) and **specificity** across 15 challenging authentic scientific controls (including `v1.3.0` zoom-in ROI callout insets, pastel-gradient schematics/GAs, SEM+EDS elemental mapping, thick-framed WBs, and `v1.4.0` confluent 3-channel RGB fluorescence triads with 0-px touching seams, dark-panel centered white banners + benchtop mm rulers, horizontal adjacent SEM magnification steps + gradient UI buttons, and bleached low-grain Bio-Rad WBs).

## Summary Metrics (`v1.4.0`, Pure CPU)

| Metric | Result |
|---|---|
| **Benchmark Suite** | `FigClone-Bench-30` (15 Authentic Controls + 15 Forgery Modes) |
| **Offline Unit Tests (`tests/test_core.py`)** | **9 / 9 passed** |
| **Overall Exact Accuracy** | **30 / 30 (100.0%)** |
| **Forgery Precision / Recall** | **100.0% / 100.0%** |
| **Authentic Scientific Figures FPR** | **0.0% (0 / 15)** |
| **Total Wall-Clock Runtime (CPU)** | **2.15 s** |

## Case-by-Case Results

| Case ID | Scenario | Expected | Observed | Engine Hit(s) | Status | Time |
|---|---|---|---|---|---|---|
| `F01_auth_microscopy_bars` | Authentic: 4 independent microscopy panels sharing identical `100 μm` scale bars & `a/b/c/d` labels | `NORMAL` | `NORMAL` | 0 | PASS | 0.10 s |
| `F02_auth_fluorescence` | Authentic: 3 independent multi-channel fluorescence panels | `NORMAL` | `NORMAL` | 0 | PASS | 0.08 s |
| `F03_auth_western_blot` | Authentic: Clean noisy 6-lane grayscale Western Blot | `NORMAL` | `NORMAL` | 0 | PASS | 0.04 s |
| `F04_auth_compound_pdf` | Authentic: 4-panel compound PDF figure (split & verified) | `NORMAL` | `NORMAL` | 0 | PASS | 0.06 s |
| `F05_auth_xrd_spectra` | Authentic: 4 distinct XRD vector spectra curves + axes/frame | `NORMAL` | `NORMAL` | 0 | PASS | 0.00 s |
| `F06_auth_similar_texture` | Authentic: 2 visually similar dense brightfield cell textures | `NORMAL` | `NORMAL` | 0 | PASS | 0.06 s |
| `F19_auth_narrow_wb_stack` | Authentic: 3 independent stacked narrow Western Blot strips | `NORMAL` | `NORMAL` | 0 | PASS | 0.01 s |
| `F23_auth_zoom_inset_callout` | Authentic (**v1.3**): Low-mag overview with drawn ROI callout box + `2.3×` zoom inset below | `NORMAL` | `NORMAL` | 0 | PASS | 0.05 s |
| `F24_auth_pastel_schematic_icons` | Authentic (**v1.3**): Pastel-gradient mechanism schematic containing repeated vector icons | `NORMAL` | `NORMAL` | 0 | PASS | 0.01 s |
| `F25_auth_ga_cross_page_pdf` | Authentic (**v1.3**): 2-page PDF with Page-1 Graphical Abstract repeated as Page-2 Fig 1 Schematic | `NORMAL` | `NORMAL` | 0 | PASS | 0.01 s |
| `F26_auth_sem_eds_and_framed_wb` | Authentic (**v1.3**): Same-FOV SEM + EDS maps (Merge/C/O) + thick-black-framed WB strips | `NORMAL` | `NORMAL` | 0 | PASS | 0.07 s |
| `F27_auth_confluent_fluoro_triad` | Authentic (**v1.4**): Confluent 3-channel RGB fluorescence triad + white scale bars + `0 px` touching seam | `NORMAL` | `NORMAL` | 0 | PASS | 0.05 s |
| `F28_auth_banner_and_ruler` | Authentic (**v1.4**): Dark fluorescence panels sharing centered white top banner + benchtop mm ruler | `NORMAL` | `NORMAL` | 0 | PASS | 0.05 s |
| `F29_auth_horiz_sem_and_buttons` | Authentic (**v1.4**): Horizontal adjacent SEM magnification step + silver-gradient `"Merge"` buttons | `NORMAL` | `NORMAL` | 0 | PASS | 0.05 s |
| `F30_auth_bleached_wb_stack` | Authentic (**v1.4**): 3 independent bleached low-grain Bio-Rad light-film WB strips | `NORMAL` | `NORMAL` | 0 | PASS | 0.02 s |
| `F07_exact_duplicate` | Forgery: Exact cross-panel reuse | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.068 s |
| `F08_rotated_37deg` | Forgery: Arbitrary-angle (`37°`) rotated panel reuse | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.057 s |
| `F09_mirror_horizontal` | Forgery: Horizontal mirror flip (`Mirror-H`) | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.064 s |
| `F10_mirror_vertical` | Forgery: Vertical mirror flip (`Mirror-V`) | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.063 s |
| `F11_crop_rescale_shift` | Forgery: Local 65% crop + `1.3×` zoom + translation | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.062 s |
| `F12_fluoro_color_swap` | Forgery: Fluorescence green ↔ red channel swap + brightness shift | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.075 s |
| `F13_intra_copymove_shift` | Forgery: Intra-panel translated Copy-Move cloning | `ANOMALY` | `HIGH_CLONE` | Copy-Move (1) | PASS | 0.040 s |
| `F14_intra_copymove_rot` | Forgery: Intra-panel rotated (`28°`) Copy-Move cloning | `ANOMALY` | `HIGH_CLONE` | Copy-Move (1) | PASS | 0.042 s |
| `F15_wb_splice_retouch` | Forgery: WB hard vertical lane splice seam + zero-noise erased patch | `ANOMALY` | `HIGH_CLONE` | WB Forensics (1) | PASS | 0.022 s |
| `F16_xrd_shifted_clone` | Forgery: PDF vector XRD vertical-shift + re-colored curve clone | `ANOMALY` | `HIGH_CLONE` | Vector Spectra (1) | PASS | 0.001 s |
| `F17_ftir_scaled_clone` | Forgery: PDF vector FTIR `1.3×` linear-scaled + shifted curve clone | `ANOMALY` | `HIGH_CLONE` | Vector Spectra (1) | PASS | 0.000 s |
| `F18_e2e_2page_pdf` | End-to-End 2-page PDF: cross-page image reuse + shifted XRD vector | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) + Spectra (1) | PASS | 0.115 s |
| `F20_p0_narrow_wb_clone` | Forgery (**P0**): Narrow Western Blot strip horizontal-flip clone | `ANOMALY` | `HIGH_CLONE` | WB Strip NCC (1) | PASS | 0.013 s |
| `F21_p0_rtpcr_gel_rot180` | Forgery (**P0**): Dark-background RT-PCR agarose gel `180°` rotated clone | `ANOMALY` | `HIGH_CLONE` | WB Strip NCC (1) | PASS | 0.011 s |
| `F22_p1_small_fluoro_1px` | Forgery (**P1**): Small (`<220 px`) dim-fluorescence reuse split by `1 px` gutter | `ANOMALY` | `HIGH_CLONE` | Cross-Panel (1) | PASS | 0.045 s |

## Reproducing Locally

```bash
pip install -r requirements.txt
python tests/test_core.py
python benchmarks/run_benchmark.py
```

Raw machine-readable metrics are persisted in [`benchmarks/benchmark_results.json`](../benchmarks/benchmark_results.json).
