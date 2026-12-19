# 视频原地压缩插件

把「视频原地压缩」的完整流程打包成一个技能：出方案 → 并行原地重压 → 逐文件校验与前后对比 → 清理中间文件。插件自带 ffmpeg，整体拷贝到另一台 Windows 电脑安装即可使用。

## 提供什么

一个名为 `video-compress` 的技能，进入会话的技能目录，模型在检测到"压缩视频目录"类请求时会加载它。技能里包含：

- 四步流程与每一步可直接执行的命令
- 档位经验表（4K 100 Mbps → CQ 30；1080p 6–7 Mbps → CQ 38；≤4 Mbps 不压）
- 实战经验：NVENC 预设、4K 的 level 上限、并行数、低码率文件、音轨/字幕探测、ffmpeg 暂存到 TEMP 运行
- 自带的四个脚本：`plan_scan.py`、`run_replace.ps1`、`replace_worker.ps1`、`finalize.py`
- 自带的 ffmpeg：`assets/bin/ffmpeg.exe`（Windows x64，FFmpeg 6.1.1 gyan.dev essentials 静态构建，约 79 MB，GPLv3）

## 使用

1. 在 Plugins 里确认 `视频原地压缩` 已启用（本地安装：Plugins > Add plugin，选择插件目录）。
2. 新会话里直接说：`压缩 D:\某目录 的视频`。
3. 模型先给出 2–3 档方案（预计体积、节省比例、SSIM、耗时），你选一档后开始压缩。
4. 完成后输出 `reports/<任务名>/report.md` 与 `compare_*.png`（BEFORE ｜ AFTER ｜ DIFF×6 三联图）。

## 前置条件

- Windows x64
- 至少一种可用的 HEVC 编码器：NVIDIA NVENC、Intel QSV、AMD AMF、Windows Media Foundation，或 CPU 的 libx265 软件编码（脚本自动探测，硬件优先、软件兜底）
- Python 3（建议带 Pillow，用于生成对比图；DSH 自带运行时已含 Pillow）
- PowerShell（Windows 自带）
- 不需要单独安装 ffmpeg：插件自带 `assets/bin/ffmpeg.exe`，首次运行自动复制到 `%TEMP%\video-compress\bin` 再执行

## 限制

- 只做原地替换，不保底备份：替换是「临时文件校验通过 → 改名为正式名」，中断时原文件以 `.orig.mp4` 保留，但**磁盘上没有长期副本**。
- 校验只读文件头核对时长，不做整片解码（有意为之：0.2–0.3 秒/文件）。
- 编码参数针对 SDR 8-bit 素材；HDR / 10-bit 素材需另行调整。
- 原地压缩目前只处理 `.mp4` 文件。
- 编码器优先级：NVENC → QSV → AMF → MF → libx265。NVENC 与 libx265 路径经过实测；其他三种为兼容分支，未在对应显卡上实测，首次在非 NVIDIA 电脑上使用建议先试压一个文件。
