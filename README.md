# dsh-video-compress

DeepSeek Harness (DSH) 插件：批量**原地压缩**视频目录。先出多档方案让用户选择，再并行编码替换，最后逐文件校验并生成前后对比图。

## 功能

- **出方案**：扫描目录，对最大文件抽样编码（每个档位 45 秒），给出预计体积、节省比例、抽样 SSIM 和预计耗时，并抓取 3 个代表性画面作为基准帧。
- **原地压缩**：多 worker 并行，按字节均衡分片；编码到同目录 `.tmp.mp4`，校验通过后才替换原文件；体积没有变小（≥95%）则保留原文件。
- **校验与对比**：逐文件读文件头核对时长（容差 3 秒，不解码整片），用基准帧生成 **BEFORE ｜ AFTER ｜ DIFF×6** 三联图。
- **自动清理**：任务结束后保留 `report.md`、`plan.md`、`compare_*.png`，删除临时文件、日志和中间帧。

## 安装

通过 dsh-market 安装，或在 DSH 中执行：

```bash
dsh plugin add dsh-video-compress
```

也可以从 GitHub Release 的 `.tgz` 或本仓库源码安装。插件自带 Windows x64 版 FFmpeg，无需另外安装。

## 使用

在新会话里直接说：

> 压缩 `D:\某目录` 的视频

模型会先给出档位方案（如 CQ 30 / 34 / 38），你选一档后开始压缩，完成后给出 `reports/<任务名>/report.md` 和对比图。

## 目录结构

```
assets/
  video-compress.md     技能说明
  bin/ffmpeg.exe        自带 FFmpeg（Windows x64，静态构建）
  scripts/
    plan_scan.py        方案扫描与基准帧
    run_replace.ps1     并行调度
    replace_worker.ps1  单文件编码 + 校验 + 替换
    finalize.py         校验、对比图、报告、清理
lib/index.js            技能提供者
cordis.patch.yml        插件声明
locale/                 中英文插件信息
docs/DETAIL.md          详细说明
```

## 运行要求

- Windows x64
- PowerShell
- Python 3 + Pillow（生成对比图；DSH 自带运行时已包含）
- HEVC 编码器：自动探测 `hevc_nvenc → hevc_qsv → hevc_amf → hevc_mf → libx265`（NVIDIA / Intel / AMD 硬件编码优先，都没有时退回 CPU 软件编码）

## 说明与限制

- 压缩参数针对 SDR 8-bit 视频；HDR / 10-bit 素材需要另行调整。
- 原地压缩目前只处理 `.mp4` 文件。
- 校验只读文件头核对时长，不做整片解码。
- 替换采用「原文件改名为 `.orig.mp4` → 临时文件改名 → 删除 `.orig.mp4`」，中断时原文件一般以 `.orig.mp4` 留在原目录，可在下一次运行 `finalize` 或手动恢复。
- 硬件编码器 `hevc_qsv` / `hevc_amf` / `hevc_mf` 为兼容分支，未在对应显卡上逐项实测；首次使用建议先拿一个文件试压确认。

## 许可证

插件代码采用 MIT 许可证（见 `LICENSE`）。自带的 FFmpeg 二进制为 FFmpeg 6.1.1 gyan.dev essentials 构建（GPLv3），许可与源码获取方式见 `THIRD_PARTY_NOTICES.md` 和 `LICENSE-GPL-3.0.txt`。
