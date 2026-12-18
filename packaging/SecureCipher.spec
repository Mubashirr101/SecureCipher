# PyInstaller spec: builds a single-file, windowed SecureCipher executable.
#   pyinstaller packaging/SecureCipher.spec
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from securecipher import __version__  # noqa: E402

RES = os.path.join(ROOT, "securecipher", "resources")
datas = [(os.path.join(RES, f), "securecipher/resources")
         for f in ("app_icon.png", "shield_mask.png", "copy.png", "view.png", "hide.png")]
datas += [(os.path.join(RES, "fonts", f"Raleway-{w}.ttf"), "securecipher/resources/fonts")
          for w in ("Regular", "Medium", "SemiBold", "Bold")]

# Qt modules the app never uses: keeps the download small.
excludes = [
    "tkinter", "unittest", "pydoc", "test",
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.Qt3DCore",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtOpenGL", "PySide6.QtSql",
    "PySide6.QtSvg", "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort",
]

a = Analysis(
    [os.path.join(ROOT, "SecureCipher.py")],
    pathex=[ROOT],
    datas=datas,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

version_file = None
if sys.platform == "win32":
    parts = (__version__.split(".") + ["0", "0", "0"])[:4]
    vtuple = tuple(int(p) for p in parts)
    version_file = os.path.join(SPECPATH, "version_info.txt")
    with open(version_file, "w", encoding="utf-8") as f:
        f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={vtuple}, prodvers={vtuple}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Mubashir Shaikh'),
      StringStruct('FileDescription', 'SecureCipher'),
      StringStruct('FileVersion', '{__version__}'),
      StringStruct('InternalName', 'SecureCipher'),
      StringStruct('LegalCopyright', 'GPL-3.0'),
      StringStruct('OriginalFilename', 'SecureCipher.exe'),
      StringStruct('ProductName', 'SecureCipher'),
      StringStruct('ProductVersion', '{__version__}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""")

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SecureCipher",
    icon=os.path.join(RES, "app_icon.ico"),
    version=version_file,
    console=False,
    upx=False,
    strip=False,
    runtime_tmpdir=None,
)
