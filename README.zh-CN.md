<p align="center">
  <img src="assets/app-icon.png" width="96" height="96" alt="FigCloneChecker App Icon" />
</p>

<h1 align="center">FigCloneChecker</h1>

<p align="center">
  <strong>纯 CPU 科研论文图像复用、WB 窄条带与 PDF 矢量谱图克隆本地取证工具</strong><br/>
  <sub>100% 本地离线 · 零显卡免装 Python · RootSIFT + MAGSAC++ · WB 窄条带 NCC · Copy-Move · Sherloq 照妖镜 · XRD/FTIR 矢量谱图查重</sub>
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;|&nbsp; <strong>简体中文</strong>
</p>

<p align="center">
  <a href="https://github.com/JOA0O/fig-clone-checker/releases"><img src="https://img.shields.io/badge/release-v1.3.0-0F2942?style=flat-square" alt="Release v1.3.0" /></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square" alt="Python 3.10+" />
  <a href="docs/BENCHMARK.md"><img src="https://img.shields.io/badge/Bench--26_准确率-100%25_(26%2F26)-2E7D32?style=flat-square" alt="Benchmark 100%" /></a>
  <a href="docs/BENCHMARK.md"><img src="https://img.shields.io/badge/正常图误报率-0.0%25-059669?style=flat-square" alt="FPR 0%" /></a>
  <img src="https://img.shields.io/badge/运行环境-纯_CPU_离线-475569?style=flat-square" alt="Pure CPU Offline" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MITNC--1.1-475569?style=flat-square" alt="License: MITNC-1.1" /></a>
</p>

---

**FigCloneChecker** 是一款 100% 本地纯 CPU 运行的科研图像、Western Blot 窄条带与矢量谱图查重取证软件（与 **[RefIntegrityChecker](https://github.com/JOA0O/ref-integrity-checker)**、**[NumIntegrityChecker](https://github.com/JOA0O/num-integrity-checker)** 构成完整科研诚信本地三件套），专为科研作者投稿前自测与生物医学/材料期刊编辑部初筛打造。

---

## 系统架构图

![FigCloneChecker 中文架构图](docs/architecture.zh.svg)

---

## `v1.3.0` 核心升级亮点（真实期刊防误报深度加固）

- **高低倍局部放大选框智能豁免（Zoom-In Inset Guard）**：自动检测低倍全景图投影区域周边是否绘有**实线/虚线 ROI 放大选框**（黑/白/彩色框线），并结合同父图同列上下倍率堆叠与双比例尺图注语义，精准豁免合法的组织学/电镜局部放大子图（如 `1 mm → 500 μm`），同时对无选框的裁剪缩放造假（`F11`）保持 100% 检出。
- **首页图文摘要（GA）与柔和渐变底色机理示意图双重屏蔽**：结合 PDF 首页 `Abstract` 旁版面/图注语义分析与纯像素零噪点（`3×3` 中值残差 + 二阶拉普拉斯光滑度）分类器，精准识别 BioRender/Illustrator/PPT 绘制的柔和彩色渐变机理图与白底矢量剪贴画图标，彻底消除示意图元素图内 Copy-Move 与首页 GA 隔页重放误报（并内置实拍组织纹理兜底，绝不跳过标有 `"Schematic representation"` 的真实切片照片）。
- **SEM + EDS 元素面扫与荧光多通道同视野网格豁免**：自动识别同父图正向 `1.0×` 的 `SEM/明场 ↔ 伪彩叠加`、伴随 SEM 底图的 `EDS/EDX` 元素面扫子图组（`Merge / C / N / O / ...`），并升级荧光单通道 vs Merge 豁免（放行共处黑底的 `Phalloidin + DAPI`、稀疏阳性点及零表达阴性对照列 `Live / Dead=0 / Merge`），同时对 `Green ↔ Red` 荧光换通道造假（`F12`）保持 100% 检出。
- **300 DPI 粗黑框 WB 窄条带跳跃剥离**：升级浅底 WB 外框剥离逻辑，跳过抗锯齿灰边直接剥离粗黑矩形框线，避免边框主导窄条带 NCC。

### 核心底层引擎（`v1.2.0` 及此前特性）

- **P0 WB / RT-PCR 窄条带双通道密集 NCC 引擎（`figcheck/wb_strip.py`）**：直击传统 SIFT 关键点在 25–120 px 矮条带上普遍漏检的行业痛点。自动从复合大图中形态学抠取**白底黑带 WB** 与 **黑底亮带 RT-PCR 琼脂糖凝胶**条带，执行「整条像素 2D + 高频轮廓/胶粒细节」双通道 `TM_CCOEFF_NORMED` 匹配，稳定抓出**整条平移、水平/垂直镜像、180° 旋转、黑白反相与 ≥3 泳道局部拼接复用**，并自动生成三行铁证对照图与叠合滑块素材。
- **P1 小图/暗荧光 2× 增强与 1 px 细缝/明暗模态切分**：新增 1 px 极细缝分隔兜底与 0 px 暗荧光/明场交界切分；对 `<220 px` 小子图及暗场荧光自动 2× 三次插值上采样与低对比度 SIFT 提取，显著提升多拼图与弱荧光的召回率。
- **抗过拟合防误报体系（`v1.1.0+`）**：自动裁掉白底文字眉脚，跳过柱状图、图例、斜线填充条、HPLC 网格、热图色块表与 `RETRACTED` 水印；屏蔽四角字母标签与白/黑/黄比例尺；对匹配框强制摄影纹理与各向异性门控（$\le 1.45$），并自动豁免合法的**荧光单通道 vs Merge 叠合图**。
- **多论文逐篇隔离核查视图**：批量拖入多篇 PDF 时默认逐篇独立查重（不跨篇混成一团，需要跨论文抄图查重时可手动勾选「跨文章查重」），桌面端支持 `◀ 上一篇 / 下一篇 ▶` 顶部论文卡片切换，Excel/Word 同步输出逐篇汇总与分篇章节。

---

## 六大本地纯 CPU 取证引擎

| 引擎 | 核心检出场景 | 参考开源/算法底座 | 内置抗误报护栏 |
|---|---|---|---|
| **1. 无损抽图与细缝切分** | 复合多子图（`Fig. 2a–f`）、Word 内嵌图与多论文目录 | PyMuPDF 原图提取 + GA/图注语义 + 零噪点渐变示意图分类器 | 自动剔除柱状图、图例、柔和渐变机理示意图、首页 GA 与水印；屏蔽四角标号与 `100 μm` 比例尺 |
| **2. 跨子图复用（完备 $O(2)$ + P1 2×）** | 原样复用、任意角旋转、水平/垂直镜像、无框裁剪缩放、亮度调整与荧光绿↔红换伪彩（含 `<220 px` 小图） | `researchintegrity/copy-move-detection-keypoint`（**RootSIFT + `USAC_MAGSAC`**） | ROI 放大选框豁免 + SEM/EDS 与荧光多通道网格豁免 + 摄影框纹理门控 + **校正后像素 NCC** |
| **3. P0 WB / RT-PCR 窄条带 NCC** | 高 `22–135 px` 的 WB/凝胶条带平移、镜像、180° 旋转、反相及 ≥3 泳道局部拼接 | 形态学矩形分离 + 像素与高频轮廓双通道 `TM_CCOEFF_NORMED` | 排除空白框与彩色图表；同时要求整条相关与高频胶粒/条带轮廓相关达标 |
| **4. 单图内部 Copy-Move** | 同一显微视野或凝胶内的局部平移粘贴或旋转克隆 | 远距 RootSIFT 自匹配 + `estimateAffinePartial2D` RANSAC | 源/靶区空间分离（$\text{IoU} \le 0.16$）+ 校正后区块 NCC $\ge 0.52$ |
| **5. WB 拼接缝 & Sherloq 照妖镜** | 贯穿性竖直拼接断层、含噪凝胶中的零噪点抹平补丁 + 6 路实时滤镜（CLAHE / Inferno / ELA / 噪声图 / 梯度） | `GuidoBartoli/sherloq` | 双侧纹理校验彻底屏蔽白底图表与边框；要求贯穿高度 $\ge 65\%$ 且 $Z \ge 7.0$ |
| **6. PDF 矢量谱图克隆（材料学特色）** | PDF 内改色、纵向平移或线性缩放的 XRD / FTIR / Raman / 释药曲线 | PyMuPDF `page.get_drawings()` + 去基线高频噪声 NCC | 自动过滤坐标轴、边框与平直线段；精准比对微观噪声尖峰（$r > 0.985$ 或去基线 NCC $> 0.85$） |

---

## 基准实测（`FigClone-Bench-26`）

运行 `python benchmarks/run_benchmark.py`（100% 离线，纯 CPU 约 `1.91 秒` 跑完 26 组场景，详见 **[基准测试报告 (docs/BENCHMARK.md)](docs/BENCHMARK.md)**）：

- **离线单元测试 (`tests/test_core.py`)**：**8 / 8 全部通过**（约 `1.2 s`）
- **Bench-26 精准准确率**：**26 / 26 (100.0%)**（`1.91 s`）
- **造假查全率 / 精确率**：**100.0% / 100.0%**（15 / 15 全部检出）
- **真实阴性对照误报率 (FPR)**：**0.0% (0 / 11)**（含带相同 `100 μm` 比例尺的 4 图对照、荧光图、干净 WB、复合 PDF、4 条独立 XRD 矢量谱图、相似细胞纹理、3 条独立窄 WB、带黑框高低倍放大子图、柔和渐变机理示意图、首页 GA 隔页重放及 SEM+EDS/粗框 WB 组合）

---

## 快速上手

### 方式一：双击免安装 Windows EXE（零显卡 / 零 Python 环境）
1. 从 **[GitHub Releases](https://github.com/JOA0O/fig-clone-checker/releases)** 下载 `FigCloneChecker-v1.3.0-win64.exe`（约 98 MB，100% 离线，冷启动约 2 秒）。
2. 双击启动 Win11 Fluent 桌面软件：拖入 PDF / Word / 图片夹或多篇论文目录，点击开始核查（内置 4 类取证演示沙箱，一键体验红框连线图、三行 WB 铁证图、**几何校正透明度叠合滑块 / 卷帘对比**与 **6 路 WB 实时照妖镜**），并同步导出 Excel + Word 报告。

### 方式二：Python 源码 / 命令行批量扫描
```bash
git clone https://github.com/JOA0O/fig-clone-checker.git
cd fig-clone-checker
pip install -r requirements.txt

# 构建 React 前端（首次）并启动现代 Win11 Fluent 桌面端
cd frontend && npm install && npm run build && cd ..
python desktop_app.py

# 命令行批量扫描（支持单篇、目录逐篇隔离或开启跨文章查重）
python check_figures.py "paper.pdf"
python check_figures.py "./author_papers" -o "./fig_audit_out" --recursive
python check_figures.py "./author_papers" --cross-doc

# 复现离线单元测试与 26 组基准评测
python tests/test_core.py
python benchmarks/run_benchmark.py
```

---

## 学术合规声明

> 本工具输出的所有图像相似度、窄条带 NCC、拼接缝提示与矢量曲线相关系数均属于**辅助初筛与投稿前自检风险信号**，绝不等同于学术不端认定。任何预警均须对照原始未裁剪显微底图、原始 WB 全膜曝光文件及仪器原始谱图由人工复核确认。

## 许可协议

采用 **[MIT + No Capture License (MITNC-1.1)](LICENSE)** 协议发布 — Copyright © 2026 JOA0O.
