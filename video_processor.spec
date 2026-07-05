import os

from PyInstaller.utils.hooks import collect_all


# Python dev trên một số máy Windows không tự nhận Tcl/Tk dù file tồn tại.
# Dùng bản sao sạch, đồng thời giúp hook tkinter bundle runtime ổn định.
os.environ["TCL_LIBRARY"] = os.path.abspath("tools/tcl/tcl8.6")
os.environ["TK_LIBRARY"] = os.path.abspath("tools/tcl/tk8.6")


datas = [("schema.sql", ".")]
binaries = [
    ("tools/ffmpeg/bin/ffmpeg.exe", "tools/ffmpeg/bin"),
    ("tools/ffmpeg/bin/ffprobe.exe", "tools/ffmpeg/bin"),
]
hiddenimports = []

for package in ("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "PIL", "pystray"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    ["desktop.py"], pathex=[], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=[], noarchive=False, optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="VideoProcessor",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
coll = COLLECT(
    exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[],
    name="VideoProcessor",
)
