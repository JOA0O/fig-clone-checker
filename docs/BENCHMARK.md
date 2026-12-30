# FigClone-Bench-26 公开基准评测报告

**简体中文** | [English](BENCHMARK.en.md)

**FigClone-Bench-26** 是内置在 `benchmarks/run_benchmark.py` 中的 100% 本地离线、确定性、无版权风险合成评测集（借鉴 `phillipecardenuto/rsiil` 复合科研图合成基准思路），覆盖 **11 组高难真实阴性对照**（含 `v1.3.0` 新增的高低倍局部放大选框、渐变机理示意图/GA、SEM+EDS 元素面扫及粗黑框 WB 防误报校验）与 **15 组典型生物医学/材料造假模式**（含 `v1.2.0` 新增的 **P0 WB/RT-PCR 窄条带克隆** 与 **P1 小图弱荧光 + 1 px 细缝**）。

## 核心评测指标（`v1.3.0`，纯 CPU）

| 指标 | 实测结果 |
|---|---|
| **基准测试集** | `FigClone-Bench-26`（11 组阴性对照 + 15 组造假样例） |
| **离线单元测试 (`tests/test_core.py`)** | **8 / 8 全部通过** |
| **26 组综合精准准确率** | **26 / 26 (100.0%)** |
| **造假检出精确率 / 召回率** | **100.0% / 100.0%** |
| **真实科研图像误报率 (FPR)** | **0.0% (0 / 11)** |
| **纯 CPU 总耗时** | **1.89 秒** |

## 26 组场景逐项结果

| 编号 | 评测场景 | 预期结论 | 实测结论 | 命中引擎 | 结果 | 耗时 |
|---|---|---|---|---|---|---|
| `F01_auth_microscopy_bars` | 阴性对照：4 张独立显微图，均带相同 `100 μm` 比例尺与 `a/b/c/d` 角标 | `NORMAL` | `NORMAL` | 0 | PASS | 0.108 s |
| `F02_auth_fluorescence` | 阴性对照：3 张独立多通道荧光图 | `NORMAL` | `NORMAL` | 0 | PASS | 0.084 s |
| `F03_auth_western_blot` | 阴性对照：干净含噪 6 泳道灰度 WB | `NORMAL` | `NORMAL` | 0 | PASS | 0.043 s |
| `F04_auth_compound_pdf` | 阴性对照：4 子图复合 PDF（自动切分核验无误报） | `NORMAL` | `NORMAL` | 0 | PASS | 0.061 s |
| `F05_auth_xrd_spectra` | 阴性对照：4 条独立 XRD 矢量谱图 + 坐标轴/边框 | `NORMAL` | `NORMAL` | 0 | PASS | 0.000 s |
| `F06_auth_similar_texture` | 阴性对照：2 张高度相似的高密明场细胞纹理 | `NORMAL` | `NORMAL` | 0 | PASS | 0.063 s |
| `F19_auth_narrow_wb_stack` | 阴性对照：3 条独立堆叠窄 WB 条带 | `NORMAL` | `NORMAL` | 0 | PASS | 0.012 s |
| `F23_auth_zoom_inset_callout` | 阴性对照（**v1.3**）：低倍图（带黑色 ROI 选框）+ 同列正下方 `2.3×` 局部放大图 | `NORMAL` | `NORMAL` | 0 | PASS | 0.055 s |
| `F24_auth_pastel_schematic_icons` | 阴性对照（**v1.3**）：柔和蓝橙渐变底色机理示意图（含重复矢量元素图标） | `NORMAL` | `NORMAL` | 0 | PASS | 0.008 s |
| `F25_auth_ga_cross_page_pdf` | 阴性对照（**v1.3**）：双页 PDF，首页 Abstract 旁 GA 与次页 `Figure 1 Schematic` 隔页重放 | `NORMAL` | `NORMAL` | 0 | PASS | 0.010 s |
| `F26_auth_sem_eds_and_framed_wb` | 阴性对照（**v1.3**）：同视野 SEM + EDS（Merge/C/O）元素面扫 + 粗黑框 WB 堆叠条带 | `NORMAL` | `NORMAL` | 0 | PASS | 0.068 s |
| `F07_exact_duplicate` | 造假：跨子图原样复制复用 | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.068 s |
| `F08_rotated_37deg` | 造假：任意角（`37°`）旋转复用 | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.057 s |
| `F09_mirror_horizontal` | 造假：水平镜像翻转（`Mirror-H`） | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.064 s |
| `F10_mirror_vertical` | 造假：垂直镜像翻转（`Mirror-V`） | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.063 s |
| `F11_crop_rescale_shift` | 造假：局部 65% 裁剪 + `1.3×` 缩放平移复用 | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.062 s |
| `F12_fluoro_color_swap` | 造假：荧光绿↔红通道互换 + 亮度偏移 | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.075 s |
| `F13_intra_copymove_shift` | 造假：单图内部平移 Copy-Move 克隆 | `ANOMALY` | `HIGH_CLONE` | 图内 Copy-Move (1) | PASS | 0.040 s |
| `F14_intra_copymove_rot` | 造假：单图内部旋转（`28°`）Copy-Move 克隆 | `ANOMALY` | `HIGH_CLONE` | 图内 Copy-Move (1) | PASS | 0.042 s |
| `F15_wb_splice_retouch` | 造假：WB 贯穿竖直拼接缝 + 零噪点抹平补丁 | `ANOMALY` | `HIGH_CLONE` | WB 拼接/擦除 (1) | PASS | 0.022 s |
| `F16_xrd_shifted_clone` | 造假：PDF 矢量 XRD 改色纵向平移克隆 | `ANOMALY` | `HIGH_CLONE` | 矢量谱图 (1) | PASS | 0.001 s |
| `F17_ftir_scaled_clone` | 造假：PDF 矢量 FTIR `1.3×` 线性缩放平移克隆 | `ANOMALY` | `HIGH_CLONE` | 矢量谱图 (1) | PASS | 0.000 s |
| `F18_e2e_2page_pdf` | 端到端双页 PDF：跨页图像复用 + 矢量 XRD 平移克隆 | `ANOMALY` | `HIGH_CLONE` | 跨子图 (1) + 谱图 (1) | PASS | 0.115 s |
| `F20_p0_narrow_wb_clone` | 造假（**P0**）：窄 WB 条带水平镜像克隆 | `ANOMALY` | `HIGH_CLONE` | WB 窄条带 NCC (1) | PASS | 0.013 s |
| `F21_p0_rtpcr_gel_rot180` | 造假（**P0**）：黑底 RT-PCR 琼脂糖凝胶 `180°` 旋转克隆 | `ANOMALY` | `HIGH_CLONE` | WB 窄条带 NCC (1) | PASS | 0.011 s |
| `F22_p1_small_fluoro_1px` | 造假（**P1**）：`<220 px` 弱荧光小图 + `1 px` 极细缝复用 | `ANOMALY` | `HIGH_CLONE` | 跨子图复用 (1) | PASS | 0.045 s |

## 本地一键复现

```bash
pip install -r requirements.txt
python tests/test_core.py
python benchmarks/run_benchmark.py
```

原始结构化评测数据位于 [`benchmarks/benchmark_results.json`](../benchmarks/benchmark_results.json)。
