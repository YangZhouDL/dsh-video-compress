# Third-party notices

## FFmpeg

`assets/bin/ffmpeg.exe` is a static Windows x64 build of FFmpeg 6.1.1:

- Version string: `ffmpeg version 6.1.1-essentials_build-www.gyan.dev`
- Builder: https://www.gyan.dev/ffmpeg/builds/ (essentials build)
- Binary SHA-256: `04E1307997530F9CF2FE35CBA2CA7E8875CA91DA02F89D6C7243DF819C94AD00`
- License of this build: GNU General Public License version 3 (the build enables `--enable-gpl --enable-version3`)

The full GPLv3 text is included as `LICENSE-GPL-3.0.txt`.

FFmpeg source code is available from https://ffmpeg.org/download.html and
https://github.com/FFmpeg/FFmpeg (tags/branches corresponding to 6.1.1). Build
scripts and configuration used by the gyan.dev essentials build are linked from
https://www.gyan.dev/ffmpeg/builds/.

The plugin scripts (`lib/`, `assets/scripts/`, docs, locales) are licensed
separately under the MIT License (see `LICENSE`). The bundled FFmpeg binary is
distributed under GPLv3; its license applies to that binary.
