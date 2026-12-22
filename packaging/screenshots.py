"""Take the README's desktop screenshots with demo data:  python packaging/screenshots.py [out folder]

Runs without a display and in a temporary data folder, so it never touches a real vault.
The phone screenshots come from packaging/screenshots.cjs.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
work = Path(tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = "1.5"
os.environ["SECURECIPHER_DATA_DIR"] = str(work / "data")
os.environ["XDG_CONFIG_HOME"] = str(work / "config")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QCoreApplication, QThreadPool  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

QCoreApplication.setOrganizationName("SecureCipherShots")
QCoreApplication.setApplicationName("SecureCipherShots")
app = QApplication([])
app.setStyle("Fusion")

from securecipher.ui import theme, widgets  # noqa: E402
from securecipher.ui.app import MainWindow  # noqa: E402
from securecipher.ui.pages import files_page, vault_page  # noqa: E402

out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "img"
app.setFont(QFont(theme.load_fonts(), 10))
themes = theme.init_theme()
files_page.info = vault_page.info = widgets.info = lambda *a, **k: None


def settle():
    QThreadPool.globalInstance().waitForDone()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)


def shot(name, widget=None):
    settle()
    (widget or win).grab().save(str(out / f"{name}.png"))
    print(name)


ENTRIES = [("github.com", "alex.morgan", "vQ7#xLm2!RtW9zKp4&Ds", "Recovery codes are in the drawer"),
           ("mail.example.com", "alex@example.com", "Tn5$hYb8@QcE3uJr6*Fw", ""),
           ("bank.example.com", "alexmorgan", "summer2019", ""),
           ("shop.example.com", "alex@example.com", "summer2019", ""),
           ("Home Wi-Fi", "", "Zk4!pGv7#MsX2aNd9%Lh", "Router is in the hallway"),
           ("streaming.example", "alex@example.com", "sunshine", ""),
           ("work.example.org", "a.morgan", "Bd6&wRf3$KyT8eHq5!Vj", "")]


def vault():
    p = win.pages[4]
    return p, p.auth, p.view


themes.set("dark")
win = MainWindow()
win.resize(1240, 800)
win.show()
shot("home")

win.go(1)
t = win.pages[1]
t.secret.setText("four random words together")
t.input.setPlainText("Meet me at the old bridge at seven. Bring the blue folder.")
t.encrypt()
shot("text")

win.go(2)
f = win.pages[2]
folder = work / "Holiday photos"
folder.mkdir()
for i in range(1, 25):
    (folder / f"IMG_{i:04}.jpg").write_bytes(os.urandom(90_000))
f.set_paths([str(folder)])
f.drop.detail.setText("Folder: encrypted as one file · C:\\Users\\Alex\\Pictures")
f.secret.setText("four random words together")
f.encrypt()
shot("files")

win.go(3)
shot("steganography")

win.go(4)
p, a, v = vault()
shot("vault_login")
a.new_user.setText("Alex")
a.new_pw.setText("correct horse battery staple")
a.new_pw2.setText("correct horse battery staple")
a.create()
settle()
for site, user, pw, notes in ENTRIES:
    v.new_entry()
    v.site.setText(site)
    v.username.setText(user)
    v.password.setText(pw)
    v.notes.setPlainText(notes)
    v.save()
v.open_entry(next(e.id for e in p.session.entries() if e.site == "github.com"))
QThreadPool.globalInstance().waitForDone()
for tst in win.findChildren(widgets.QLabel, "toast"):
    tst.hide()
shot("vault")

dlg = v.health_dialog()
dlg.resize(620, 520)
dlg.show()
shot("health", dlg)
dlg.close()

themes.set("light")
shot("vault_light")
win.close()
os._exit(0)
