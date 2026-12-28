import React from 'react';
import { BookOpen, ShieldCheck } from 'lucide-react';
import type { Lang } from '../types/audit';

export const MethodsPage: React.FC<{ lang: Lang }> = ({ lang }) => {
  const cards = [
    {
      tZh: '1. 无损抽图 + 细缝/明暗切分 + 图表/角标抗误报屏蔽',
      tEn: '1. Lossless Extraction, Fine-Seam Splitting & Chart/Label Anti-FP Guard',
      ref: 'PyMuPDF · 1px Gutter & Dark/Bright Modality Splitter · Scale-Bar Mask',
      dZh: '直接提取 PDF 底层高清原图，支持白/黑缝、1px 细缝及 0px 暗荧光/明场模态交界切分；自动剔除柱状图、图例、斜线填充条、热图表格与 RETRACTED 水印，匹配前屏蔽四角字母标号与 100 μm 比例尺。',
      dEn: 'Extracts lossless embedded PDF figures, splits panels across wide gutters, 1px seams, and 0px dark-fluorescence/brightfield boundaries, rejects charts/legends/heatmaps/watermarks, and masks corner tags & scale bars.',
    },
    {
      tZh: '2. 跨子图复用（RootSIFT + MAGSAC++ + P1 小图/弱荧光 2x 增强）',
      tEn: '2. Cross-Panel Reuse (RootSIFT + MAGSAC++ + P1 Small-Panel 2x Boost)',
      ref: 'researchintegrity/copy-move-detection-keypoint · OpenCV USAC_MAGSAC',
      dZh: 'Hellinger 核 RootSIFT + 最大通道荧光投影覆盖 0–360° 任意旋转、水平/垂直镜像、裁剪缩放与绿↔红换伪彩；对 <220 px 小图与暗荧光自动 2× 上采样与低对比度敏感提取，同时自动排除合法的单通道 vs Merge 荧光叠合。',
      dEn: 'O(2)-complete RootSIFT + max-channel fluorescence projection catches rotation, flips, crops, and color swaps; auto-2x cubic upsampling recovers <220 px & dim fluorescence panels while filtering legitimate Single-Channel vs. Merge overlaps.',
    },
    {
      tZh: '3. P0 WB / RT-PCR 窄条带密集 2D + 高频轮廓 NCC 引擎',
      tEn: '3. P0 Western Blot & RT-PCR Narrow-Strip Dense + Detail NCC Engine',
      ref: 'Morphological Strip Isolation · TM_CCOEFF_NORMED · High-Pass Band Grain',
      dZh: '专为常规 SIFT 漏检的 22–135 px 窄条带打造：通过形态学矩形分离与堆叠切分自动提取白底黑带 WB 与黑底亮带 RT-PCR 凝胶，双通道（像素 + 高频轮廓/胶粒细节）密集匹配精确平移、水平/垂直镜像、180° 旋转、反相及 ≥3 泳道局部拼接。',
      dEn: 'Dedicated engine for narrow 22–135 px Western Blot & RT-PCR strips where keypoints starve: isolates both light-film and dark-gel polarities and matches full/partial (>=3-lane) clones across flips, 180° rotations, and inversions via dense + high-pass NCC.',
    },
    {
      tZh: '4. 单图内部 Copy-Move 克隆检测（平移 + 旋转）',
      tEn: '4. Intra-Panel Translated & Rotated Copy-Move Detection',
      ref: 'RootSIFT Self-KNN · estimateAffinePartial2D RANSAC · Disjoint IoU Guard',
      dZh: '在单张显微图或条带内部执行远距特征自匹配，经相似变换 RANSAC、非重叠区域（IoU ≤ 0.16）与校正后区块 NCC 双重校验，精准抓出同一视野内的局部平移或旋转粘贴复制。',
      dEn: 'Self-matches spatially distant RootSIFT keypoints verified via similarity RANSAC, disjoint bounding-box IoU (<=0.16), and warped patch NCC to catch translated and rotated intra-panel cloning.',
    },
    {
      tZh: '5. Sherloq 风格 WB 拼接缝、抹平补丁与 6 路照妖镜滤镜',
      tEn: '5. Sherloq-Style WB Splice, Flat-Patch & 6 Live Forensic Filters',
      ref: 'GuidoBartoli/sherloq · Flank-Verified Splice Gate',
      dZh: '双侧纹理门控识别贯穿性竖直拼接断层与含噪凝胶中的零噪点擦除补丁（免疫白底柱状图与边框误报），桌面端一键切换 原图 / CLAHE 高反差 / Inferno 伪彩 / ELA / 噪声方差 / 拼接梯度。',
      dEn: 'Flank-verified vertical splice seam & zero-noise erased patch detectors (zero chart-frame FPs), paired with instant CLAHE, Inferno false-color, ELA, noise-variance, and gradient views.',
    },
    {
      tZh: '6. 生物材料特色：PDF 矢量谱图（XRD/FTIR）平移克隆查重',
      tEn: '6. PDF Vector Spectra Clone Detector (XRD / FTIR / Raman)',
      ref: 'PyMuPDF Vector Drawings · High-Pass Detrended Noise NCC',
      dZh: '直接读取 PDF 底层矢量折线顶点，自动剔除坐标轴与平直边框，通过形态相关 r 与去基线高频噪声 NCC，精准捕获改色、纵向平移或线性拉伸的谱图造假。',
      dEn: 'Parses PDF vector polylines, skips axes/frames, and computes shape Pearson r + high-pass detrended noise NCC to catch shifted, re-colored, or scaled spectra clones.',
    },
  ];

  return (
    <div className="flex-1 overflow-y-auto p-5">
      <div className="max-w-5xl mx-auto space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-base font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-[#0F2942] dark:text-sky-400" />
              {lang === 'zh' ? '六大纯 CPU 取证引擎与抗误报机制（v1.2.0）' : 'Six Pure-CPU Forensic Engines & Anti-FP Guards (v1.2.0)'}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {lang === 'zh'
                ? '参照 rsiil 合成基准方法构建 FigClone-Bench-22（7 组阴性对照 + 15 组典型造假，含 P0 WB/RT-PCR 窄条带与 P1 小图细缝），100% 离线实测 22/22（正常图误报率 0.0%）。'
                : 'Validated on FigClone-Bench-22 (7 authentic controls + 15 forgery modes including P0 narrow WB/RT-PCR strips & P1 small-panel 1px seams): 22/22 (100.0% accuracy, 0.0% authentic FPR).'}
            </p>
          </div>
          <span className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 text-xs font-semibold">
            <ShieldCheck className="w-3.5 h-3.5" />
            Bench-22: 100% (0% FPR)
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {cards.map((c) => (
            <div key={c.tEn} className="rounded-lg border border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm space-y-1.5">
              <div className="text-[13px] font-bold text-[#0F2942] dark:text-sky-300">{lang === 'zh' ? c.tZh : c.tEn}</div>
              <div className="text-[10px] font-mono-code text-slate-400">{c.ref}</div>
              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{lang === 'zh' ? c.dZh : c.dEn}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
