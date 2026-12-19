#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Phase 1: scan a folder, propose compression tiers, capture before frames.

Self-contained: uses the ffmpeg bundled under ../bin (staged to %TEMP% before
use) or an explicit --ff. Hardware HEVC encoder is auto-detected
(hevc_nvenc -> hevc_qsv -> hevc_amf -> hevc_mf).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.avi', '.wmv', '.m4v', '.ts', '.mts', '.flv', '.webm', '.m2ts'}
ENCODERS = ('hevc_nvenc', 'hevc_qsv', 'hevc_amf', 'hevc_mf', 'libx265')


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode('utf-8', 'replace')


def ffmpeg_name():
    return 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'


def resolve_ffmpeg(explicit):
    """Explicit path > bundled ../bin staged to temp > PATH."""
    if explicit:
        return explicit
    bdir = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bin'))
    bexe = os.path.join(bdir, ffmpeg_name())
    if os.path.exists(bexe):
        stage = os.path.join(tempfile.gettempdir(), 'video-compress', 'bin')
        sexe = os.path.join(stage, ffmpeg_name())
        need = True
        if os.path.exists(sexe) and os.path.getsize(sexe) == os.path.getsize(bexe):
            need = False
        if need:
            os.makedirs(stage, exist_ok=True)
            for name in os.listdir(bdir):
                sp = os.path.join(bdir, name)
                if os.path.isfile(sp):
                    shutil.copy2(sp, os.path.join(stage, name))
        return sexe
    return shutil.which('ffmpeg') or 'ffmpeg'


def encoder_extra(name):
    return {'hevc_nvenc': ['-preset', 'p5'],
            'hevc_qsv': ['-preset', 'medium'],
            'hevc_amf': ['-quality', '5'],
            'libx265': ['-preset', 'medium', '-x265-params', 'log-level=error']}.get(name, [])


def test_encoder(ff, name):
    cmd = [ff, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i',
           'color=c=black:s=256x256:d=0.2', '-frames:v', '3', '-c:v', name] \
        + encoder_extra(name) + ['-pix_fmt', 'yuv420p', '-f', 'null', '-']
    rc, _ = run(cmd)
    return rc == 0


def select_encoder(ff, prefer=None):
    for name in ([prefer] if prefer else ENCODERS):
        if test_encoder(ff, name):
            return name
    return ''


def probe(ff, path):
    rc, out = run([ff, '-hide_banner', '-i', path])
    info = {'dur': 0.0, 'w': 0, 'h': 0, 'vcodec': '', 'acodec': '', 'kbps': 0}
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+\.?\d*)', out)
    if m:
        info['dur'] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r'Video:\s*([a-zA-Z0-9_]+)[^\n]*?(\d{2,5})x(\d{2,5})', out)
    if m:
        info['vcodec'] = m.group(1)
        info['w'] = int(m.group(2))
        info['h'] = int(m.group(3))
    m = re.search(r'Audio:\s*([a-zA-Z0-9_]+)', out)
    if m:
        info['acodec'] = m.group(1)
    m = re.search(r'bitrate:\s*(\d+)\s*kb/s', out)
    if m:
        info['kbps'] = int(m.group(1))
    return info


def encode_args(ff, src, out, cq, start, secs, height, encoder):
    level = '6.1' if height >= 2160 else '5.1'
    args = [ff, '-hide_banner', '-nostdin', '-v', 'error', '-y',
            '-ss', ('%.3f' % start), '-t', ('%.3f' % secs), '-i', src,
            '-map', '0:v:0', '-map', '0:a?']
    if encoder == 'hevc_nvenc':
        args += ['-c:v', 'hevc_nvenc', '-preset', 'p5', '-tune', 'hq',
                 '-rc', 'vbr', '-cq', str(cq), '-b:v', '0', '-level', level,
                 '-bf', '3', '-spatial-aq', '1', '-temporal-aq', '1']
    elif encoder == 'hevc_qsv':
        args += ['-c:v', 'hevc_qsv', '-preset', 'medium', '-global_quality', str(cq)]
    elif encoder == 'hevc_amf':
        args += ['-c:v', 'hevc_amf', '-quality', '5', '-rc', 'cqp',
                 '-qp_i', str(cq), '-qp_p', str(cq)]
    elif encoder == 'hevc_mf':
        q = max(1, min(100, 100 - 2 * cq))
        args += ['-c:v', 'hevc_mf', '-quality', str(q)]
    elif encoder == 'libx265':
        args += ['-c:v', 'libx265', '-preset', 'medium', '-crf', str(cq),
                 '-x265-params', 'log-level=error']
    else:
        raise ValueError('unsupported encoder: %s' % encoder)
    args += ['-pix_fmt', 'yuv420p', '-profile:v', 'main', '-tag:v', 'hvc1',
             '-c:a', 'copy', '-map_metadata', '0', out]
    return args


def ssim(ff, src, enc, start, secs):
    rc, out = run([ff, '-hide_banner', '-v', 'info', '-ss', ('%.3f' % start), '-t', ('%.3f' % secs),
                   '-i', src, '-i', enc, '-lavfi', '[0:v][1:v]ssim', '-f', 'null', '-'])
    m = re.search(r'SSIM.*?All:([0-9.]+)', out)
    return float(m.group(1)) if m else 0.0


def crop_of(w, h):
    cw = (max(w // 2, 2) // 2) * 2
    ch = (max(h // 2, 2) // 2) * 2
    if cw < 64 or ch < 64:
        cw, ch = (max(w, 2) // 2) * 2, (max(h, 2) // 2) * 2
    return cw, ch, (w - cw) // 2, (h - ch) // 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--ff', default=None)
    ap.add_argument('--encoder', default=None)
    ap.add_argument('--tiers', default='30,34,38')
    ap.add_argument('--sample', type=float, default=45.0)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--outroot', default=None)
    args = ap.parse_args()

    ff = resolve_ffmpeg(args.ff)
    encoder = select_encoder(ff, args.encoder)
    if not encoder:
        print('NO_ENCODER: no usable hardware HEVC encoder (tried hevc_nvenc, hevc_qsv, hevc_amf, hevc_mf)')
        return 3
    print('ffmpeg=%s encoder=%s' % (ff, encoder))

    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print('PATH NOT FOUND:', root)
        return 2
    outroot = args.outroot or os.environ.get('VIDEO_COMPRESS_REPORTS') or os.path.join(os.getcwd(), 'reports')
    outdir = os.path.join(outroot, args.tag)
    os.makedirs(outdir, exist_ok=True)
    work = os.path.join(tempfile.gettempdir(), 'video-compress', 'work')
    os.makedirs(work, exist_ok=True)

    files = []
    for base, dirs, names in os.walk(root):
        for n in names:
            p = os.path.join(base, n)
            if os.path.splitext(n)[1].lower() in VIDEO_EXT:
                files.append(p)
    if not files:
        print('NO VIDEO FILES under', root)
        return 2

    entries = []
    for i, p in enumerate(files):
        info = probe(ff, p)
        rel = os.path.relpath(p, root)
        entries.append({'rel': rel, 'bytes': os.path.getsize(p), 'dur': round(info['dur'], 2),
                        'w': info['w'], 'h': info['h'], 'vcodec': info['vcodec'], 'kbps': info['kbps']})
        if (i + 1) % 20 == 0:
            print('probed %d/%d' % (i + 1, len(files)))

    total_bytes = sum(e['bytes'] for e in entries)
    total_dur = sum(e['dur'] for e in entries)
    entries.sort(key=lambda e: e['bytes'], reverse=True)
    sample = entries[0]
    sample_path = os.path.join(root, sample['rel'])
    start = max(sample['dur'] * 0.5, 1.0)
    secs = min(args.sample, max(sample['dur'] * 0.3, 5.0))

    tiers = []
    for cq in [int(x) for x in args.tiers.split(',')]:
        tmp = os.path.join(work, 'plan_%s_%d.mp4' % (args.tag, cq))
        t0 = time.time()
        rc, out = run(encode_args(ff, sample_path, tmp, cq, start, secs, sample['h'], encoder))
        el = time.time() - t0
        if rc != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
            print('tier %d encode failed: %s' % (cq, out[:300]))
            continue
        size = os.path.getsize(tmp)
        kbps = size * 8 / 1000.0 / secs
        s = ssim(ff, sample_path, tmp, start, secs)
        ratio = kbps / sample['kbps'] if sample['kbps'] else 0.6
        speed = secs / el if el > 0 else 1.0
        eta = (total_dur / max(speed * min(args.workers, 4) * 0.6, 0.1)) / 3600.0
        tiers.append({'cq': cq, 'sample_kbps': round(kbps, 2), 'ssim': round(s, 4),
                      'ratio': round(ratio, 3), 'est_bytes': int(total_bytes * ratio),
                      'speed': round(speed, 2), 'eta_hours': round(eta, 2)})
        os.remove(tmp)

    # before frames for representative files
    frames = []
    picks = []
    if entries:
        picks.append(entries[0])
        picks.append(entries[len(entries) // 2])
        picks.append(entries[-1])
    seen = set()
    for idx, e in enumerate(picks, 1):
        if e['rel'] in seen:
            continue
        seen.add(e['rel'])
        src = os.path.join(root, e['rel'])
        cw, ch, cx, cy = crop_of(e['w'], e['h'])
        if cw < 32 or ch < 32 or e['dur'] <= 0:
            continue
        t = max(min(e['dur'] * 0.5, max(e['dur'] - 1.0, 0.5)), 0.5)
        png = os.path.join(outdir, 'before_%d.png' % idx)
        run([ff, '-hide_banner', '-v', 'error', '-y', '-ss', ('%.3f' % t), '-i', src,
             '-frames:v', '1', '-vf', 'crop=%d:%d:%d:%d' % (cw, ch, cx, cy), png])
        if os.path.exists(png):
            frames.append({'rel': e['rel'], 'time': round(t, 3), 'crop': [cw, ch, cx, cy],
                           'before_png': os.path.basename(png), 'after_png': 'after_%d.png' % idx,
                           'compare_png': 'compare_%d.png' % idx})

    meta = {'root': root, 'tag': args.tag, 'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
            'encoder': encoder, 'total_bytes': total_bytes, 'total_dur': round(total_dur, 2),
            'files': entries, 'tiers': tiers, 'frames': frames}
    with open(os.path.join(outdir, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    lines = []
    lines.append('# 压缩方案对比')
    lines.append('')
    lines.append('生成时间：%s' % meta['generated'])
    lines.append('')
    lines.append('| 项目 | 数值 |')
    lines.append('| --- | --- |')
    lines.append('| 目录 | `%s` |' % root)
    lines.append('| 视频数量 | %d 个 |' % len(entries))
    lines.append('| 总大小 | %.2f GB |' % (total_bytes / 1024 ** 3))
    lines.append('| 总时长 | %.1f 分钟 |' % (total_dur / 60))
    lines.append('| 分辨率分布 | %s |' % ', '.join(sorted({('%dx%d' % (e['w'], e['h'])) for e in entries})))
    lines.append('| 编码器 | %s |' % encoder)
    lines.append('')
    lines.append('## 可选档位')
    lines.append('')
    lines.append('| 档位 | 预计压缩后 | 预计节省 | 抽样码率 | 抽样 SSIM | 预计耗时 |')
    lines.append('| --- | --- | --- | --- | --- | --- |')
    for t in tiers:
        lines.append('| CQ %d | %.2f GB | %.1f%% | %.1f Mbps | %.3f | %.1f 小时 |' % (
            t['cq'], t['est_bytes'] / 1024 ** 3, 100.0 * (1 - t['est_bytes'] / max(total_bytes, 1)),
            t['sample_kbps'] / 1000.0, t['ssim'], t['eta_hours']))
    lines.append('')
    lines.append('说明：预计值由最大文件的抽样片段推算，实际按内容复杂度浮动；SSIM 越高越接近原始画面。')
    lines.append('')
    lines.append('## 逐文件清单')
    lines.append('')
    lines.append('| 文件 | 大小 GB | 时长 分 | 分辨率 | 码率 Mbps |')
    lines.append('| --- | --- | --- | --- | --- |')
    for e in entries:
        lines.append('| %s | %.2f | %.1f | %dx%d | %.1f |' % (
            e['rel'], e['bytes'] / 1024 ** 3, e['dur'] / 60, e['w'], e['h'], e['kbps'] / 1000.0))
    with open(os.path.join(outdir, 'plan.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    print('PLAN OK tag=%s files=%d total_GB=%.2f dur_min=%.1f' % (
        args.tag, len(entries), total_bytes / 1024 ** 3, total_dur / 60))
    for t in tiers:
        print('  CQ %d -> %.2f GB (save %.0f%%) ssim %.3f eta %.1fh' % (
            t['cq'], t['est_bytes'] / 1024 ** 3, 100.0 * (1 - t['est_bytes'] / max(total_bytes, 1)),
            t['ssim'], t['eta_hours']))
    print('  frames: %d' % len(frames))
    print('PLAN_DIR %s' % outdir)
    return 0


if __name__ == '__main__':
    sys.exit(main())
