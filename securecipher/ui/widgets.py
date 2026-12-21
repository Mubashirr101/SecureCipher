"""Reusable widgets and helpers shared by all pages."""

import math
import secrets
import string
import traceback

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from ..core import CryptoError
from . import theme as theme_mod


# ------------------------------------------------------------------ layout helpers

def label(text: str = "", role: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if role:
        lbl.setObjectName(role)
    lbl.setWordWrap(wrap)
    return lbl


def button(text: str, variant: str = "", slot=None, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if variant:
        b.setProperty("variant", variant)
    if slot:
        b.clicked.connect(slot)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


def field(caption: str, widget, hint: str = "") -> QVBoxLayout:
    items = [label(caption, "fieldLabel"), widget]
    if hint:
        items.append(label(hint, "hint", wrap=True))
    return vbox(*items, spacing=4)


class Card(QFrame):
    def __init__(self, title: str = "", subtitle: str = ""):
        super().__init__()
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 20)
        self.body.setSpacing(12)
        if title:
            self.body.addWidget(label(title, "cardTitle"))
        if subtitle:
            self.body.addWidget(label(subtitle, "muted", wrap=True))

    def add(self, item):
        if isinstance(item, QWidget):
            self.body.addWidget(item)
        else:
            self.body.addLayout(item)
        return item


class Page(QWidget):
    """A scrollable page with a title and subtitle. Add content to `self.content`."""

    def __init__(self, title: str, subtitle: str):
        super().__init__()
        self.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("scrollBody")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.content = QVBoxLayout(body)
        self.content.setContentsMargins(36, 30, 36, 30)
        self.content.setSpacing(18)
        head = vbox(label(title, "pageTitle"), label(subtitle, "pageSubtitle", wrap=True), spacing=4)
        self.content.addLayout(head)


class Segmented(QWidget):
    """A row of mutually exclusive buttons. Emits `changed(index)`."""

    changed = Signal(int)

    def __init__(self, options):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, text in enumerate(options):
            b = QPushButton(text)
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if i == 0:
                b.setProperty("pos", "first")
            if i == len(options) - 1:
                b.setProperty("pos", "last")
            self.group.addButton(b, i)
            lay.addWidget(b)
        lay.addStretch(1)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def index(self) -> int:
        return self.group.checkedId()

    def set_index(self, i: int):
        self.group.button(i).setChecked(True)
        self.changed.emit(i)


def icon_button(icon_name: str, tooltip: str, checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setObjectName("iconButton")
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tooltip)
    b.setCheckable(checkable)
    b.setProperty("iconName", icon_name)
    _retint(b)
    if theme_mod.theme is not None:
        theme_mod.theme.changed.connect(lambda *_: _retint(b))
    return b


def _retint(b: QToolButton):
    color = theme_mod.theme.colors["muted"] if theme_mod.theme else "#888888"
    b.setIcon(theme_mod.tinted_icon(b.property("iconName"), color))


class SecretField(QWidget):
    """A password-style line edit with show/hide and copy buttons."""

    textChanged = Signal(str)

    def __init__(self, placeholder: str = "", copy: bool = True, mono: bool = False):
        super().__init__()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setEchoMode(QLineEdit.Password)
        if mono:
            self.edit.setFont(theme_mod.mono_font())
        self.edit.textChanged.connect(self.textChanged.emit)
        self.toggle = icon_button("view.png", "Show / hide", checkable=True)
        self.toggle.toggled.connect(self._toggle)
        items = [self.edit, self.toggle]
        if copy:
            self.copy_btn = icon_button("copy.png", "Copy to clipboard")
            self.copy_btn.clicked.connect(self._copy)
            items.append(self.copy_btn)
        lay = hbox(*items, spacing=4)
        self.setLayout(lay)

    def _toggle(self, shown: bool):
        self.edit.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        self.toggle.setProperty("iconName", "hide.png" if shown else "view.png")
        _retint(self.toggle)

    def _copy(self):
        if self.text():
            copy_secret(self.text(), self)

    def text(self) -> str:
        return self.edit.text()

    def setText(self, t: str):
        self.edit.setText(t)

    def clear(self):
        self.edit.clear()

    def setReadOnly(self, ro: bool):
        self.edit.setReadOnly(ro)

    def reveal(self, shown: bool = True):
        self.toggle.setChecked(shown)


# ------------------------------------------------------------------ clipboard

CLIPBOARD_CLEAR_SECONDS = 30
_clip = {"timer": None, "value": None}


def _clear_clipboard():
    cb = QApplication.clipboard()
    if _clip["value"] is not None and cb.text() == _clip["value"]:
        cb.clear()
    _clip["value"] = None


def copy_secret(text: str, parent: QWidget = None, what: str = "Copied"):
    """Copy to the clipboard and wipe it again after a while (if it still holds our text)."""
    from PySide6.QtCore import QSettings
    QApplication.clipboard().setText(text)
    secs = int(QSettings().value("clipboard_clear_seconds", CLIPBOARD_CLEAR_SECONDS))
    if secs > 0:
        if _clip["timer"] is None:
            _clip["timer"] = QTimer()
            _clip["timer"].setSingleShot(True)
            _clip["timer"].timeout.connect(_clear_clipboard)
        _clip["value"] = text
        _clip["timer"].start(secs * 1000)
        toast(parent, f"{what}. The clipboard clears in {secs} s.")
    else:
        toast(parent, what)


def copy_plain(text: str, parent: QWidget = None):
    QApplication.clipboard().setText(text)
    toast(parent, "Copied")


# ------------------------------------------------------------------ messages

def _box(parent, icon, title, text, detail=""):
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    if detail:
        box.setInformativeText(detail)
    return box


def info(parent, title, text, detail=""):
    _box(parent, QMessageBox.Information, title, text, detail).exec()


def error(parent, title, text, detail=""):
    _box(parent, QMessageBox.Critical, title, text, detail).exec()


def warn(parent, title, text, detail=""):
    _box(parent, QMessageBox.Warning, title, text, detail).exec()


def confirm(parent, title, text, yes="Continue", danger=False) -> bool:
    box = _box(parent, QMessageBox.Warning if danger else QMessageBox.Question, title, text)
    ok = box.addButton(yes, QMessageBox.AcceptRole)
    ok.setProperty("variant", "danger" if danger else "primary")
    box.addButton("Cancel", QMessageBox.RejectRole)
    box.setDefaultButton(box.buttons()[-1] if danger else ok)
    box.exec()
    return box.clickedButton() is ok


def offer(parent, title, text, action) -> bool:
    """An information box with an extra action button. True if the action was chosen."""
    box = _box(parent, QMessageBox.Information, title, text)
    act = box.addButton(action, QMessageBox.ActionRole)
    box.addButton(QMessageBox.Ok)
    box.exec()
    return box.clickedButton() is act


def toast(parent: QWidget, text: str, ms: int = 2600):
    """A small transient message at the bottom of the window."""
    win = parent.window() if parent else QApplication.activeWindow()
    if win is None:
        return
    old = getattr(win, "_toast", None)
    if old is not None:
        old.deleteLater()
    lbl = QLabel(text, win)
    lbl.setObjectName("toast")
    lbl.adjustSize()
    lbl.move((win.width() - lbl.width()) // 2, win.height() - lbl.height() - 28)
    lbl.show()
    lbl.raise_()
    win._toast = lbl

    def _gone():
        if getattr(win, "_toast", None) is lbl:
            win._toast = None
        lbl.deleteLater()
    QTimer.singleShot(ms, _gone)


# ------------------------------------------------------------------ background work

class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)
    progress = Signal(int, int)


class _Task(QRunnable):
    def __init__(self, fn, signals, with_progress):
        super().__init__()
        self.fn, self.signals, self.with_progress = fn, signals, with_progress

    @Slot()
    def run(self):
        try:
            if self.with_progress:
                res = self.fn(lambda d, t: self.signals.progress.emit(int(d // 1024), int(t // 1024)))
            else:
                res = self.fn()
        except Exception as e:  # reported to the UI thread
            if not isinstance(e, CryptoError):
                traceback.print_exc()
            self.signals.failed.emit(e)
        else:
            self.signals.done.emit(res)


_running = set()


def run_task(fn, on_done, on_error, on_progress=None, busy_widgets=()):
    """Run `fn` on a worker thread; callbacks run on the UI thread.

    If on_progress is given, fn receives a progress(done, total) callable.
    Widgets in busy_widgets are disabled while the task runs.
    """
    signals = _Signals()
    _running.add(signals)
    for w in busy_widgets:
        w.setEnabled(False)
    QApplication.setOverrideCursor(Qt.BusyCursor)

    def finish():
        QApplication.restoreOverrideCursor()
        for w in busy_widgets:
            w.setEnabled(True)
        _running.discard(signals)

    def ok(res):
        finish()
        on_done(res)

    def bad(e):
        finish()
        on_error(e)

    signals.done.connect(ok)
    signals.failed.connect(bad)
    if on_progress:
        signals.progress.connect(on_progress)
    QThreadPool.globalInstance().start(_Task(fn, signals, on_progress is not None))


def describe_error(e: Exception) -> str:
    if isinstance(e, CryptoError):
        return str(e)
    if isinstance(e, FileNotFoundError):
        return f"File not found: {e.filename}"
    if isinstance(e, PermissionError):
        return f"Permission denied: {e.filename or e}"
    if isinstance(e, OSError):
        return f"{e.strerror or e}" + (f": {e.filename}" if getattr(e, "filename", None) else "")
    return f"Unexpected error: {e}"


# ------------------------------------------------------------------ passwords

def generate_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+[]{};:,.?"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw)
                and any(c.isdigit() for c in pw) and any(not c.isalnum() for c in pw)):
            return pw


def password_strength(pw: str):
    """Return (score 0-4, label). A rough estimate from length and character variety."""
    if not pw:
        return 0, ""
    pool = 0
    pool += 26 if any(c.islower() for c in pw) else 0
    pool += 26 if any(c.isupper() for c in pw) else 0
    pool += 10 if any(c.isdigit() for c in pw) else 0
    pool += 33 if any(not c.isalnum() for c in pw) else 0
    unique = len(set(pw))
    bits = min(len(pw), unique * 2) * math.log2(max(pool, 2))
    if pw.lower() in _COMMON:
        bits = 0
    for limit, score, text in ((28, 0, "Very weak"), (40, 1, "Weak"), (60, 2, "Fair"), (80, 3, "Strong")):
        if bits < limit:
            return score, text
    return 4, "Very strong"


_COMMON = {"password", "password1", "password123", "123456", "12345678", "123456789", "qwerty",
           "111111", "abc123", "letmein", "iloveyou", "admin", "welcome", "monkey", "dragon",
           "qwertyuiop", "1234567890", "passw0rd"}


class StrengthMeter(QWidget):
    def __init__(self):
        super().__init__()
        self.bars = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        for _ in range(4):
            f = QFrame()
            f.setFixedHeight(5)
            f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.bars.append(f)
            lay.addWidget(f)
        self.text = label("", "hint")
        self.text.setMinimumWidth(80)
        lay.addWidget(self.text)
        self.update_for("")

    def update_for(self, pw: str):
        score, text = password_strength(pw)
        c = theme_mod.theme.colors if theme_mod.theme else theme_mod.PALETTES["dark"]
        colors = [c["danger"], c["danger"], c["warning"], c["success"], c["success"]]
        filled = max(1, score) if pw else 0
        for i, bar in enumerate(self.bars):
            col = colors[score] if i < filled else c["surface2"]
            bar.setStyleSheet(f"background: {col}; border-radius: 2px;")
        self.text.setText(text)


# ------------------------------------------------------------------ QR codes

QR_MAX_BYTES = 2953   # the most a QR code holds (version 40, lowest error correction)


def qr_image(text: str, scale: int = 0):
    """Render text (as UTF-8) to a black-on-white QImage with a quiet zone. Raises ValueError."""
    import segno
    from PySide6.QtGui import QColor, QImage, QPainter

    data = text.encode("utf-8")
    if not data:
        raise ValueError("There is nothing to show.")
    if len(data) > QR_MAX_BYTES:
        raise ValueError(f"That is too long for a QR code ({len(data)} bytes; the most is "
                         f"{QR_MAX_BYTES}). Save or share it as a file instead.")
    qr = segno.make(data, error="m" if len(data) <= 2331 else "l", micro=False, boost_error=False)
    rows = [list(r) for r in qr.matrix]
    quiet, n = 4, len(rows)
    size = n + 2 * quiet
    scale = scale or max(2, 600 // size)
    img = QImage(size * scale, size * scale, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                p.fillRect((x + quiet) * scale, (y + quiet) * scale, scale, scale, QColor("black"))
    p.end()
    return img


def show_qr(parent: QWidget, title: str, text: str, note: str = "", danger: bool = False):
    """A dialog with the text as a QR code, for a phone running SecureCipher to scan."""
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog

    try:
        img = qr_image(text)
    except ValueError as e:
        warn(parent, "No QR code", str(e))
        return
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    pic = QLabel()
    pic.setPixmap(QPixmap.fromImage(img).scaled(360, 360, Qt.KeepAspectRatio, Qt.FastTransformation))
    pic.setAlignment(Qt.AlignCenter)
    pic.setObjectName("qrCode")
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    save = bb.addButton("Save image…", QDialogButtonBox.ActionRole)
    bb.rejected.connect(dlg.reject)

    def do_save():
        path, _ = QFileDialog.getSaveFileName(dlg, "Save QR code", "securecipher-qr.png", "PNG image (*.png)")
        if path:
            if not img.save(path, "PNG"):
                error(dlg, "Not saved", f"Couldn't write {path}.")
            else:
                toast(dlg, "Saved")

    save.clicked.connect(do_save)
    items = [label(note, "warning" if danger else "muted", wrap=True)] if note else []
    items += [pic, label("Scan it with the SecureCipher app on your phone.", "muted", wrap=True), bb]
    dlg.setLayout(vbox(*items, spacing=12, margins=(20, 20, 20, 20)))
    dlg.exec()
    return dlg
