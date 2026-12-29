# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone PrintedEdges.exe on Windows."""

block_cipher = None

a = Analysis(
    ["src/printed_edges/main.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        ("src/printed_edges/assets/icon.png", "printed_edges/assets"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Unused PySide6 modules (app only uses QtCore, QtGui, QtWidgets)
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtNetwork",
        "PySide6.QtSql",
        "PySide6.QtSvg",
        "PySide6.QtSvgWidgets",
        "PySide6.QtXml",
        "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets",
        "PySide6.QtPrintSupport",
        "PySide6.QtDBus",
        "PySide6.QtTest",
        "PySide6.QtDesigner",
        "PySide6.QtHelp",
        "PySide6.QtCharts",
        # Unused stdlib / dev / scientific modules
        "tkinter",
        "_tkinter",
        "unittest",
        "pydoc",
        "doctest",
        "distutils",
        "setuptools",
        "pip",
        "wheel",
        "pytest",
        "numpy.testing",
        "numpy.f2py",
        "onnxruntime",
        "networkx",
        "scipy",
        "matplotlib",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Trim unused Qt6 runtime DLLs, plugins, and translations pulled in by PyInstaller's
# PySide6 hook. Printed Edges uses pure 2D QPainter (QtCore/QtGui/QtWidgets) and
# loads all user images via Pillow, so these have zero functional impact.
_DROP_BINARY_SUBSTRINGS = (
    "opengl32sw.dll",
    "d3dcompiler_47.dll",
    "qt6network.dll",
    "qt6sql.dll",
    "qt6xml.dll",
    "qt6svg.dll",
    "qt6opengl",
    "qt6qml",
    "qt6quick",
    "qt6pdf",
    "qt6multimedia",
    "qt6dbus.dll",
    "qt6printsupport.dll",
    "qt6virtualkeyboard",
    "qt6test.dll",
    "plugins/tls/",
    "plugins/networkinformation/",
    "plugins/sqldrivers/",
    "plugins/generic/",
    "plugins/platforminputcontexts/",
    "plugins/iconengines/",
    "plugins/multimedia/",
    "plugins/position/",
    "plugins/qmltooling/",
    "plugins/webview/",
    "plugins/imageformats/qsvg",
    "plugins/imageformats/qpdf",
    "plugins/imageformats/qtiff",
    "plugins/imageformats/qwebp",
    "plugins/imageformats/qgif",
    "plugins/imageformats/qjpeg",
)

_DROP_DATA_SUBSTRINGS = (
    "pyside6/translations/",
    "qt6/translations/",
)


def _keep_entry(entry, drop_substrings):
    dest = entry[0].replace("\\", "/").lower()
    src = entry[1].replace("\\", "/").lower()
    return not any(s in dest or s in src for s in drop_substrings)


a.binaries = [b for b in a.binaries if _keep_entry(b, _DROP_BINARY_SUBSTRINGS)]
a.datas = [d for d in a.datas if _keep_entry(d, _DROP_DATA_SUBSTRINGS)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="PrintedEdges",
    icon="src/printed_edges/assets/icon.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
