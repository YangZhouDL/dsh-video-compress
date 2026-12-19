#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Phase 2: verify in-place compression, build before/after images, write report, clean up.

Reads the metadata written by plan_scan.py, probes every video header to compare
duration, renders AFTER frames from the same timestamp/crop, builds the
BEFORE | AFTER | DIFF x6 comparison images, writes report.md and removes
intermediate files (meta.json, before/after frames, .tmp/.orig, temp work files).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode('utf-8', 'replace')


def ffmpeg_name():
    return 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'


def resolve_ffmpeg(explicit):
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


def probe(ff, path):
    rc, out = run([ff, '-hide_banner', '-i', path])
    info = {'dur': None, 'w': 0, 'h': 0, 'vcodec': '', 'acodec': '', 'kbps': 0}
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


def build_compare(before, after, out):
    from PIL import Image, ImageChops, ImageDraw
    b = Image.open(before).convert('RGB')
    a = Image.open(after).convert('RGB')
    if a.size != b.size:
        a = a.resize(b.size)
    d = ImageChops.difference(b, a)
    d = d.point(lambda v: min(255, v * 6))
    w, h = b.size
    pad = 6
    canvas = Image.new('RGB', (w * 3 + pad * 2, h + 22), (18, 18, 18))
    for i, img in enumerate((b, a, d)):
        canvas.paste(img, (i * (w + pad), 22))
    dr = ImageDraw.Draw(canvas)
    labels = ['BEFORE', 'AFTER', 'DIFF x6']
    for i, lab in enumerate(labels):
        dr.text((i * (w + pad) + 6, 6), lab, fill=(240, 240, 240))
    canvas.save(out)
    return canvas.size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--ff', default=None)
    ap.add_argument('--outroot', default=None)
    ap.add_argument('--keep-plan', action='store_true', default=True)
    args = ap.parse_args()

    ff = resolve_ffmpeg(args.ff)
    root = os.path.abspath(args.path)
    outroot = args.outroot or os.environ.get('VIDEO_COMPRESS_REPORTS') or os.path.join(os.getcwd(), 'reports')
    outdir = os.path.join(outroot, args.tag)
    meta_path = os.path.join(outdir, 'meta.json')
    if not os.path.exists(meta_path):
        print('META MISSING:', meta_path)
        return 2
    with open(meta_path, 'r', encoding='utf-8') as f:
        meta = json.load(f)

    before_total = meta['total_bytes']
    rows = []
    bad = []
    after_total = 0
    for e in meta['files']:
        p = os.path.join(root, e['rel'])
        if not os.path.exists(p):
            bad.append('%s 文件缺失' % e['rel'])
            continue
        now = os.path.getsize(p)
        after_total += now
        info = probe(ff, p)
        status = 'OK'
        note = ''
        if info['dur'] is None:
            status = 'UNREADABLE'
            note = '无法解码'
            bad.append('%s 无法解码' % e['rel'])
        elif e['dur'] > 1 and abs(info['dur'] - e['dur']) > 3:
            status = 'DURATION'
            note = '时长 %.1fs 与源 %.1fs 不一致' % (info['dur'], e['dur'])
            bad.append('%s %s' % (e['rel'], note))
        rows.append({'rel': e['rel'], 'before': e['bytes'], 'after': now,
                     'ratio': 100.0 * now / max(e['bytes'], 1),
                     'dur': e['dur'], 'w': e['w'], 'h': e['h'], 'vcodec': info['vcodec'],
                     'acodec': info['acodec'], 'status': status, 'note': note})

    # real before/after images
    frames = []
    for fr in meta.get('frames', []):
        src = os.path.join(root, fr['rel'])
        before_png = os.path.join(outdir, fr['before_png'])
        after_png = os.path.join(outdir, fr['after_png'])
        cmp_png = os.path.join(outdir, fr['compare_png'])
        if not os.path.exists(src) or not os.path.exists(before_png):
            continue
        cw, ch, cx, cy = fr['crop']
        run([ff, '-hide_banner', '-v', 'error', '-y', '-ss', ('%.3f' % fr['time']), '-i', src,
             '-frames:v', '1', '-vf', 'crop=%d:%d:%d:%d' % (cw, ch, cx, cy), after_png])
        if not os.path.exists(after_png):
            continue
        try:
            build_compare(before_png, after_png, cmp_png)
            frames.append({'rel': fr['rel'], 'time': fr['time'], 'png': os.path.basename(cmp_png)})
        except Exception as ex:
            print('compare failed for', fr['rel'], ex)

    saved = before_total - after_total
    lines = []
    lines.append('# 视频原地压缩报告')
    lines.append('')
    lines.append('生成时间：%s' % time.strftime('%Y-%m-%d %H:%M:%S'))
    lines.append('')
    lines.append('| 项目 | 数值 |')
    lines.append('| --- | --- |')
    lines.append('| 目录 | `%s` |' % root)
    lines.append('| 视频数量 | %d 个 |' % len(rows))
    lines.append('| 压缩前 | %.2f GB |' % (before_total / 1024 ** 3))
    lines.append('| 压缩后 | %.2f GB |' % (after_total / 1024 ** 3))
    lines.append('| 节省 | %.2f GB（%.1f%%） |' % (saved / 1024 ** 3, 100.0 * saved / max(before_total, 1)))
    lines.append('| 校验 | %d/%d 通过，异常 %d 个 |' % (len(rows) - len(bad), len(rows), len(bad)))
    if meta.get('encoder'):
        lines.append('| 编码器 | %s |' % meta['encoder'])
    lines.append('')
    if frames:
        lines.append('## 前后对比图')
        lines.append('')
        for i, fr in enumerate(frames, 1):
            lines.append('%d. `%s`（取自 %s 的第 %.0f 秒）' % (i, fr['png'], fr['rel'], fr['time']))
            lines.append('')
            lines.append('![%d](<%s>)' % (i, fr['png']))
            lines.append('')
    lines.append('## 逐文件结果')
    lines.append('')
    lines.append('| 文件 | 压缩前 GB | 压缩后 GB | 比例 | 分辨率 | 状态 |')
    lines.append('| --- | --- | --- | --- | --- | --- |')
    for r in rows:
        lines.append('| %s | %.2f | %.2f | %.0f%% | %dx%d | %s |' % (
            r['rel'], r['before'] / 1024 ** 3, r['after'] / 1024 ** 3, r['ratio'],
            r['w'], r['h'], r['status']))
    if bad:
        lines.append('')
        lines.append('## 异常')
        lines.append('')
        for b in bad:
            lines.append('- %s' % b)
    with open(os.path.join(outdir, 'report.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    # cleanup intermediates
    removed = 0
    for base, dirs, names in os.walk(root):
        for n in names:
            if n.endswith('.tmp.mp4') or n.endswith('.orig.mp4'):
                try:
                    os.remove(os.path.join(base, n))
                    removed += 1
                except Exception:
                    pass
    tmp_root = os.path.join(tempfile.gettempdir(), 'video-compress')
    work = os.path.join(tmp_root, 'work')
    if os.path.isdir(work):
        for n in os.listdir(work):
            p = os.path.join(work, n)
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except Exception:
                pass
    logs_dir = os.path.join(tmp_root, 'logs')
    if os.path.isdir(logs_dir):
        for n in os.listdir(logs_dir):
            try:
                os.remove(os.path.join(logs_dir, n))
            except Exception:
                pass
    for fr in meta.get('frames', []):
        for k in ('before_png', 'after_png'):
            p = os.path.join(outdir, fr.get(k, ''))
            if os.path.exists(p):
                os.remove(p)
    if os.path.exists(meta_path):
        os.remove(meta_path)
    for f in os.listdir(outdir):
        if f.startswith('plan_') and f.endswith('.mp4'):
            os.remove(os.path.join(outdir, f))

    print('FINALIZE OK files=%d bad=%d before_GB=%.2f after_GB=%.2f saved_GB=%.2f images=%d tmp_removed=%d' % (
        len(rows), len(bad), before_total / 1024 ** 3, after_total / 1024 ** 3,
        saved / 1024 ** 3, len(frames), removed))
    for b in bad[:10]:
        print('  BAD:', b)
    print('REPORT', os.path.join(outdir, 'report.md'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
