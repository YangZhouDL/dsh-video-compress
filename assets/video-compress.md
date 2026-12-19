# 视频原地压缩

把某个目录下的视频就地压小：先出多档方案让用户选，再并行编码替换，最后校验并给出前后对比图。插件自带 Windows x64 版 ffmpeg（静态单文件，约 79 MB），换电脑安装无需另外装 ffmpeg。

## 何时使用

- 用户给出一个视频目录，说"压缩/占空间太大/原地压缩"
- 用户要求"压缩方案 + 压缩前后对比"
- 需要批量重压视频并保留原目录结构、文件名、修改时间

## 运行环境

- Windows x64，Python 3 + Pillow（生成对比图用；可用 DSH 自带运行时里的 python），PowerShell
- HEVC 编码器：脚本按 `hevc_nvenc → hevc_qsv → hevc_amf → hevc_mf → libx265` 自动探测（NVIDIA / Intel / AMD 硬件编码，都没有时退回 libx265 软件编码，速度慢但可用）
- ffmpeg 不需要另外安装：`assets\bin\ffmpeg.exe`（FFmpeg 6.1.1 gyan.dev essentials 静态构建，GPLv3，许可说明见 `THIRD_PARTY_NOTICES.md`）随插件分发；脚本首次运行会自动复制到 `%TEMP%\video-compress\bin`，从那里执行（避免某些环境下 ffmpeg 在工作区内启动后写其他盘被拒）

## 四步流程（必须按顺序）

以下 `<技能目录>` 指本技能的资源目录（`assets\`）。`$py` 用能跑 Python 的解释器路径（DSH 会话里可用 `load_workspace_dependencies` 取得自带 Python）。

### 第 1 步：出方案（不动任何原文件）

扫描目录 → 对最大文件抽样编码（每个档位 45 秒）→ 给出档位预估 + 抽样 SSIM + 预计耗时，并抓 3 个代表性画面作为"压缩前"基准帧。

```powershell
& $py '<技能目录>\scripts\plan_scan.py' --path '<待压目录>' --tag '<任务名>' --tiers '30,34,38'
```

产物默认写到当前工作目录下的 `reports\<任务名>\`：`plan.md`、`meta.json`、`before_*.png`（可用 `--outroot` 指定别的目录；`--ff` 可指定外部 ffmpeg，`--encoder` 可强制编码器）。

把档位表（预计体积、节省比例、SSIM、耗时）作为回复正文给用户，**等用户选档再继续**。

### 第 2 步：原地压缩

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '<技能目录>\scripts\run_replace.ps1' -Source '<待压目录>' -Workers 4 -Cq <用户选的档位> -MinMbps 4.0
```

单个文件流程：编码到 `<原名>.tmp.mp4` → 校验（可解码 / HEVC / 时长差 ≤3 秒 / 体积 >0）→ 体积必须 < 原文件 95%，否则丢弃临时文件保留原文件（KEEP）→ 原文件改名 `.orig.mp4` → 临时文件改名正式名 → 删除 `.orig.mp4`。任何一步中断原文件都以 `.orig.mp4` 可恢复。目录结构、文件名、修改时间保持不变。

注意：原地压缩目前只处理 `.mp4`；方案阶段会统计其他视频格式，但不会自动替换它们。

### 第 3 步：校验与对比

```powershell
& $py '<技能目录>\scripts\finalize.py' --path '<待压目录>' --tag '<任务名>'
```

逐文件读文件头核对时长（不解码整片，0.2–0.3 秒/文件，容差 3 秒），并用第 1 步的基准帧从压缩后文件抽同一时间点、同一区域画面，拼成 **BEFORE ｜ AFTER ｜ DIFF×6** 三联图。

### 第 4 步：清理

`finalize.py` 自动完成：删除 `.tmp.mp4`、`.orig.mp4`、`meta.json`、基准帧原图、`%TEMP%\video-compress` 下的抽样/日志文件，只保留 `report.md`、`plan.md`、`compare_*.png`。`%TEMP%\video-compress\bin` 下的 ffmpeg 暂存副本保留以便复用（不属于任务产物）。

## 档位经验（1080p/4K 实测）

| 素材类型 | 推荐 CQ | 预期体积比 |
| --- | --- | --- |
| 4K 100 Mbps（Insta360 / 手机 4K） | 30 | 25–30% |
| 1080p 50–70 Mbps | 30 | 约 26% |
| 1080p 6–7 Mbps 普通片源 | 38 | 约 58% |
| ≤4 Mbps 或 720p 低码率 | 不压，保留原文件 | — |

## 关键经验（踩过的坑）

1. **ffmpeg 从 TEMP 副本运行**：脚本已自动把插件自带 ffmpeg 复制到 `%TEMP%\video-compress\bin` 再执行，绕开"工作区内的 ffmpeg 写其他盘被拒"的环境问题。
2. **NVENC 预设**：`-preset p7` 加 lookahead/multipass 会让编码器 100% 满载而吞吐只有 4.6 倍实时；改用 `p5` 并去掉 `-rc-lookahead`、`-multipass` 后同一素材 16.5 倍实时，**码率和体积几乎不变**。
3. **4K 必须显式 `-level 6.1`**：否则驱动按 level 上限把码率卡在 20 Mbps 左右，画质被无意压低（1080p 用 5.1）。替换脚本会按源高度自动选 level。
4. **并行数**：1080p 4 路；GPU encoder 到 100% 就是瓶颈，再加 worker 没有收益。
5. **低码率文件会越压越大**：用 `-MinMbps 4.0` 预跳过，并在替换前用 95% 阈值兜底。
6. **音轨用 `-c:a copy`**；替换前先探测是否有字幕流/多音轨/章节，有则单独处理。
7. **其它编码器**：`hevc_qsv`（Intel）、`hevc_amf`（AMD）、`hevc_mf`（Windows Media Foundation）、`libx265`（CPU 软件编码）分支已写好并参与自动探测；其中 NVENC 与 libx265 已实测，其它硬件分支未在对应显卡上实测，首次在非 NVIDIA 电脑上建议先拿一个文件试压确认。

## 产物位置

当前工作目录下 `reports\<任务名>\`：`plan.md`（方案）、`report.md`（最终报告）、`compare_*.png`（前后对比图）。
