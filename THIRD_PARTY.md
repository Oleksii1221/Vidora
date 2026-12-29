# Third-party components

Vidora uses these independently maintained projects:

- [Qt for Python / PySide6](https://doc.qt.io/qtforpython-6/licenses.html): LGPLv3/GPLv3/commercial. Vidora uses dynamically linked Qt Widgets and Qt SVG; retain the bundled notices and libraries when redistributing. Users may replace compatible Qt DLLs.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp): Unlicense; its dependencies have separate licenses.
- [yt-dlp-ejs](https://github.com/yt-dlp/ejs): Unlicense.
- [PyYAML](https://github.com/yaml/pyyaml): MIT.
- [Pillow](https://python-pillow.org/): MIT-CMU (PIL-style) license; used for local image conversion. The distribution's license notices are included in the Windows build.
- [FFmpeg](https://ffmpeg.org/legal.html): the Gyan essentials build contains GPL components. The tool installer downloads unmodified upstream executables and retains upstream license files. Source/build information: [Gyan builds](https://www.gyan.dev/ffmpeg/builds/), [FFmpeg source](https://ffmpeg.org/download.html#get-sources).
- [Deno](https://github.com/denoland/deno): MIT. [License](https://github.com/denoland/deno/blob/main/LICENSE.md).
- [PyInstaller](https://pyinstaller.org/en/stable/license.html): GPL with a bootloader exception.
- [Inno Setup](https://jrsoftware.org/inno-setup): the Windows installer compiler and setup engine. The compiler is a build dependency; its [license terms](https://github.com/jrsoftware/issrc/blob/main/license.txt) apply separately.

Tools are invoked as separate processes. Downloaded binaries and Python environments are excluded from Git. Python package notices are included by PyInstaller hooks where provided. Review the applicable upstream notices before distributing a build. No project-wide license has been selected by the repository owner yet.
