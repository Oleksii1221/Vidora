from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata
from scripts.windows_version import version_info
from vidora import __version__

root = Path(SPECPATH)
yt_data, yt_binaries, yt_hidden = collect_all('yt_dlp')
ejs_data, ejs_binaries, ejs_hidden = collect_all('yt_dlp_ejs')
datas = yt_data + ejs_data + copy_metadata('yt-dlp') + copy_metadata('Pillow')
datas += [(str(root / 'vidora' / 'locales'), 'vidora/locales'), (str(root / 'tools'), 'tools')]
datas += [(str(root / 'vidora' / 'assets'), 'vidora/assets')]
datas += [(str(root / 'THIRD_PARTY.md'), '.'), (str(root / 'README.md'), '.')]
hidden = yt_hidden + ejs_hidden + collect_submodules('yt_dlp')
excluded = ['PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtQml',
            'PySide6.QtQuick', 'PySide6.QtPdf', 'tkinter', 'pytest']
gui = Analysis(['run.py'], pathex=[str(root)], binaries=yt_binaries + ejs_binaries,
               datas=datas, hiddenimports=hidden, excludes=excluded)
worker = Analysis(['worker_entry.py'], pathex=[str(root)], binaries=yt_binaries + ejs_binaries,
                  datas=datas, hiddenimports=hidden, excludes=['PySide6', 'tkinter', 'pytest'])
gui_pyz = PYZ(gui.pure)
worker_pyz = PYZ(worker.pure)
app = EXE(gui_pyz, gui.scripts, [], exclude_binaries=True, name='Vidora', console=False,
          icon=str(root / 'assets' / 'vidora.ico'), version=version_info(__version__, 'Vidora', 'Vidora media downloader'))
engine = EXE(worker_pyz, worker.scripts, [], exclude_binaries=True, name='VidoraWorker', console=True,
             icon=str(root / 'assets' / 'vidora.ico'), version=version_info(__version__, 'VidoraWorker', 'Vidora download worker'))
bundle = COLLECT(app, engine, gui.binaries, gui.datas, worker.binaries, worker.datas, name='Vidora')
