"""
Thumbnail Studio - make YouTube, Shorts and stream thumbnails that get clicked.

Free to use. You sign in with Google to use the app.

Install:  python -m pip install PySide6
Run:      python thumbnailstudio.py
"""
import json
import math
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QUrl, Property, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import (QColor, QPainter, QLinearGradient, QRadialGradient, QPen, QFont, QIcon, QGuiApplication,
                           QDesktopServices, QPalette, QShortcut, QKeySequence, QPainterPath, QImage, QFontMetricsF)
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLineEdit, QScrollArea,
                               QStackedLayout, QGraphicsOpacityEffect, QFileDialog)

import doc as D
from auth import GoogleAuth
from editor import EditorPage, EmojiOverlay, ShapeOverlay, RenameOverlay
from ui import (APP, APP_ID, VERSION, ICON, THEMES, T, Net, Images, GlassCard, Label, PillButton, IconButton,
                Segmented, Switch, ThemeSwatch, Avatar, LogoMark, Divider, Toast, TitleBar, Overlay, GoogleButton,
                _Hover, card_header, section, load_config, save_config, theme_by_name, edit_style, scroll_style,
                ink, white, with_alpha, mix, lu, lerp, clamp, make_font, icon_font, anim, run)


# ================================================================= sign-in gate
class GatePage(QWidget):
    """Required sign-in with Google before the app can be used."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.card = GlassCard(radius=30)
        self.card.setFixedWidth(520)
        row.addWidget(self.card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(40, 36, 40, 30)
        lay.setSpacing(12)
        lay.addWidget(LogoMark(76), 0, Qt.AlignmentFlag.AlignHCenter)
        t = Label(f"Welcome to {APP}", 21, QFont.Weight.Bold)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setWordWrap(True)
        lay.addWidget(t)
        s = Label("Make thumbnails people actually click: bold text, cut-out photos, emoji and a preview of how it "
                  "looks in the feed. Sign in with Google to continue.", 10.5, QFont.Weight.Normal, 195)
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s.setWordWrap(True)
        lay.addWidget(s)
        lay.addSpacing(10)
        self.gbtn = GoogleButton()
        self.gbtn.clicked.connect(win.google_sign_in)
        lay.addWidget(self.gbtn)
        self.status = Label("", 10, QFont.Weight.Normal, 215)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.retry = PillButton("Open the Google page again", False, 0, 40, size=9.5)
        self.retry.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.win.gauth.auth_url)))
        lay.addWidget(self.retry)

        self.setup = QWidget()
        sl = QVBoxLayout(self.setup)
        sl.setContentsMargins(0, 6, 0, 0)
        sl.setSpacing(8)
        sl.addWidget(Divider())
        h = Label(f"One-time setup: connect {APP} to Google", 11, QFont.Weight.Bold)
        h.setWordWrap(True)
        sl.addWidget(h)
        st = Label("1. Open Google Cloud Console, create a project and set up the OAuth consent screen "
                   f"(External, app name {APP}, then Publish app).\n"
                   "2. Credentials > Create credentials > OAuth client ID > Application type: Desktop app.\n"
                   "3. Copy the Client ID and Client secret into the fields below.", 9.5, QFont.Weight.Normal, 210)
        st.setWordWrap(True)
        sl.addWidget(st)
        ob = PillButton("Open Google Cloud Console", False, 250, 38, size=9.5, glyph=ICON["link"])
        ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://console.cloud.google.com/apis/credentials")))
        sl.addWidget(ob)
        self.cid = QLineEdit()
        self.cid.setFixedHeight(42)
        self.cid.setPlaceholderText("Client ID (ends with .apps.googleusercontent.com)")
        win.register_edit(self.cid)
        self.secret = QLineEdit()
        self.secret.setFixedHeight(42)
        self.secret.setPlaceholderText("Client secret")
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        win.register_edit(self.secret)
        sl.addWidget(self.cid)
        sl.addWidget(self.secret)
        save = PillButton("Save and sign in", True, 0, 44)
        save.clicked.connect(self._save)
        sl.addWidget(save)
        lay.addWidget(self.setup)
        self.change = PillButton("Use a different Google app", False, 220, 32, size=8.8)
        self.change.clicked.connect(lambda: self.show_setup(True))
        lay.addWidget(self.change, 0, Qt.AlignmentFlag.AlignHCenter)
        foot = Label(f"Google only shares your name, email and profile picture with {APP}. "
                     "Your thumbnails stay on your computer.", 8.8, QFont.Weight.Normal, 140)
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.setWordWrap(True)
        lay.addWidget(foot)

    def sync(self):
        cfg = self.win.cfg
        has_ids = bool(cfg.get("google_client_id") and cfg.get("google_client_secret"))
        self.status.setText("")
        self.retry.hide()
        self.show_setup(not has_ids)

    def show_setup(self, on):
        self.setup.setVisible(on)
        self.gbtn.setVisible(not on)
        self.change.setVisible(not on)
        if on:
            self.cid.setText(self.win.cfg.get("google_client_id", ""))
            self.secret.setText(self.win.cfg.get("google_client_secret", ""))

    def _save(self):
        cid, secret = self.cid.text().strip(), self.secret.text().strip()
        if not cid.endswith(".apps.googleusercontent.com") or len(secret) < 10:
            self.status.setText("Paste both values from your Desktop app OAuth client.")
            return
        self.win.cfg["google_client_id"], self.win.cfg["google_client_secret"] = cid, secret
        save_config(self.win.cfg)
        self.show_setup(False)
        self.win.google_sign_in()

    def set_busy(self, text):
        self.status.setText(text)
        self.retry.setVisible("browser" in text)

    def show_error(self, text):
        self.status.setText(text)
        self.retry.hide()


# ================================================================= home
class SizeCard(_Hover):
    def __init__(self, title, sub, w, h):
        super().__init__()
        self.title, self.sub, self.w, self.h = title, sub, w, h
        self.selected = False
        self.setFixedSize(178, 132)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = lu()
        r = QRectF(self.rect()).adjusted(3, 3 - 2 * self._hover, -3, -3 - 2 * self._hover)
        p.setPen(QPen(ink(255) if self.selected else white(lerp(60, 200, light)), 2.2 if self.selected else 1))
        p.setBrush(white(lerp(22, 140, light) + lerp(20, 60, light) * self._hover))
        p.drawRoundedRect(r, 20, 20)
        k = min(110 / self.w, 62 / self.h)
        fr = QRectF(r.center().x() - self.w * k / 2, r.top() + 14 + (62 - self.h * k) / 2, self.w * k, self.h * k)
        g = QLinearGradient(fr.topLeft(), fr.bottomRight())
        g.setColorAt(0, T.accent)
        g.setColorAt(1, mix(T.accent, T.c[1], 0.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(fr, 6, 6)
        p.setPen(ink(245))
        p.setFont(make_font(10.2, QFont.Weight.Bold))
        p.drawText(QRectF(r.left(), r.bottom() - 46, r.width(), 22), Qt.AlignmentFlag.AlignCenter, self.title)
        p.setPen(ink(150))
        p.setFont(make_font(8.6))
        p.drawText(QRectF(r.left(), r.bottom() - 26, r.width(), 18), Qt.AlignmentFlag.AlignCenter, self.sub)


class PreviewCard(_Hover):
    """Card with a rendered image on top and a title (templates + recent projects)."""

    def __init__(self, title, sub="", w=250):
        super().__init__()
        self.title, self.sub = title, sub
        self.img = None
        self.setFixedSize(w, int(w * 9 / 16) + 58)

    def set_image(self, img):
        self.img = img
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        light = lu()
        lift = 3 * self._hover
        r = QRectF(self.rect()).adjusted(3, 3 - lift, -3, -3 - lift)
        p.setPen(QPen(white(lerp(60, 200, light) + 60 * self._hover), 1))
        p.setBrush(white(lerp(22, 140, light) + lerp(16, 50, light) * self._hover))
        p.drawRoundedRect(r, 20, 20)
        ir = QRectF(r.left() + 8, r.top() + 8, r.width() - 16, (r.width() - 16) * 9 / 16)
        path = QPainterPath()
        path.addRoundedRect(ir, 13, 13)
        p.save()
        p.setClipPath(path)
        p.fillRect(ir, QColor(0, 0, 0, 60))
        if self.img is not None and not self.img.isNull():
            k = max(ir.width() / self.img.width(), ir.height() / self.img.height())
            sw, sh = self.img.width() * k, self.img.height() * k
            p.drawImage(QRectF(ir.center().x() - sw / 2, ir.center().y() - sh / 2, sw, sh), self.img)
        p.restore()
        p.setPen(ink(245))
        p.setFont(make_font(10.2, QFont.Weight.DemiBold))
        p.drawText(QRectF(r.left() + 14, ir.bottom() + 6, r.width() - 28, 22),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   p.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, int(r.width() - 28)))
        if self.sub:
            p.setPen(ink(145))
            p.setFont(make_font(8.6))
            p.drawText(QRectF(r.left() + 14, ir.bottom() + 26, r.width() - 28, 18),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(self.sub, Qt.TextElideMode.ElideMiddle, int(r.width() - 28)))


class HomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.size_i = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(self.scroll)
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(26, 10, 26, 26)
        lay.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(LogoMark(64))
        col = QVBoxLayout()
        col.setSpacing(2)
        self.hello = Label("Make a thumbnail that gets clicked", 24, QFont.Weight.Bold)
        col.addWidget(self.hello)
        col.addWidget(Label("Pick a size and a template, drop in your photo, and export a ready-to-upload image.",
                            10.5, QFont.Weight.Normal, 185))
        head.addLayout(col, 1)
        openb = PillButton("Open project", False, 160, 44, size=9.8, glyph=ICON["open"])
        openb.clicked.connect(win.open_project_dialog)
        head.addWidget(openb, 0, Qt.AlignmentFlag.AlignVCenter)
        gear = IconButton(ICON["settings"], "Settings", 44)
        gear.clicked.connect(lambda: win.settings.open())
        head.addWidget(gear, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(head)
        lay.addSpacing(8)

        lay.addWidget(section("1. CANVAS SIZE"))
        srow = QHBoxLayout()
        srow.setSpacing(10)
        self.size_cards = []
        for i, (title, sub, w, h) in enumerate(D.SIZES):
            c = SizeCard(title, sub, w, h)
            c.clicked.connect(lambda i=i: self.pick_size(i))
            srow.addWidget(c)
            self.size_cards.append(c)
        srow.addStretch()
        lay.addLayout(srow)
        lay.addSpacing(8)

        lay.addWidget(section("2. START FROM A TEMPLATE"))
        self.tgrid = QGridLayout()
        self.tgrid.setSpacing(10)
        self.templates = []
        for i, name in enumerate(D.template_names()):
            c = PreviewCard(name, "Empty canvas with a title" if name == "Blank" else "Template")
            c.clicked.connect(lambda n=name: self.start(n))
            self.templates.append(c)
        lay.addLayout(self.tgrid)
        lay.addSpacing(8)

        self.recent_title = section("RECENT PROJECTS")
        lay.addWidget(self.recent_title)
        self.rgrid = QGridLayout()
        self.rgrid.setSpacing(10)
        lay.addLayout(self.rgrid)
        lay.addStretch()
        self.scroll.setWidget(body)
        self.recent_cards = []
        self.cols = 0
        self.pick_size(0)

    def pick_size(self, i):
        self.size_i = i
        for k, c in enumerate(self.size_cards):
            c.selected = k == i
            c.update()
        QTimer.singleShot(10, self.render_templates)

    def render_templates(self):
        _, _, w, h = D.SIZES[self.size_i]
        cache = D.SpriteCache()
        for c in self.templates:
            d = D.make_template(c.title, w, h)
            c.set_image(D.render_image(d, cache, 480 / max(w, h)))

    def start(self, template):
        _, _, w, h = D.SIZES[self.size_i]
        self.win.open_editor(D.make_template(template, w, h), "Untitled")

    def sync(self):
        g = self.win.cfg.get("google") or {}
        first = g.get("given_name") or (g.get("name") or "").split(" ")[0]
        self.hello.setText(f"Hi {first}, make a thumbnail that gets clicked" if first
                           else "Make a thumbnail that gets clicked")
        for c in self.recent_cards:
            c.deleteLater()
        self.recent_cards = []
        paths = [p for p in self.win.cfg.get("recent", []) if Path(p).exists()][:8]
        for path in paths:
            img, name = D.read_preview(path)
            c = PreviewCard(name or Path(path).stem, str(Path(path).parent))
            c.set_image(img)
            c.clicked.connect(lambda p=path: self.win.open_project(p))
            self.recent_cards.append(c)
        self.recent_title.setVisible(bool(paths))
        self.cols = 0
        self.relayout()

    def relayout(self):
        cols = max(1, (self.width() - 52) // 262)
        if cols == self.cols:
            return
        self.cols = cols
        for grid, cards in ((self.tgrid, self.templates), (self.rgrid, self.recent_cards)):
            for c in cards:
                grid.removeWidget(c)
            for i, c in enumerate(cards):
                grid.addWidget(c, i // cols, i % cols, Qt.AlignmentFlag.AlignLeft)
            grid.setColumnStretch(cols, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()


# ================================================================= overlays
class SettingsOverlay(Overlay):
    def __init__(self, win):
        super().__init__(win, 420, 0, side=True)
        outer = QVBoxLayout(self.card)
        outer.setContentsMargins(24, 22, 14, 18)
        outer.setSpacing(14)
        outer.addLayout(card_header("Settings", self.close_overlay, "Saved automatically"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        self.scroll = scroll
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 10, 0)
        lay.setSpacing(12)
        lay.addWidget(section("APP THEME"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self.swatches = []
        for i, th in enumerate(THEMES):
            sw = ThemeSwatch(th)
            sw.picked.connect(win.set_theme)
            grid.addWidget(sw, i // 3, i % 3)
            self.swatches.append(sw)
        lay.addLayout(grid)
        lay.addSpacing(6)
        lay.addWidget(section("EDITOR"))
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(Label("Snap to guides", 10.5, QFont.Weight.DemiBold))
        s = Label("Center lines, thirds and canvas edges. Hold Alt while dragging to turn it off.", 9,
                  QFont.Weight.Normal, 150)
        s.setWordWrap(True)
        col.addWidget(s)
        row.addLayout(col, 1)
        self.sw_snap = Switch(bool(win.cfg.get("snap", True)))
        self.sw_snap.toggled.connect(lambda on: (win.cfg.__setitem__("snap", on), save_config(win.cfg)))
        row.addWidget(self.sw_snap)
        lay.addLayout(row)
        keys = Label("Shortcuts: Ctrl+Z undo, Ctrl+Y redo, Ctrl+D duplicate, Del delete, arrows nudge "
                     "(Shift = 10 px), Ctrl+C / Ctrl+V copy and paste, Ctrl+V also pastes images, "
                     "Ctrl+S save, Ctrl+E export, Shift while rotating snaps to 15°.", 9, QFont.Weight.Normal, 160)
        keys.setWordWrap(True)
        lay.addWidget(keys)
        lay.addSpacing(6)
        lay.addWidget(section("GOOGLE ACCOUNT"))
        grow = QHBoxLayout()
        grow.setSpacing(12)
        self.g_avatar = Avatar(win.images, 44)
        grow.addWidget(self.g_avatar)
        gcol = QVBoxLayout()
        gcol.setSpacing(0)
        self.g_name = Label("", 11, QFont.Weight.DemiBold)
        self.g_mail = Label("", 9, QFont.Weight.Normal, 160)
        gcol.addWidget(self.g_name)
        gcol.addWidget(self.g_mail)
        grow.addLayout(gcol, 1)
        gout = PillButton("Sign out", False, 100, 38, size=9.5)
        gout.clicked.connect(win.google_sign_out)
        grow.addWidget(gout)
        lay.addLayout(grow)
        lay.addSpacing(8)
        foot = Label(f"{APP} {VERSION} - free to use. Projects are saved as .thumb files on your computer.",
                     8.5, QFont.Weight.Normal, 130)
        foot.setWordWrap(True)
        lay.addWidget(foot)
        lay.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def open(self):
        cfg = self.win.cfg
        for sw in self.swatches:
            sw.selected = sw.theme["name"] == cfg["theme"]
            sw.update()
        g = cfg.get("google") or {}
        self.g_name.setText(g.get("name", "") or "Google account")
        self.g_mail.setText(g.get("email", ""))
        self.g_avatar.set_user(g.get("name", "?") or "?", T.accent, g.get("picture", ""))
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }" + scroll_style(T.ink))
        super().open()


class ExportOverlay(Overlay):
    def __init__(self, win):
        super().__init__(win, 640, 600)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(28, 22, 28, 24)
        lay.setSpacing(12)
        lay.addLayout(card_header("Export thumbnail", self.close_overlay, "Ready to upload"))
        self.preview = PreviewImage()
        lay.addWidget(self.preview, 1)
        lay.addWidget(section("FORMAT"))
        self.fmt = Segmented(["JPG (recommended)", "PNG"], height=40)
        self.fmt.changed.connect(lambda i: self.refresh())
        lay.addWidget(self.fmt)
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(Label("Keep it under 2 MB", 10.5, QFont.Weight.DemiBold))
        s = Label("YouTube does not accept thumbnails over 2 MB. JPG quality is lowered just enough.", 9,
                  QFont.Weight.Normal, 150)
        s.setWordWrap(True)
        col.addWidget(s)
        row.addLayout(col, 1)
        self.limit = Switch(True)
        self.limit.toggled.connect(lambda on: self.refresh())
        row.addWidget(self.limit)
        lay.addLayout(row)
        self.info = Label("", 9.8, QFont.Weight.Normal, 200)
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        btns = QHBoxLayout()
        copy = PillButton("Copy to clipboard", False, 0, 46, glyph=ICON["copy"])
        copy.clicked.connect(self.copy)
        save = PillButton("Save image", True, 0, 46, glyph=ICON["download"])
        save.clicked.connect(self.save)
        btns.addWidget(copy)
        btns.addWidget(save)
        lay.addLayout(btns)
        self.data = b""
        self.img = None

    def open(self):
        ed = self.win.editor
        self.img = D.render_image(ed.doc, ed.cache)
        self.preview.set_image(self.img)
        self.refresh()
        super().open()

    def encode(self):
        if self.fmt.index == 1:
            return D.image_bytes(self.img, "PNG"), "PNG", 100
        rgb = self.img.convertToFormat(QImage.Format.Format_RGB32)
        best, q = D.image_bytes(rgb, "JPG", 95), 95
        if self.limit.on and len(best) > 2_000_000:
            lo, hi = 40, 94
            best, q = D.image_bytes(rgb, "JPG", lo), lo
            while lo <= hi:
                mid = (lo + hi) // 2
                data = D.image_bytes(rgb, "JPG", mid)
                if len(data) <= 2_000_000:
                    best, q, lo = data, mid, mid + 1
                else:
                    hi = mid - 1
        return best, "JPG", q

    def refresh(self):
        self.data, kind, q = self.encode()
        mb = len(self.data) / 1_000_000
        ed = self.win.editor
        size = f"{ed.doc['w']} x {ed.doc['h']} px"
        if kind == "PNG" and len(self.data) > 2_000_000 and self.limit.on:
            self.info.setText(f"{size}, PNG, {mb:.2f} MB. That is over YouTube's 2 MB limit: pick JPG for upload.")
        else:
            self.info.setText(f"{size}, {kind}" + (f" quality {q}" if kind == "JPG" else "") + f", {mb:.2f} MB")

    def save(self):
        ed = self.win.editor
        ext = "png" if self.fmt.index == 1 else "jpg"
        folder = Path(self.win.cfg.get("export_dir") or (Path.home() / "Pictures"))
        safe = "".join(c for c in ed.project_name() if c not in '\\/:*?"<>|').strip() or "thumbnail"
        path, _ = QFileDialog.getSaveFileName(self.win, "Save thumbnail", str(folder / f"{safe}.{ext}"),
                                              "PNG image (*.png)" if ext == "png" else "JPG image (*.jpg)")
        if not path:
            return
        try:
            Path(path).write_bytes(self.data)
        except OSError as e:
            self.win.toast(f"Could not save: {e}")
            return
        self.win.cfg["export_dir"] = str(Path(path).parent)
        save_config(self.win.cfg)
        self.close_overlay()
        self.win.toast(f"Saved {Path(path).name}")

    def copy(self):
        QGuiApplication.clipboard().setImage(self.img.convertToFormat(QImage.Format.Format_RGB32))
        self.close_overlay()
        self.win.toast("Thumbnail copied. Paste it anywhere with Ctrl+V.")


class PreviewImage(QWidget):
    def __init__(self):
        super().__init__()
        self.img = None
        self.setMinimumHeight(160)

    def set_image(self, img):
        self.img = img
        self.update()

    def paintEvent(self, e):
        if self.img is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        k = min(self.width() / self.img.width(), self.height() / self.img.height())
        w, h = self.img.width() * k, self.img.height() * k
        r = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.setClipPath(path)
        p.drawImage(r, self.img)


def fake_thumb(seed, w=320, h=180):
    """Neutral 'other video' thumbnails for the feed preview."""
    import random
    rng = random.Random(seed)
    img = QImage(w, h, D.FMT)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    hue = rng.random()
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor.fromHsvF(hue, 0.55, 0.85))
    g.setColorAt(1, QColor.fromHsvF((hue + 0.15) % 1, 0.7, 0.45))
    p.fillRect(img.rect(), g)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 70))
    p.drawEllipse(QRectF(w * rng.uniform(0.55, 0.7), h * 0.25, h * 0.5, h * 0.5))
    p.drawRoundedRect(QRectF(w * 0.52, h * 0.7, w * 0.4, h * 0.4), 30, 30)
    p.setBrush(QColor(255, 255, 255, 200))
    p.drawRoundedRect(QRectF(w * 0.07, h * 0.28, w * rng.uniform(0.3, 0.42), h * 0.13), 4, 4)
    p.drawRoundedRect(QRectF(w * 0.07, h * 0.47, w * rng.uniform(0.2, 0.34), h * 0.13), 4, 4)
    p.end()
    return img


class FeedView(QWidget):
    """How the thumbnail looks in a video feed: big card, sidebar row and a phone-size card."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.img = None
        self.dark = True
        self.others = [fake_thumb(i) for i in (3, 8, 21, 34)]
        self.setMinimumHeight(380)

    def paintEvent(self, e):
        if self.img is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        bgc = QColor("#0f0f0f") if self.dark else QColor("#ffffff")
        fg = QColor("#f1f1f1") if self.dark else QColor("#0f0f0f")
        sub = QColor("#aaaaaa") if self.dark else QColor("#606060")
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        p.setClipPath(path)
        p.fillRect(r, bgc)
        cfg = self.win.cfg
        title = cfg.get("feed_title") or "Your video title"
        channel = cfg.get("feed_channel") or "Your Channel"
        portrait = self.img.height() > self.img.width()

        def thumb(rect, img, duration="12:34"):
            pp = QPainterPath()
            pp.addRoundedRect(rect, 10 if rect.width() > 200 else 6, 10 if rect.width() > 200 else 6)
            p.save()
            p.setClipPath(pp)
            p.fillRect(rect, QColor("#000000"))
            k = max(rect.width() / img.width(), rect.height() / img.height()) if not portrait or img is not self.img \
                else min(rect.width() / img.width(), rect.height() / img.height())
            w, h = img.width() * k, img.height() * k
            p.drawImage(QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h), img)
            p.restore()
            if duration:
                f = make_font(7.5 if rect.width() < 200 else 8.5, QFont.Weight.DemiBold)
                tw = QFontMetricsF(f).horizontalAdvance(duration) + 8
                br = QRectF(rect.right() - tw - 5, rect.bottom() - 20, tw, 16)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 200))
                p.drawRoundedRect(br, 4, 4)
                p.setPen(QColor("#ffffff"))
                p.setFont(f)
                p.drawText(br, Qt.AlignmentFlag.AlignCenter, duration)

        def text_block(x, y, w, t, size, lines=2):
            f = make_font(size, QFont.Weight.DemiBold)
            p.setFont(f)
            p.setPen(fg)
            fm = QFontMetricsF(f)
            words, out, cur = t.split(), [], ""
            for wd in words:
                test = (cur + " " + wd).strip()
                if fm.horizontalAdvance(test) > w and cur:
                    out.append(cur)
                    cur = wd
                else:
                    cur = test
            out.append(cur)
            out = out[:lines]
            for i, line in enumerate(out):
                p.drawText(QPointF(x, y + fm.ascent() + i * fm.height()),
                           fm.elidedText(line, Qt.TextElideMode.ElideRight, w) if i == lines - 1 else line)
            return y + len(out) * fm.height()

        pad = 22
        # big home card
        cw = min(420, (r.width() - pad * 3) * 0.55)
        ch = cw * 9 / 16
        x, y = pad, pad + 22
        p.setPen(sub)
        p.setFont(make_font(8.5, QFont.Weight.Bold))
        p.drawText(QPointF(x, pad + 8), "HOME FEED")
        thumb(QRectF(x, y, cw, ch), self.img)
        ay = y + ch + 12
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.win.titlebar.avatar.color if False else T.accent)
        p.drawEllipse(QRectF(x, ay, 36, 36))
        p.setPen(QColor("#ffffff"))
        p.setFont(make_font(11, QFont.Weight.Bold))
        p.drawText(QRectF(x, ay, 36, 36), Qt.AlignmentFlag.AlignCenter, channel[:1].upper())
        ny = text_block(x + 48, ay - 2, cw - 52, title, 11)
        p.setPen(sub)
        p.setFont(make_font(9))
        p.drawText(QPointF(x + 48, ny + 14), f"{channel}  ·  128K views  ·  2 days ago")
        # sidebar column
        sx = x + cw + pad
        sw = r.width() - sx - pad
        p.setPen(sub)
        p.setFont(make_font(8.5, QFont.Weight.Bold))
        p.drawText(QPointF(sx, pad + 8), "UP NEXT")
        tw, th = 168, 94
        rows = [(self.others[0], "Ranking every strategy from worst to best", "Other Channel"),
                (self.img, title, channel),
                (self.others[1], "Nobody expected this to happen live", "Someone Else"),
                (self.others[2], "The 10 minute guide you actually need", "Another Creator")]
        yy = y
        for img, t, c in rows:
            if yy + th > r.height() - 12:
                break
            mine = img is self.img
            if mine:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(with_alpha(T.accent, 60))
                p.drawRoundedRect(QRectF(sx - 8, yy - 6, sw + 16, th + 12), 12, 12)
            thumb(QRectF(sx, yy, tw, th), img, "8:02" if not mine else "12:34")
            ty = text_block(sx + tw + 10, yy, sw - tw - 12, t, 9.6)
            p.setPen(sub)
            p.setFont(make_font(8.3))
            p.drawText(QPointF(sx + tw + 10, ty + 12), c)
            p.drawText(QPointF(sx + tw + 10, ty + 28), "54K views")
            yy += th + 16


class PreviewOverlay(Overlay):
    def __init__(self, win):
        super().__init__(win, 1060, 720)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.addLayout(card_header("Feed preview", self.close_overlay,
                                  "Most people see your thumbnail small. Check that it still reads."))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.title = QLineEdit()
        self.title.setFixedHeight(42)
        self.title.setPlaceholderText("Video title")
        self.title.textChanged.connect(self._fields)
        win.register_edit(self.title)
        self.channel = QLineEdit()
        self.channel.setFixedHeight(42)
        self.channel.setFixedWidth(220)
        self.channel.setPlaceholderText("Channel name")
        self.channel.textChanged.connect(self._fields)
        win.register_edit(self.channel)
        self.mode = Segmented(["Dark", "Light"], height=42)
        self.mode.setFixedWidth(180)
        self.mode.changed.connect(self._mode)
        row.addWidget(self.title, 1)
        row.addWidget(self.channel)
        row.addWidget(self.mode)
        lay.addLayout(row)
        self.feed = FeedView(win)
        lay.addWidget(self.feed, 1)
        self.checks = Label("", 10, QFont.Weight.Normal, 220)
        self.checks.setWordWrap(True)
        lay.addWidget(self.checks)

    def _fields(self):
        self.win.cfg["feed_title"] = self.title.text()
        self.win.cfg["feed_channel"] = self.channel.text()
        save_config(self.win.cfg)
        self.feed.update()

    def _mode(self, i):
        self.feed.dark = i == 0
        self.feed.update()

    def open(self):
        ed = self.win.editor
        self.feed.img = D.render_image(ed.doc, ed.cache)
        self.title.blockSignals(True)
        self.channel.blockSignals(True)
        self.title.setText(self.win.cfg.get("feed_title", ""))
        self.channel.setText(self.win.cfg.get("feed_channel", ""))
        self.title.blockSignals(False)
        self.channel.blockSignals(False)
        warn = D.readability(ed.doc, ed.cache)
        if warn:
            names = ", ".join('"' + (l.get("text") or "").replace("\n", " ")[:24] + '"' for l, _ in warn[:3])
            self.checks.setText(f"Small text: {names} is under 8 px tall in the sidebar size. Make it bigger or "
                                "shorter so people can read it while scrolling.")
        else:
            self.checks.setText("Looks good: all text is still readable at the small sidebar size.")
        super().open()


class ConfirmOverlay(Overlay):
    """Generic three-button question (used for unsaved changes)."""

    def __init__(self, win):
        super().__init__(win, 480, 270)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(28, 22, 28, 24)
        lay.setSpacing(12)
        self.header_row = QHBoxLayout()
        self.title = Label("", 16, QFont.Weight.Bold)
        lay.addWidget(self.title)
        self.text = Label("", 10.5, QFont.Weight.Normal, 200)
        self.text.setWordWrap(True)
        lay.addWidget(self.text)
        lay.addStretch()
        row = QHBoxLayout()
        self.b_cancel = PillButton("Cancel", False, 0, 44)
        self.b_no = PillButton("Don't save", False, 0, 44)
        self.b_yes = PillButton("Save", True, 0, 44)
        for b in (self.b_cancel, self.b_no, self.b_yes):
            row.addWidget(b)
        lay.addLayout(row)
        self.b_cancel.clicked.connect(self.close_overlay)
        self.b_no.clicked.connect(lambda: self._pick(self.on_no))
        self.b_yes.clicked.connect(lambda: self._pick(self.on_yes))
        self.on_yes = self.on_no = None

    def ask(self, title, text, on_yes, on_no):
        self.title.setText(title)
        self.text.setText(text)
        self.on_yes, self.on_no = on_yes, on_no
        self.open()

    def _pick(self, cb):
        self.close_overlay()
        if cb:
            QTimer.singleShot(120, cb)


# ================================================================= window
class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.setWindowTitle(APP)
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        th = theme_by_name(self.cfg["theme"])
        T.c = [QColor(c) for c in th["colors"]]
        T.ink = QColor(th.get("ink", "#ffffff"))
        T.accent = QColor(th["accent"])
        self.from_t = self.to_t = th
        self._mix = 1.0
        self.mix_anim = anim(self, b"tmix", 900, QEasingCurve.Type.InOutCubic)

        self.net = Net(self)
        self.images = Images(self.net.nam, self)
        self.images.changed.connect(self.update)
        self.gauth = GoogleAuth(self.net, self)
        self.edits = []

        self.content = QWidget(self)
        self.pages = QStackedLayout(self.content)
        self.gate = GatePage(self)
        self.home = HomePage(self)
        self.editor = EditorPage(self)
        for pg in (self.gate, self.home, self.editor):
            self.pages.addWidget(pg)
        self.titlebar = TitleBar(self)
        self.settings = SettingsOverlay(self)
        self.exporter = ExportOverlay(self)
        self.preview = PreviewOverlay(self)
        self.emoji_picker = EmojiOverlay(self)
        self.shape_picker = ShapeOverlay(self)
        self.renamer = RenameOverlay(self)
        self.confirm = ConfirmOverlay(self)
        self.overlays = [self.confirm, self.renamer, self.emoji_picker, self.shape_picker, self.preview,
                         self.exporter, self.settings]
        self.toaster = Toast(self)
        self.gauth.signed_in.connect(self.on_google)
        self.gauth.failed.connect(self.gate.show_error)

        for seq, slot in (("Ctrl+S", lambda: self.editor.save() if self._in_editor() else None),
                          ("Ctrl+Shift+S", lambda: self.editor.save(True) if self._in_editor() else None),
                          ("Ctrl+E", lambda: self.exporter.open() if self._in_editor() else None),
                          ("Ctrl+O", self.open_project_dialog)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(slot)

        self.restyle_inputs(T.ink, lu())
        self.sync_account()
        self.gate.sync()
        self.home.sync()

        self.t = 0.0
        self._last = time.monotonic()
        self.clock = QTimer(self)
        self.clock.setInterval(33)
        self.clock.timeout.connect(self._frame)
        self.clock.start()
        self._intro()
        self._check_google()

    # ---------------------------------------------------------------- google
    def _check_google(self):
        g = self.cfg.get("google") or {}
        cid, secret = self.cfg.get("google_client_id"), self.cfg.get("google_client_secret")
        if g.get("refresh") and cid:
            self.gate.set_busy("Signing you in...")

            def done(info):
                if info:
                    self.on_google(dict(info, refresh=g["refresh"]), quiet=True)
                else:
                    self.gate.show_error("Your Google sign-in expired. Please sign in again.")
            self.gauth.refresh(cid, secret, g["refresh"], done)

    def google_sign_in(self):
        cid, secret = self.cfg.get("google_client_id"), self.cfg.get("google_client_secret")
        if not cid or not secret:
            self.gate.show_setup(True)
            return
        self.gate.set_busy("Finish signing in in your browser...")
        self.gauth.start(cid, secret)

    def on_google(self, info, quiet=False):
        self.cfg["google"] = {k: info.get(k, "") for k in ("sub", "name", "given_name", "email", "picture", "refresh")}
        save_config(self.cfg)
        self.sync_account()
        self.home.sync()
        if not quiet:
            self.toast(f"Welcome, {info.get('given_name') or info.get('name') or 'friend'}!")
        if self.pages.currentWidget() is self.gate:
            self.show_page(self.home)

    def google_sign_out(self):
        g = self.cfg.get("google") or {}
        self.gauth.revoke(g.get("refresh", ""))
        self.cfg["google"] = {}
        save_config(self.cfg)
        self.settings.close_overlay()
        self.sync_account()
        self.gate.sync()
        self.show_page(self.gate)

    def sync_account(self):
        g = self.cfg.get("google") or {}
        if g.get("sub"):
            self.titlebar.avatar.set_user(g.get("name", "?") or "?", T.accent, g.get("picture", ""))
            self.titlebar.avatar.show()
            self.titlebar.account.setText(g.get("name", "") or g.get("email", ""))
        else:
            self.titlebar.avatar.hide()
            self.titlebar.account.setText("")

    # ---------------------------------------------------------------- projects
    def _in_editor(self):
        return self.pages.currentWidget() is self.editor

    def open_editor(self, doc, name="Untitled", path=None):
        self.editor.load(doc, name, path)
        self.show_page(self.editor)
        QTimer.singleShot(400, self.editor.canvas.setFocus)

    def leave_editor(self, then=None):
        def go():
            self.home.sync()
            self.show_page(self.home)
            if then:
                then()
        if self.editor.dirty:
            self.confirm.ask("Save your changes?", f'"{self.editor.project_name()}" has changes that are not saved.',
                             lambda: self.editor.save(then=go), go)
        else:
            go()

    def open_project_dialog(self):
        folder = Path.home() / "Documents" / "Thumbnail Studio"
        path, _ = QFileDialog.getOpenFileName(self, "Open project", str(folder if folder.exists() else Path.home()),
                                              "Thumbnail Studio project (*.thumb)")
        if path:
            if self._in_editor() and self.editor.dirty:
                self.leave_editor(lambda: self.open_project(path))
            else:
                self.open_project(path)

    def open_project(self, path):
        try:
            data = D.read_project(path)
            doc = D.doc_from_json(data)
        except Exception as e:
            self.toast(f"Could not open that project ({e}).")
            return
        self.add_recent(path)
        self.open_editor(doc, data.get("name") or Path(path).stem, path)

    def add_recent(self, path):
        rec = [p for p in self.cfg.get("recent", []) if p != path]
        self.cfg["recent"] = [path] + rec[:11]
        save_config(self.cfg)

    # ---------------------------------------------------------------- theme
    def set_theme(self, name):
        th = theme_by_name(name)
        self.cfg["theme"] = th["name"]
        save_config(self.cfg)
        self.from_t = {"colors": [c.name(QColor.NameFormat.HexArgb) for c in T.c],
                       "ink": T.ink.name(), "accent": T.accent.name()}
        self.to_t = th
        run(self.mix_anim, 0.0, 1.0)
        target_ink = QColor(th.get("ink", "#ffffff"))
        self.restyle_inputs(target_ink, clamp((1.0 - target_ink.lightnessF()) / 0.85))
        for sw in self.settings.swatches:
            sw.selected = sw.theme["name"] == th["name"]
            sw.update()

    def get_tmix(self):
        return self._mix

    def set_tmix(self, v):
        self._mix = v
        a, b = self.from_t, self.to_t
        T.c = [mix(QColor(x), QColor(y), v) for x, y in zip(a["colors"], b["colors"])]
        T.ink = mix(QColor(a.get("ink", "#ffffff")), QColor(b.get("ink", "#ffffff")), v)
        T.accent = mix(QColor(a["accent"]), QColor(b["accent"]), v)
        self.update()

    tmix = Property(float, get_tmix, set_tmix)

    def register_edit(self, edit):
        self.edits.append(edit)
        edit.destroyed.connect(lambda *_, e=edit: self.edits.remove(e) if e in self.edits else None)

    def restyle_inputs(self, ink_c, light):
        style = edit_style(ink_c, light)
        for e in list(self.edits):
            try:
                e.setStyleSheet(style)
                pal = e.palette()
                pal.setColor(QPalette.ColorRole.PlaceholderText, with_alpha(ink_c, 140))
                pal.setColor(QPalette.ColorRole.Text, ink_c)
                e.setPalette(pal)
            except RuntimeError:
                self.edits.remove(e)
        if hasattr(self, "editor"):
            self.editor.restyle(ink_c)
        if hasattr(self, "home"):
            self.home.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }"
                                           + scroll_style(ink_c))

    def toast(self, text, ms=2600):
        self.toaster.show_message(text, ms)

    # ---------------------------------------------------------------- pages
    def show_page(self, page):
        old = self.pages.currentWidget()
        if old is page:
            return
        fx_old = QGraphicsOpacityEffect(old)
        old.setGraphicsEffect(fx_old)
        out = QPropertyAnimation(fx_old, b"opacity", self)
        out.setDuration(150)
        out.setStartValue(1.0)
        out.setEndValue(0.0)

        def swap():
            old.setGraphicsEffect(None)
            fx_new = QGraphicsOpacityEffect(page)
            fx_new.setOpacity(0.0)
            page.setGraphicsEffect(fx_new)
            self.pages.setCurrentWidget(page)
            inn = QPropertyAnimation(fx_new, b"opacity", self)
            inn.setDuration(300)
            inn.setStartValue(0.0)
            inn.setEndValue(1.0)
            inn.setEasingCurve(QEasingCurve.Type.OutCubic)
            inn.finished.connect(lambda: page.setGraphicsEffect(None))
            inn.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        out.finished.connect(swap)
        out.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _intro(self):
        self.setWindowOpacity(0.0)
        a = QPropertyAnimation(self, b"windowOpacity", self)
        a.setDuration(450)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        self._intro_anim = a
        QTimer.singleShot(30, a.start)

    # ---------------------------------------------------------------- painting
    def _frame(self):
        now = time.monotonic()
        self.t += now - self._last
        self._last = now
        # only the background animates; the editor canvas keeps its cached render
        if not self._in_editor():
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        ang = math.radians(30) + math.sin(self.t * 0.10) * 0.45
        cx, cy, r = w / 2, h / 2, math.hypot(w, h) / 2
        g = QLinearGradient(QPointF(cx - math.cos(ang) * r, cy - math.sin(ang) * r),
                            QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r))
        g.setColorAt(0, T.c[0])
        g.setColorAt(0.55, T.c[1])
        g.setColorAt(1, T.c[2])
        p.fillRect(self.rect(), g)
        p.setPen(Qt.PenStyle.NoPen)
        light = lu()
        blobs = ((0.15, 0.20, 0.40, 0.18, 0.0, white(lerp(45, 120, light))),
                 (0.85, 0.80, 0.46, 0.13, 2.0, with_alpha(T.accent, lerp(70, 60, light))),
                 (0.75, 0.12, 0.28, 0.22, 4.0, with_alpha(T.c[2].lighter(140), 70)))
        for bx, by, br, sp, ph, col in blobs:
            x = w * (bx + 0.06 * math.sin(self.t * sp + ph))
            y = h * (by + 0.06 * math.cos(self.t * sp * 0.8 + ph))
            rad = br * max(w, h)
            rg = QRadialGradient(QPointF(x, y), rad)
            rg.setColorAt(0, col)
            rg.setColorAt(1, with_alpha(col, 0))
            p.setBrush(rg)
            p.drawEllipse(QPointF(x, y), rad, rad)

    # ---------------------------------------------------------------- window frame
    def resizeEvent(self, e):
        self.titlebar.setGeometry(0, 0, self.width(), 40)
        self.content.setGeometry(18, 44, self.width() - 36, self.height() - 62)
        for ov in self.overlays:
            if ov.isVisible():
                ov.relayout()
        self.titlebar.raise_()
        super().resizeEvent(e)

    def _edges(self, pos):
        if self.isMaximized():
            return None
        m, edges = 7, None
        for hit, edge in ((pos.x() <= m, Qt.Edge.LeftEdge), (pos.x() >= self.width() - m, Qt.Edge.RightEdge),
                          (pos.y() <= m, Qt.Edge.TopEdge), (pos.y() >= self.height() - m, Qt.Edge.BottomEdge)):
            if hit:
                edges = edge if edges is None else edges | edge
        return edges

    def mouseMoveEvent(self, e):
        edges = self._edges(e.position().toPoint())
        E = Qt.Edge
        if edges in (E.LeftEdge | E.TopEdge, E.RightEdge | E.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (E.RightEdge | E.TopEdge, E.LeftEdge | E.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges in (E.LeftEdge, E.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges in (E.TopEdge, E.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, e):
        edges = self._edges(e.position().toPoint())
        if edges is not None and e.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemResize(edges)
            return
        self.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            for ov in self.overlays:
                if ov.isVisible():
                    ov.close_overlay()
                    return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        if self._in_editor() and self.editor.dirty:
            e.ignore()

            def quit_now():
                self.editor.dirty = False
                self.close()
            self.confirm.ask("Save before closing?", f'"{self.editor.project_name()}" has changes that are not saved.',
                             lambda: self.editor.save(then=quit_now), quit_now)
            return
        save_config(self.cfg)
        super().closeEvent(e)


def main():
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_ID}.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setFont(make_font(10))
    icon = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "thumbnailstudio.ico"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    win = Window()
    win.show()
    win.setFocus()
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".thumb") and Path(sys.argv[1]).exists():
        QTimer.singleShot(600, lambda: win.open_project(sys.argv[1]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
