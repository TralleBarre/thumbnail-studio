"""
Shared look for Thumbnail Studio: themes, glass panels, buttons, sliders, overlays.
Same design language as ChatLens (gradient themes, frosted glass, frameless window).
"""
import json
import math
import time
from pathlib import Path
from urllib.parse import urlencode

from PySide6.QtCore import (Qt, QObject, QTimer, QPointF, QRectF, QUrl, Property, Signal,
                            QPropertyAnimation, QEasingCurve, QSequentialAnimationGroup)
from PySide6.QtGui import (QColor, QPainter, QLinearGradient, QPen, QFont, QFontMetricsF,
                           QPainterPath, QPalette, QPixmap)
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QGraphicsOpacityEffect,
                               QSizePolicy, QColorDialog)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

APP = "Thumbnail Studio"
APP_ID = "ThumbnailStudio"
VERSION = "1.0"
CONF_DIR = Path.home() / ".thumbnailstudio"
CONF_FILE = CONF_DIR / "config.json"
# Google sign-in (required to use the app). A "Desktop app" OAuth client from Google Cloud (see README).
# Built-in values win over values pasted in the setup form.
# The values live in secrets_local.py (not in git, see secrets_local.example.py) and get bundled into the exe.
try:
    from secrets_local import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
except ImportError:
    GOOGLE_CLIENT_ID = GOOGLE_CLIENT_SECRET = ""
FONT = "Segoe UI Variable Display"
ICON_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]

ICON = {"settings": "", "back": "", "close": "", "link": "", "add": "",
        "delete": "", "undo": "", "redo": "", "save": "", "open": "",
        "image": "", "text": "", "download": "", "home": "", "eye": "",
        "hide": "", "lock": "", "unlock": "", "up": "", "down": "",
        "copy": "", "emoji": "", "layers": "", "preview": "", "color": "",
        "cut": "", "rotate": "", "shape": "", "bg": "", "replace": "",
        "check": "", "warn": "", "phone": "", "flip": ""}

THEMES = [
    {"name": "Aurora",   "colors": ["#4f46e5", "#9333ea", "#db2777"], "accent": "#c084fc"},
    {"name": "Ocean",    "colors": ["#0891b2", "#2563eb", "#1e3a8a"], "accent": "#38bdf8"},
    {"name": "Sunset",   "colors": ["#f59e0b", "#ef4444", "#be185d"], "accent": "#fda4af"},
    {"name": "Forest",   "colors": ["#16a34a", "#047857", "#134e4a"], "accent": "#86efac"},
    {"name": "Candy",    "colors": ["#f472b6", "#a78bfa", "#60a5fa"], "accent": "#fbcfe8"},
    {"name": "Lime",     "colors": ["#84cc16", "#16a34a", "#0f766e"], "accent": "#d9f99d"},
    {"name": "Glacier",  "colors": ["#22d3ee", "#3b82f6", "#6366f1"], "accent": "#a5f3fc"},
    {"name": "Ember",    "colors": ["#1c1917", "#7c2d12", "#ea580c"], "accent": "#fb923c"},
    {"name": "Midnight", "colors": ["#0b0b18", "#1e1b4b", "#312e81"], "accent": "#818cf8"},
    {"name": "Graphite", "colors": ["#09090b", "#18181b", "#27272a"], "accent": "#a78bfa"},
    {"name": "Daylight", "colors": ["#f8fafc", "#e0e7ff", "#fae8ff"], "accent": "#7c3aed", "ink": "#1e1b2e"},
    {"name": "Peach",    "colors": ["#fff7ed", "#ffe4e6", "#fce7f3"], "accent": "#e11d48", "ink": "#3b1d2a"},
]
DEFAULTS = {"theme": "Sunset", "snap": True, "recent": [], "google": {},
            "google_client_id": GOOGLE_CLIENT_ID, "google_client_secret": GOOGLE_CLIENT_SECRET,
            "feed_title": "I Tried This For 24 Hours... (insane result)", "feed_channel": "Your Channel"}


# ================================================================= helpers
def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return QColor(round(lerp(c1.red(), c2.red(), t)), round(lerp(c1.green(), c2.green(), t)),
                  round(lerp(c1.blue(), c2.blue(), t)), round(lerp(c1.alpha(), c2.alpha(), t)))


def with_alpha(c, a):
    c = QColor(c)
    c.setAlpha(int(clamp(a, 0, 255)))
    return c


def white(a):
    return QColor(255, 255, 255, int(clamp(a, 0, 255)))


def theme_by_name(name):
    return next((t for t in THEMES if t["name"] == name), THEMES[0])


class T:
    """The live theme. The window animates these values between themes."""
    c = [QColor(x) for x in THEMES[0]["colors"]]
    ink = QColor("#ffffff")
    accent = QColor(THEMES[0]["accent"])


def lu():
    """0 = light text on a dark/colored theme, 1 = dark text on a light theme."""
    return clamp((1.0 - T.ink.lightnessF()) / 0.85)


def ink(a=255):
    return with_alpha(T.ink, a)


def on_accent():
    return QColor("#16121f") if T.accent.lightnessF() > 0.68 else QColor("#ffffff")


def make_font(size, weight=QFont.Weight.Normal, spacing=0.0, italic=False):
    f = QFont(FONT)
    f.setPointSizeF(size)
    f.setWeight(weight)
    f.setItalic(italic)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def icon_font(size):
    f = QFont()
    f.setFamilies(ICON_FONTS)
    f.setPointSizeF(size)
    return f


def anim(target, prop, ms, curve=QEasingCurve.Type.OutCubic):
    a = QPropertyAnimation(target, prop, target)
    a.setDuration(ms)
    a.setEasingCurve(curve)
    return a


def run(a, start, end):
    a.stop()
    a.setStartValue(start)
    a.setEndValue(end)
    a.start()


def fprop(name):
    """Float Qt property that repaints the widget when it changes."""
    def getter(self):
        return getattr(self, name)

    def setter(self, v):
        setattr(self, name, v)
        self.update()
    return Property(float, getter, setter)


def load_config():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONF_FILE.read_text("utf-8")))
    except (OSError, ValueError):
        pass
    for key, const in (("google_client_id", GOOGLE_CLIENT_ID), ("google_client_secret", GOOGLE_CLIENT_SECRET)):
        if const:
            cfg[key] = const
    if not isinstance(cfg.get("recent"), list):
        cfg["recent"] = []
    return cfg


def save_config(cfg):
    try:
        CONF_DIR.mkdir(parents=True, exist_ok=True)
        CONF_FILE.write_text(json.dumps(cfg, indent=2), "utf-8")
    except OSError:
        pass


def edit_style(ink_c, light):
    r, g, b = ink_c.red(), ink_c.green(), ink_c.blue()
    bg, bgf, bd = int(lerp(30, 175, light)), int(lerp(50, 215, light)), int(lerp(62, 235, light))
    base = (f"background: rgba(255,255,255,{bg}); border: 1px solid rgba(255,255,255,{bd});"
            f" color: rgb({r},{g},{b}); font-family: '{FONT}'; selection-background-color: rgba({r},{g},{b},70);")
    focus = f"background: rgba(255,255,255,{bgf}); border: 1px solid rgba({r},{g},{b},150);"
    menu_bg = "rgb(250,250,252)" if light > 0.5 else "rgb(28,24,44)"
    return (f"QLineEdit {{ {base} border-radius: 14px; padding: 0 14px; font-size: 10.5pt; }}"
            f"QLineEdit:focus {{ {focus} }}"
            f"QPlainTextEdit {{ {base} border-radius: 14px; padding: 8px 10px; font-size: 11pt; }}"
            f"QPlainTextEdit:focus {{ {focus} }}"
            f"QComboBox {{ {base} border-radius: 14px; padding: 0 14px; font-size: 10.5pt; }}"
            f"QComboBox:focus {{ {focus} }}"
            "QComboBox::drop-down { border: none; width: 26px; }"
            f"QComboBox QAbstractItemView {{ background: {menu_bg}; color: rgb({r},{g},{b});"
            f" selection-background-color: rgba({r},{g},{b},50); border: 1px solid rgba({r},{g},{b},60);"
            " border-radius: 8px; padding: 4px; outline: none; }")


def scroll_style(ink_c):
    r, g, b = ink_c.red(), ink_c.green(), ink_c.blue()
    return ("QScrollBar:vertical { background: transparent; width: 6px; margin: 6px 1px; }"
            f"QScrollBar::handle:vertical {{ background: rgba({r},{g},{b},70); border-radius: 3px; min-height: 30px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: rgba({r},{g},{b},120); }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
            "QScrollBar:horizontal { height: 0; }")


def paint_glass(p, r, radius, solid=False):
    """Frosted glass panel. solid=True adds an opaque theme-colored base (for overlays)."""
    light = lu()
    p.setPen(Qt.PenStyle.NoPen)
    if solid:
        base = QLinearGradient(r.topLeft(), r.bottomRight())
        if light > 0.5:
            base.setColorAt(0, QColor(255, 255, 255, 250))
            base.setColorAt(1, mix(QColor("#ffffff"), T.c[1], 0.25))
        else:
            base.setColorAt(0, mix(T.c[0], QColor("#000000"), 0.35))
            base.setColorAt(1, mix(T.c[2], QColor("#000000"), 0.45))
        p.setBrush(base)
        p.drawRoundedRect(r, radius, radius)
    g = QLinearGradient(r.topLeft(), r.bottomLeft())
    g.setColorAt(0, white(lerp(46, 170, light)))
    g.setColorAt(1, white(lerp(16, 120, light)))
    p.setBrush(g)
    p.setPen(QPen(white(lerp(72, 230, light)), 1))
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


def draw_logo(p, r):
    """Thumbnail Studio mark: gradient tile, white 16:9 frame with a play button and a sparkle."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = r.width()
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor("#f97316"))
    g.setColorAt(0.55, QColor("#ec4899"))
    g.setColorAt(1, QColor("#8b5cf6"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, s * 0.26, s * 0.26)
    fr = QRectF(r.left() + s * 0.16, r.top() + s * 0.28, s * 0.62, s * 0.46)
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(fr, s * 0.09, s * 0.09)
    tri = QPainterPath()
    cx, cy = fr.center().x() + s * 0.01, fr.center().y()
    tri.moveTo(cx - s * 0.075, cy - s * 0.10)
    tri.lineTo(cx + s * 0.11, cy)
    tri.lineTo(cx - s * 0.075, cy + s * 0.10)
    tri.closeSubpath()
    tg = QLinearGradient(QPointF(cx - s * 0.1, cy - s * 0.1), QPointF(cx + s * 0.1, cy + s * 0.1))
    tg.setColorAt(0, QColor("#f97316"))
    tg.setColorAt(1, QColor("#db2777"))
    p.setBrush(tg)
    p.drawPath(tri)
    # sparkle
    sx, sy, k = r.left() + s * 0.78, r.top() + s * 0.26, s * 0.13
    star = QPainterPath()
    star.moveTo(sx, sy - k)
    star.quadTo(sx, sy, sx + k, sy)
    star.quadTo(sx, sy, sx, sy + k)
    star.quadTo(sx, sy, sx - k, sy)
    star.quadTo(sx, sy, sx, sy - k)
    p.setBrush(QColor("#fde047"))
    p.setPen(QPen(QColor("#ffffff"), max(1.0, s * 0.025)))
    p.drawPath(star)
    p.restore()


def draw_google_g(p, r):
    """The four-colour G used on 'Sign in with Google' buttons."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = r.width()
    w = s * 0.2
    rr = r.adjusted(w / 2, w / 2, -w / 2, -w / 2)
    for col, start, span in (("#ea4335", 45, 95), ("#fbbc05", 140, 80), ("#34a853", 220, 90), ("#4285f4", 310, 50)):
        pen = QPen(QColor(col), w)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        p.drawArc(rr, int(start * 16), int(span * 16))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#4285f4"))
    p.drawRect(QRectF(r.center().x(), r.center().y() - w / 2, s * 0.48, w))
    p.restore()


# ================================================================= network
class Net(QObject):
    """Tiny async HTTP helper (JSON in/out) on top of QNetworkAccessManager."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)

    def _req(self, url, headers):
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(20000)
        req.setRawHeader(b"User-Agent", f"{APP_ID}/{VERSION}".encode())
        for k, v in (headers or {}).items():
            req.setRawHeader(k.encode(), v.encode())
        return req

    def get(self, url, cb, headers=None):
        reply = self.nam.get(self._req(url, headers))
        reply.finished.connect(lambda r=reply: self._done(r, cb))

    def post(self, url, form, cb, headers=None):
        h = dict(headers or {})
        h["Content-Type"] = "application/x-www-form-urlencoded"
        reply = self.nam.post(self._req(url, h), urlencode(form).encode())
        reply.finished.connect(lambda r=reply: self._done(r, cb))

    def _done(self, reply, cb):
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        raw = bytes(reply.readAll())
        reply.deleteLater()
        try:
            data = json.loads(raw.decode("utf-8")) if raw else None
        except (ValueError, UnicodeDecodeError):
            data = None
        if cb:
            cb(status, data)


class Images(QObject):
    """Small image cache for avatars."""
    changed = Signal()

    def __init__(self, nam, parent=None):
        super().__init__(parent)
        self.nam = nam
        self.cache = {}
        self.pending = set()

    def get(self, url):
        pm = self.cache.get(url)
        if pm is not None:
            return pm if not pm.isNull() else None
        if url not in self.pending:
            self.pending.add(url)
            req = QNetworkRequest(QUrl(url))
            req.setRawHeader(b"User-Agent", f"{APP_ID}/{VERSION}".encode())
            reply = self.nam.get(req)
            reply.finished.connect(lambda r=reply, u=url: self._done(u, r))
        return None

    def _done(self, url, reply):
        pm = QPixmap()
        pm.loadFromData(bytes(reply.readAll()))
        reply.deleteLater()
        self.pending.discard(url)
        self.cache[url] = pm
        self.changed.emit()


# ================================================================= widgets
class GlassCard(QWidget):
    def __init__(self, parent=None, radius=26, solid=False):
        super().__init__(parent)
        self.radius = radius
        self.solid = solid

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_glass(p, QRectF(self.rect()), self.radius, self.solid)


class Label(QLabel):
    """QLabel that follows the theme's ink color."""

    def __init__(self, text="", size=10.5, weight=QFont.Weight.Normal, alpha=255, parent=None, spacing=0.0):
        super().__init__(text, parent)
        self.alpha = alpha
        self.setFont(make_font(size, weight, spacing))
        self.setStyleSheet("background: transparent;")

    def paintEvent(self, e):
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.WindowText, ink(self.alpha))
        self.setPalette(pal)
        super().paintEvent(e)


def section(text):
    return Label(text, 8.5, QFont.Weight.Bold, 150, spacing=1.5)


class _Hover(QWidget):
    """Base for clickable painted widgets with a hover animation."""
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hover_anim = anim(self, b"hover", 170)

    hover = fprop("_hover")

    def enterEvent(self, e):
        run(self.hover_anim, self._hover, 1.0)

    def leaveEvent(self, e):
        run(self.hover_anim, self._hover, 0.0)

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class PillButton(QWidget):
    clicked = Signal()

    def __init__(self, text, primary=True, w=150, h=46, parent=None, size=10.5, glyph=""):
        super().__init__(parent)
        self._text = text
        self.glyph = glyph
        self.primary = primary
        self.font_size = size
        self._hover = 0.0
        self._press = 0.0
        self.setFixedHeight(h)
        if w:
            self.setFixedWidth(w)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hover_anim = anim(self, b"hover", 180)
        self.press_anim = anim(self, b"press", 100)

    hover = fprop("_hover")
    press = fprop("_press")

    def setText(self, t):
        self._text = t
        self.update()

    def enterEvent(self, e):
        run(self.hover_anim, self._hover, 1.0)

    def leaveEvent(self, e):
        run(self.hover_anim, self._hover, 0.0)

    def mousePressEvent(self, e):
        e.accept()
        self.press_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.press_anim.setDuration(90)
        run(self.press_anim, self._press, 1.0)

    def mouseReleaseEvent(self, e):
        self.press_anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self.press_anim.setDuration(320)
        run(self.press_anim, self._press, 0.0)
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = 1.0 - 0.05 * self._press + 0.02 * self._hover
        w, h = self.width() * s - 3, self.height() * s - 3
        r = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        light = lu()
        if self.primary:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, T.accent.lighter(100 + int(12 * self._hover)))
            g.setColorAt(1, mix(T.accent, T.c[1], 0.35))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            col = on_accent()
        else:
            p.setPen(QPen(white(lerp(95, 230, light) + 50 * self._hover), 1.2))
            p.setBrush(white(lerp(22, 150, light) + lerp(24, 60, light) * self._hover))
            col = ink(250)
        p.drawRoundedRect(r, min(h / 2, 16), min(h / 2, 16))
        p.setPen(col)
        if self.glyph and self._text:
            f = make_font(self.font_size, QFont.Weight.DemiBold)
            fi = icon_font(self.font_size * 1.05)
            tw = QFontMetricsF(f).horizontalAdvance(self._text)
            total = tw + 26
            x = r.center().x() - total / 2
            p.setFont(fi)
            p.drawText(QRectF(x, r.top(), 18, r.height()), Qt.AlignmentFlag.AlignCenter, self.glyph)
            p.setFont(f)
            p.drawText(QRectF(x + 26, r.top(), tw + 4, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._text)
        elif self.glyph:
            p.setFont(icon_font(self.font_size * 1.1))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.glyph)
        else:
            p.setFont(make_font(self.font_size, QFont.Weight.DemiBold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._text)


class IconButton(_Hover):
    def __init__(self, glyph, tip="", size=38, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.active = False
        self.enabled_look = True
        self.setFixedSize(size, size)
        self.setToolTip(tip)

    def set_enabled(self, on):
        self.enabled_look = on
        self.update()

    def mouseReleaseEvent(self, e):
        if self.enabled_look:
            super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = lu()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.PenStyle.NoPen)
        if self.active:
            p.setBrush(with_alpha(T.accent, 200))
        else:
            hv = self._hover if self.enabled_look else 0
            p.setBrush(white(lerp(14, 110, light) + lerp(30, 70, light) * hv))
        p.drawEllipse(r)
        p.setPen(on_accent() if self.active else ink(235 if self.enabled_look else 90))
        p.setFont(icon_font(self.height() * 0.30))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.glyph)


class ToolTile(_Hover):
    """Square tool button with an icon and a label (left tool rail)."""

    def __init__(self, glyph, text, parent=None):
        super().__init__(parent)
        self.glyph, self.text = glyph, text
        self.active = False
        self.setFixedSize(76, 70)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = lu()
        r = QRectF(self.rect()).adjusted(3, 3 - 2 * self._hover, -3, -3 - 2 * self._hover)
        p.setPen(Qt.PenStyle.NoPen)
        if self.active:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, T.accent)
            g.setColorAt(1, mix(T.accent, T.c[1], 0.4))
            p.setBrush(g)
        else:
            p.setBrush(white(lerp(18, 120, light) + lerp(28, 70, light) * self._hover))
        p.drawRoundedRect(r, 18, 18)
        col = on_accent() if self.active else ink(240)
        p.setPen(col)
        p.setFont(icon_font(16))
        p.drawText(QRectF(r.left(), r.top() + 8, r.width(), 28), Qt.AlignmentFlag.AlignCenter, self.glyph)
        p.setFont(make_font(8.6, QFont.Weight.DemiBold))
        p.drawText(QRectF(r.left(), r.top() + 36, r.width(), 22), Qt.AlignmentFlag.AlignCenter, self.text)


class Segmented(QWidget):
    changed = Signal(int)

    def __init__(self, items, parent=None, height=40):
        super().__init__(parent)
        self.items = items
        self.index = 0
        self._slide = 0.0
        self.setFixedHeight(height)
        self.setMinimumWidth(60 * len(items))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slide_anim = anim(self, b"slide", 420, QEasingCurve.Type.OutQuint)

    slide = fprop("_slide")

    def set_index(self, i, animate=True):
        self.index = i
        if animate:
            run(self.slide_anim, self._slide, float(i))
        else:
            self._slide = float(i)
            self.update()

    def mousePressEvent(self, e):
        e.accept()
        i = int(e.position().x() / (self.width() / len(self.items)))
        i = max(0, min(len(self.items) - 1, i))
        if i != self.index:
            self.set_index(i)
            self.changed.emit(i)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.items)
        w, h = self.width() / n, self.height()
        light = lu()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(white(lerp(26, 120, light)))
        p.drawRoundedRect(QRectF(self.rect()), h / 2, h / 2)
        pill = QRectF(4 + self._slide * w, 4, w - 8, h - 8)
        p.setBrush(T.accent)
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        p.setFont(make_font(9.4, QFont.Weight.DemiBold))
        for i, name in enumerate(self.items):
            t = max(0.0, 1.0 - abs(self._slide - i))
            p.setPen(mix(ink(215), on_accent(), t))
            p.drawText(QRectF(i * w, 0, w, h), Qt.AlignmentFlag.AlignCenter, name)


class Switch(QWidget):
    toggled = Signal(bool)

    def __init__(self, on=False, parent=None):
        super().__init__(parent)
        self.on = on
        self._pos = 1.0 if on else 0.0
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pos_anim = anim(self, b"knob", 260, QEasingCurve.Type.OutCubic)

    knob = fprop("_pos")

    def mousePressEvent(self, e):
        e.accept()
        self.on = not self.on
        run(self.pos_anim, self._pos, 1.0 if self.on else 0.0)
        self.toggled.emit(self.on)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mix(ink(60), T.accent, self._pos))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        kr = r.height() / 2 - 3
        x = lerp(r.left() + 3 + kr, r.right() - 3 - kr, self._pos)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(x, r.center().y()), kr, kr)


class Slider(QWidget):
    """Label + value on top, a soft track below. changed while dragging, committed on release."""
    changed = Signal(float)
    committed = Signal()

    def __init__(self, title, lo, hi, value, step=1.0, fmt="{:.0f}", default=None, parent=None):
        super().__init__(parent)
        self.title, self.lo, self.hi, self.step, self.fmt = title, lo, hi, step, fmt
        self.value = value
        self.default = value if default is None else default
        self._hover = 0.0
        self.drag = False
        self.setFixedHeight(46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Drag to change. Double-click to reset.")
        self.hover_anim = anim(self, b"hover", 160)

    hover = fprop("_hover")

    def enterEvent(self, e):
        run(self.hover_anim, self._hover, 1.0)

    def leaveEvent(self, e):
        run(self.hover_anim, self._hover, 0.0)

    def track(self):
        return QRectF(8, 30, self.width() - 16, 8)

    def _set_from(self, x):
        tr = self.track()
        t = clamp((x - tr.left()) / tr.width())
        v = self.lo + t * (self.hi - self.lo)
        v = round(v / self.step) * self.step
        v = max(self.lo, min(self.hi, v))
        if v != self.value:
            self.value = v
            self.update()
            self.changed.emit(v)

    def mousePressEvent(self, e):
        e.accept()
        self.drag = True
        self._set_from(e.position().x())

    def mouseMoveEvent(self, e):
        if self.drag:
            self._set_from(e.position().x())

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.drag = False
            self.committed.emit()

    def mouseDoubleClickEvent(self, e):
        self.value = self.default
        self.update()
        self.changed.emit(self.value)
        self.committed.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(ink(220))
        p.setFont(make_font(9.6, QFont.Weight.DemiBold))
        p.drawText(QRectF(2, 0, self.width() - 4, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   self.title)
        p.setPen(ink(160))
        p.setFont(make_font(9.2))
        p.drawText(QRectF(2, 0, self.width() - 4, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   self.fmt.format(self.value))
        tr = self.track()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink(45 + 15 * self._hover))
        p.drawRoundedRect(tr, 4, 4)
        t = clamp((self.value - self.lo) / ((self.hi - self.lo) or 1))
        fill = QRectF(tr.left(), tr.top(), tr.width() * t, tr.height())
        g = QLinearGradient(fill.topLeft(), fill.topRight())
        g.setColorAt(0, mix(T.accent, T.c[1], 0.4))
        g.setColorAt(1, T.accent)
        p.setBrush(g)
        p.drawRoundedRect(fill, 4, 4)
        kx = tr.left() + tr.width() * t
        kr = 8 + 1.5 * self._hover + (1.5 if self.drag else 0)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawEllipse(QPointF(kx, tr.center().y() + 1.5), kr, kr)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(kx, tr.center().y()), kr, kr)


QUICK_COLORS = ["#ffffff", "#000000", "#fde047", "#facc15", "#f97316", "#ef4444", "#ec4899",
                "#a855f7", "#3b82f6", "#22d3ee", "#22c55e"]


class ColorRow(QWidget):
    """Title + quick color dots + a custom color dot (opens the color picker)."""
    changed = Signal(str)

    def __init__(self, title, color, parent=None):
        super().__init__(parent)
        self.title = title
        self.color = QColor(color)
        self._hover_i = -1
        self.setFixedHeight(56)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def dots(self):
        n = len(QUICK_COLORS) + 1
        d = min(22.0, (self.width() - 4) / n - 4)
        out = []
        for i in range(n):
            out.append(QRectF(2 + i * (d + 4), 28, d, d))
        return out

    def _hit(self, pos):
        for i, r in enumerate(self.dots()):
            if r.adjusted(-2, -2, 2, 2).contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
        if i != self._hover_i:
            self._hover_i = i
            self.update()

    def leaveEvent(self, e):
        self._hover_i = -1
        self.update()

    def mousePressEvent(self, e):
        e.accept()
        i = self._hit(e.position())
        if i < 0:
            return
        if i < len(QUICK_COLORS):
            self.color = QColor(QUICK_COLORS[i])
        else:
            c = QColorDialog.getColor(self.color, self.window(), f"Pick a color: {self.title}",
                                      QColorDialog.ColorDialogOption.DontUseNativeDialog)
            if not c.isValid():
                return
            self.color = c
        self.update()
        self.changed.emit(self.color.name())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(ink(220))
        p.setFont(make_font(9.6, QFont.Weight.DemiBold))
        p.drawText(QRectF(2, 0, self.width() - 40, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   self.title)
        p.setPen(ink(150))
        p.setFont(make_font(8.8))
        p.drawText(QRectF(2, 0, self.width() - 4, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   self.color.name().upper())
        cur = self.color.name().lower()
        for i, r in enumerate(self.dots()):
            grow = 1.5 if i == self._hover_i else 0
            rr = r.adjusted(-grow, -grow, grow, grow)
            if i < len(QUICK_COLORS):
                c = QColor(QUICK_COLORS[i])
                p.setPen(QPen(ink(70), 1))
                p.setBrush(c)
                p.drawEllipse(rr)
                if QUICK_COLORS[i] == cur:
                    p.setPen(QPen(ink(255), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(rr.adjusted(-3, -3, 3, 3))
            else:
                # custom: conic-ish rainbow ring around the current color
                for k in range(12):
                    col = QColor.fromHsvF(k / 12, 0.85, 1.0)
                    p.setPen(QPen(col, 3))
                    p.drawArc(rr, int(k * 30 * 16), int(30 * 16))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self.color)
                p.drawEllipse(rr.adjusted(4, 4, -4, -4))
                if cur not in QUICK_COLORS:
                    p.setPen(QPen(ink(255), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(rr.adjusted(-3, -3, 3, 3))


class ThemeSwatch(QWidget):
    picked = Signal(str)

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.selected = False
        self._hover = 0.0
        self.setFixedSize(104, 82)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hover_anim = anim(self, b"hover", 180)

    hover = fprop("_hover")

    def enterEvent(self, e):
        run(self.hover_anim, self._hover, 1.0)

    def leaveEvent(self, e):
        run(self.hover_anim, self._hover, 0.0)

    def mousePressEvent(self, e):
        e.accept()
        self.picked.emit(self.theme["name"])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lift = 3 * self._hover
        r = QRectF(4, 4 - lift, self.width() - 8, 52)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        cols = self.theme["colors"]
        for i, c in enumerate(cols):
            g.setColorAt(i / (len(cols) - 1), QColor(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, 14, 14)
        p.setBrush(QColor(self.theme["accent"]))
        p.drawEllipse(QPointF(r.right() - 14, r.bottom() - 14), 6, 6)
        sample = QColor(self.theme.get("ink", "#ffffff"))
        pen = QPen(with_alpha(sample, 200), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(r.left() + 12, r.top() + 16), QPointF(r.left() + 44, r.top() + 16))
        pen.setColor(with_alpha(sample, 120))
        p.setPen(pen)
        p.drawLine(QPointF(r.left() + 12, r.top() + 26), QPointF(r.left() + 60, r.top() + 26))
        if self.selected:
            p.setPen(QPen(ink(255), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 17, 17)
        p.setPen(ink(235 if self.selected else 180))
        p.setFont(make_font(9, QFont.Weight.DemiBold if self.selected else QFont.Weight.Normal))
        p.drawText(QRectF(0, 62, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.theme["name"])


class Avatar(QWidget):
    def __init__(self, images, size=56, parent=None):
        super().__init__(parent)
        self.images = images
        self.url = ""
        self.letter = "?"
        self.color = QColor("#888")
        self.setFixedSize(size, size)

    def set_user(self, name, color, url=""):
        self.letter = (name[:1] or "?").upper()
        self.color = QColor(color)
        self.url = url
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pm = self.images.get(self.url) if self.url else None
        path = QPainterPath()
        path.addEllipse(r)
        if pm:
            p.setClipPath(path)
            p.drawPixmap(r, pm, QRectF(pm.rect()))
            p.setClipping(False)
        else:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, self.color)
            g.setColorAt(1, self.color.darker(140))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(r)
            p.setPen(QColor("#ffffff"))
            p.setFont(make_font(self.height() * 0.32, QFont.Weight.Bold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.letter)
        p.setPen(QPen(white(140), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(r)


class WinButton(QWidget):
    clicked = Signal()

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._hover = 0.0
        self.setFixedSize(44, 34)
        self.hover_anim = anim(self, b"hover", 150)

    hover = fprop("_hover")

    def enterEvent(self, e):
        run(self.hover_anim, self._hover, 1.0)

    def leaveEvent(self, e):
        run(self.hover_anim, self._hover, 0.0)

    def mousePressEvent(self, e):
        e.accept()

    def mouseDoubleClickEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._hover > 0.01:
            bg = QColor(232, 17, 35, int(210 * self._hover)) if self.kind == "close" else ink(30 * self._hover)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 9, 9)
        col = mix(ink(210), QColor("#ffffff"), self._hover) if self.kind == "close" else ink(210 + 45 * self._hover)
        pen = QPen(col, 1.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = QPointF(self.width() / 2, self.height() / 2)
        s = 5.0
        if self.kind == "min":
            p.drawLine(QPointF(c.x() - s, c.y()), QPointF(c.x() + s, c.y()))
        elif self.kind == "max":
            if self.window().isMaximized():
                p.drawRoundedRect(QRectF(c.x() - s, c.y() - s + 2.5, 2 * s - 2.5, 2 * s - 2.5), 1.5, 1.5)
                path = QPainterPath()
                path.moveTo(c.x() - s + 2.5, c.y() - s + 0.5)
                path.lineTo(c.x() + s - 0.5, c.y() - s + 0.5)
                path.lineTo(c.x() + s - 0.5, c.y() + s - 2.5)
                p.drawPath(path)
            else:
                p.drawRoundedRect(QRectF(c.x() - s, c.y() - s, 2 * s, 2 * s), 1.8, 1.8)
        else:
            p.drawLine(QPointF(c.x() - s, c.y() - s), QPointF(c.x() + s, c.y() + s))
            p.drawLine(QPointF(c.x() - s, c.y() + s), QPointF(c.x() + s, c.y() - s))


class LogoMark(QWidget):
    def __init__(self, size, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, e):
        p = QPainter(self)
        draw_logo(p, QRectF(self.rect()).adjusted(1, 1, -1, -1))


class Divider(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QPen(ink(50), 1))
        p.drawLine(0, 6, self.width(), 6)


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.fx = QGraphicsOpacityEffect(self)
        self.fx.setOpacity(0.0)
        self.setGraphicsEffect(self.fx)
        self.group = None
        self.setWordWrap(False)
        self.hide()

    def show_message(self, text, ms=2600):
        if self.group:
            self.group.stop()
        self.setStyleSheet(
            "QLabel { background: rgba(14, 12, 28, 215); color: white; padding: 12px 22px;"
            f" border-radius: 20px; font-family: '{FONT}'; font-size: 10.5pt; }}")
        self.setText(text)
        self.adjustSize()
        par = self.parentWidget()
        self.move((par.width() - self.width()) // 2, par.height() - self.height() - 30)
        self.show()
        self.raise_()
        fade_in = QPropertyAnimation(self.fx, b"opacity")
        fade_in.setDuration(220)
        fade_in.setStartValue(self.fx.opacity())
        fade_in.setEndValue(1.0)
        fade_out = QPropertyAnimation(self.fx, b"opacity")
        fade_out.setDuration(420)
        fade_out.setStartValue(1.0)
        fade_out.setEndValue(0.0)
        self.group = QSequentialAnimationGroup(self)
        self.group.addAnimation(fade_in)
        self.group.addPause(ms)
        self.group.addAnimation(fade_out)
        self.group.finished.connect(self.hide)
        self.group.start()


class TitleBar(QWidget):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 4, 6, 0)
        lay.setSpacing(8)
        lay.addWidget(LogoMark(18))
        lay.addWidget(Label(APP, 9.5, QFont.Weight.DemiBold, 220))
        lay.addStretch()
        self.avatar = Avatar(win.images, 24)
        self.avatar.hide()
        lay.addWidget(self.avatar)
        self.account = Label("", 9, QFont.Weight.Normal, 170)
        lay.addWidget(self.account)
        lay.addSpacing(10)
        for kind, slot in (("min", win.showMinimized), ("max", self.toggle_max), ("close", win.close)):
            b = WinButton(kind)
            b.clicked.connect(slot)
            lay.addWidget(b)

    def toggle_max(self):
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        self.toggle_max()


class Overlay(QWidget):
    """Dimmed layer with a card that fades and slides in. side=True: drawer from the right."""

    def __init__(self, win, card_w, card_h, side=False):
        super().__init__(win)
        self.win = win
        self.card_w, self.card_h, self.side = card_w, card_h, side
        self._t = 0.0
        self.card = GlassCard(self, 24, solid=True)
        self.t_anim = anim(self, b"t", 340, QEasingCurve.Type.OutCubic)
        self.t_anim.finished.connect(self._anim_done)
        self.hide()

    def get_t(self):
        return self._t

    def set_t(self, v):
        self._t = v
        self.relayout()
        self.update()

    t = Property(float, get_t, set_t)

    def relayout(self):
        self.setGeometry(0, 0, self.win.width(), self.win.height())
        W, H = self.width(), self.height()
        if self.side:
            ch = H - 60
            x = W - self.card_w - 16 + (1 - self._t) * 60
            self.card.setGeometry(int(x), 46, self.card_w, ch)
        else:
            cw = min(self.card_w, W - 60)
            ch = min(self.card_h, H - 80)
            x = (W - cw) / 2
            y = (H - ch) / 2 + 20 + (1 - self._t) * 26
            self.card.setGeometry(int(x), int(y), int(cw), int(ch))
        fx = self.card.graphicsEffect()
        if fx:
            fx.setOpacity(self._t)

    def open(self):
        fx = QGraphicsOpacityEffect(self.card)
        fx.setOpacity(self._t)
        self.card.setGraphicsEffect(fx)
        self.show()
        self.raise_()
        self.win.titlebar.raise_()
        self.setFocus()
        self.t_anim.setDuration(340)
        run(self.t_anim, self._t, 1.0)

    def close_overlay(self):
        if not self.isVisible():
            return
        fx = QGraphicsOpacityEffect(self.card)
        fx.setOpacity(self._t)
        self.card.setGraphicsEffect(fx)
        self.t_anim.setDuration(220)
        run(self.t_anim, self._t, 0.0)

    def _anim_done(self):
        self.card.setGraphicsEffect(None)
        if self._t < 0.01:
            self.hide()
            self.on_closed()

    def on_closed(self):
        pass

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, int(lerp(120, 70, lu()) * self._t)))

    def mousePressEvent(self, e):
        if not self.card.geometry().contains(e.position().toPoint()):
            self.close_overlay()
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_overlay()


def card_header(title, close_cb, sub=""):
    row = QHBoxLayout()
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(Label(title, 16, QFont.Weight.Bold))
    if sub:
        col.addWidget(Label(sub, 9.5, QFont.Weight.Normal, 165))
    row.addLayout(col)
    row.addStretch()
    x = IconButton(ICON["close"], "Close", 34)
    x.clicked.connect(close_cb)
    row.addWidget(x, 0, Qt.AlignmentFlag.AlignTop)
    return row


class GoogleButton(_Hover):
    """White 'Sign in with Google' button with the four-colour G."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(52)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5 - 2 * self._hover, -1.5, -1.5 - 2 * self._hover)
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.setBrush(mix(QColor("#ffffff"), QColor("#f1f3f4"), self._hover))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        f = make_font(11, QFont.Weight.DemiBold)
        label = "Sign in with Google"
        tw = QFontMetricsF(f).horizontalAdvance(label)
        x = r.center().x() - (tw + 34) / 2
        draw_google_g(p, QRectF(x, r.center().y() - 11, 22, 22))
        p.setFont(f)
        p.setPen(QColor("#1f1f1f"))
        p.drawText(QRectF(x + 34, r.top(), tw + 4, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
