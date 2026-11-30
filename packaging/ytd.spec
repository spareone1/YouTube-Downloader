# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 설정. 직접 부르지 말고 packaging/build.py 를 쓴다.
#   python -m PyInstaller packaging/ytd.spec --noconfirm --distpath dist --workpath build/pyinstaller
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821 (PyInstaller가 넣어 주는 변수)
sys.path.insert(0, str(ROOT / "src"))
from ytd import AUTHOR, COPYRIGHT_YEAR, __version__  # noqa: E402
from ytd.core.paths import platform_key  # noqa: E402

PLAT = platform_key()
EXE_SUFFIX = ".exe" if PLAT == "win" else ""
ALLOW_NO_VENDOR = os.environ.get("YTD_ALLOW_NO_VENDOR") == "1"  # 개발용: 동봉 없이 빌드

# ---- 동봉 도구: ffmpeg·ffprobe(필수), deno(선택) → 번들 안 ffmpeg/, deno/
binaries = []
for kind, names, required in (("ffmpeg", ("ffmpeg", "ffprobe"), True), ("deno", ("deno",), False)):
    for n in names:
        exe = ROOT / "vendor" / kind / PLAT / f"{n}{EXE_SUFFIX}"
        if exe.is_file():
            binaries.append((str(exe), kind))
        elif required and not ALLOW_NO_VENDOR:
            raise SystemExit(f"{exe} 가 없습니다. 먼저 python packaging/fetch_vendor.py 를 실행하세요.")

# Linux: Qt 6.5+ xcb 플랫폼 플러그인이 쓰는 libxcb-cursor는 배포판에 기본으로 없는 경우가 많다
if PLAT == "linux":
    for cand in ("/usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0", "/usr/lib64/libxcb-cursor.so.0"):
        if Path(cand).is_file():
            binaries.append((cand, "."))
            break

datas = [(str(ROOT / "assets" / "icon.png"), "assets"), (str(ROOT / "assets" / "icon-256.png"), "assets")]
datas += collect_data_files("yt_dlp_ejs")          # 유튜브 서명 계산용 JS 스크립트
_LICENSES = ROOT / "build" / "licenses"               # packaging/notices.py 가 만든 오픈소스 고지
if _LICENSES.is_dir():
    datas.append((str(_LICENSES), "licenses"))
elif not ALLOW_NO_VENDOR:
    raise SystemExit("build/licenses 가 없습니다. packaging/build.py 로 빌드하세요.")
hiddenimports = collect_submodules("yt_dlp_ejs")

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        "tkinter", "unittest", "pytest", "pytestqt",
        # 쓰지 않는 큰 Qt 모듈
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
        "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore",
        "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization",
        "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql", "PySide6.QtTest",
        "PySide6.QtDesigner", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    ],
    noarchive=False,
)
# Qt 플러그인을 따라 들어오는, 쓰지 않는 모듈(PDF·QML·Quick·가상 키보드)을 뺀다 (~20MB)
_UNUSED_QT = ("QtPdf", "QtQuick", "QtQml", "QtVirtualKeyboard", "qpdf", "qtvirtualkeyboard")
a.binaries = [b for b in a.binaries if not any(x in b[0] for x in _UNUSED_QT)]
a.datas = [d for d in a.datas if not any(x in d[0] for x in _UNUSED_QT)]

pyz = PYZ(a.pure)  # noqa: F821

icon = str(ROOT / "assets" / "icon.png")  # Pillow가 .ico / .icns로 바꿔 준다
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ytd",
    console=False,      # 창 모드 (Windows에서 콘솔 창이 뜨지 않게)
    icon=icon,
    upx=False,          # UPX 압축은 백신 오탐을 늘린다
)
coll = COLLECT(exe, a.binaries, a.datas, name="ytd", upx=False)  # noqa: F821

if PLAT == "mac":
    app = BUNDLE(  # noqa: F821
        coll,
        name="YTDownloader.app",
        icon=icon,
        bundle_identifier="io.github.ytd.downloader",
        version=__version__,
        info_plist={
            "CFBundleName": "YTDownloader",
            "CFBundleDisplayName": "유튜브 다운로더",
            "CFBundleShortVersionString": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSRequiresAquaSystemAppearance": False,  # 다크 모드 따라가기
            "NSHumanReadableCopyright": f"© {COPYRIGHT_YEAR} {AUTHOR}",
        },
    )
