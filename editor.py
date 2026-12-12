"""The editor: canvas with handles, tool rail, property panel and layers list."""
import math
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, Signal
from PySide6.QtGui import (QColor, QPainter, QPen, QFont, QImage, QPainterPath, QGuiApplication, QPolygonF,
                           QLinearGradient)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea, QLineEdit,
                               QPlainTextEdit, QComboBox, QFileDialog)

import doc as D
from ui import (T, ICON, Label, PillButton, IconButton, ToolTile, Segmented, Switch, Slider, ColorRow, GlassCard,
                Overlay, card_header, section, ink, white, with_alpha, mix, lu, lerp, make_font, icon_font,
                scroll_style, _Hover)

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)"
MAX_IMPORT = 2400


def load_image_file(path):
    img = QImage(str(path))
    if img.isNull():
        return None
    if max(img.width(), img.height()) > MAX_IMPORT:
        img = img.scaled(MAX_IMPORT, MAX_IMPORT, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return D.to_fmt(img)


# ================================================================= canvas
class CanvasView(QWidget):
    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.img = None
        self.dirty = True
        self.mode = None
        self.guides = []
        self.hover_id = None
        self.drop_hint = False

    # ---- geometry
    def page(self):
        W, H = self.ed.doc["w"], self.ed.doc["h"]
        m = 30
        k = min((self.width() - 2 * m) / W, (self.height() - 2 * m) / H)
        k = max(k, 0.05)
        pw, ph = W * k, H * k
        return QRectF((self.width() - pw) / 2, (self.height() - ph) / 2, pw, ph), k

    def to_doc(self, pt):
        r, k = self.page()
        return QPointF((pt.x() - r.left()) / k, (pt.y() - r.top()) / k)

    def to_view(self, pt):
        r, k = self.page()
        return QPointF(r.left() + pt.x() * k, r.top() + pt.y() * k)

    def invalidate(self):
        self.dirty = True
        self.update()

    def resizeEvent(self, e):
        self.invalidate()

    # ---- selection geometry
    def frame(self, l):
        """Corners (view coords), center, rotate-handle position for a layer."""
        b = self.ed.cache.get(l, l["id"] == self.ed.interactive_id).bounds
        t = D.layer_transform(l)
        corners = [self.to_view(t.map(p)) for p in (b.topLeft(), b.topRight(), b.bottomRight(), b.bottomLeft())]
        top = self.to_view(t.map(QPointF(b.center().x(), b.top())))
        up = self.to_view(t.map(QPointF(b.center().x(), b.top() - 100)))
        d = up - top
        n = math.hypot(d.x(), d.y()) or 1
        rot = top + QPointF(d.x() / n * 34, d.y() / n * 34)
        return corners, top, rot

    def handle_at(self, pos):
        l = self.ed.sel()
        if not l or l.get("locked"):
            return None
        corners, top, rot = self.frame(l)
        if math.hypot(pos.x() - rot.x(), pos.y() - rot.y()) < 14:
            return "rotate"
        for c in corners:
            if math.hypot(pos.x() - c.x(), pos.y() - c.y()) < 12:
                return "scale"
        return None

    # ---- painting
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r, k = self.page()
        dpr = self.devicePixelRatioF()
        if self.dirty or self.img is None or self.img.width() != int(r.width() * dpr):
            img = QImage(max(1, int(r.width() * dpr)), max(1, int(r.height() * dpr)), D.FMT)
            img.fill(QColor("#000000"))
            ip = QPainter(img)
            ip.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            ip.scale(k * dpr, k * dpr)
            D.render(ip, self.ed.doc, self.ed.cache, stale_id=self.ed.interactive_id)
            ip.end()
            self.img = img
            self.dirty = False
        # soft drop shadow under the page
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(6):
            p.setBrush(QColor(0, 0, 0, 14))
            g = 4 + i * 3
            p.drawRoundedRect(r.adjusted(-g, -g + 6, g, g + 6), 12 + g, 12 + g)
        clip = QPainterPath()
        clip.addRoundedRect(r, 8, 8)
        p.save()
        p.setClipPath(clip)
        p.drawImage(r, self.img)
        p.restore()
        p.setPen(QPen(white(70), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 8, 8)

        # snap guides
        if self.guides:
            pen = QPen(QColor("#f472b6"), 1.4, Qt.PenStyle.DashLine)
            p.setPen(pen)
            for kind, v in self.guides:
                if kind == "v":
                    x = r.left() + v * k
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                else:
                    y = r.top() + v * k
                    p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

        # hover outline
        hv = self.ed.layer_by_id(self.hover_id)
        if hv and hv["id"] != self.ed.sel_id and self.mode is None:
            corners, _, _ = self.frame(hv)
            p.setPen(QPen(white(160), 1.2, Qt.PenStyle.DashLine))
            p.drawPolygon(QPolygonF(corners))

        l = self.ed.sel()
        if l and l.get("visible", True):
            corners, top, rot = self.frame(l)
            acc = QColor("#ffffff")
            p.setPen(QPen(QColor(0, 0, 0, 90), 3.2))
            p.drawPolygon(QPolygonF(corners))
            p.setPen(QPen(T.accent.lighter(115), 1.8))
            p.drawPolygon(QPolygonF(corners))
            if not l.get("locked"):
                p.setPen(QPen(T.accent.lighter(115), 1.6))
                p.drawLine(top, rot)
                for c in corners:
                    p.setPen(QPen(T.accent.darker(110), 2))
                    p.setBrush(acc)
                    p.drawEllipse(c, 6.5, 6.5)
                p.setBrush(T.accent)
                p.setPen(QPen(acc, 2))
                p.drawEllipse(rot, 11, 11)
                p.setPen(QColor("#ffffff"))
                p.setFont(icon_font(8.5))
                p.drawText(QRectF(rot.x() - 11, rot.y() - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, ICON["rotate"])
            else:
                p.setPen(ink(230))
                p.setFont(icon_font(11))
                p.drawText(QRectF(corners[1].x() - 8, corners[1].y() - 26, 20, 20), Qt.AlignmentFlag.AlignCenter,
                           ICON["lock"])
        if self.drop_hint:
            p.setPen(QPen(T.accent, 3, Qt.PenStyle.DashLine))
            p.setBrush(with_alpha(T.accent, 40))
            p.drawRoundedRect(r.adjusted(6, 6, -6, -6), 14, 14)
            p.setPen(QColor("#ffffff"))
            p.setFont(make_font(18, QFont.Weight.Bold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "Drop to add the image")

    # ---- mouse
    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pos = e.position()
        dp = self.to_doc(pos)
        h = self.handle_at(pos)
        l = self.ed.sel()
        if h and l:
            self.mode = h
            self.start = dict(x=l["x"], y=l["y"], rot=l["rot"], scale=l["scale"], m=dp)
            c = QPointF(l["x"], l["y"])
            self.start["dist"] = max(1.0, math.hypot(dp.x() - c.x(), dp.y() - c.y()))
            self.start["ang"] = math.degrees(math.atan2(dp.y() - c.y(), dp.x() - c.x()))
            if h == "scale":
                self.ed.interactive_id = l["id"]
            return
        hit = D.hit_layer(self.ed.doc, self.ed.cache, dp)
        if hit:
            if hit["id"] != self.ed.sel_id:
                self.ed.select(hit["id"])
            self.mode = "move"
            self.start = dict(x=hit["x"], y=hit["y"], m=dp, moved=False)
        else:
            self.ed.select(None)
            self.mode = None

    def mouseMoveEvent(self, e):
        pos = e.position()
        dp = self.to_doc(pos)
        l = self.ed.sel()
        if self.mode and l:
            st = self.start
            W, H = self.ed.doc["w"], self.ed.doc["h"]
            if self.mode == "move":
                x = st["x"] + dp.x() - st["m"].x()
                y = st["y"] + dp.y() - st["m"].y()
                self.guides = []
                if self.ed.win.cfg.get("snap", True) and not (e.modifiers() & Qt.KeyboardModifier.AltModifier):
                    thr = 10 / self.page()[1] * 0.6 + 4
                    b = self.ed.cache.get(l).bounds
                    for target in (W / 2, W / 3, W * 2 / 3):
                        if abs(x - target) < thr:
                            x = target
                            self.guides.append(("v", target))
                            break
                    for target in (H / 2, H / 3, H * 2 / 3):
                        if abs(y - target) < thr:
                            y = target
                            self.guides.append(("h", target))
                            break
                    if not l["rot"]:
                        for edge, v in ((x + b.left(), 0), (x + b.right(), W)):
                            if abs(edge - v) < thr and not any(g[0] == "v" for g in self.guides):
                                x += v - edge
                                self.guides.append(("v", v))
                st["moved"] = True
                l["x"], l["y"] = x, y
            elif self.mode == "scale":
                c = QPointF(st["x"], st["y"])
                d = math.hypot(dp.x() - c.x(), dp.y() - c.y())
                l["scale"] = max(0.03, min(30.0, st["scale"] * d / st["dist"]))
            elif self.mode == "rotate":
                c = QPointF(st["x"], st["y"])
                a = math.degrees(math.atan2(dp.y() - c.y(), dp.x() - c.x()))
                rot = st["rot"] + a - st["ang"]
                rot = (rot + 180) % 360 - 180
                step = 15
                if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    rot = round(rot / step) * step
                elif abs(rot - round(rot / step) * step) < 2.5:
                    rot = round(rot / step) * step
                l["rot"] = rot
            self.invalidate()
            return
        h = self.handle_at(pos)
        if h:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if h == "scale" else Qt.CursorShape.PointingHandCursor)
        else:
            hit = D.hit_layer(self.ed.doc, self.ed.cache, dp)
            self.setCursor(Qt.CursorShape.SizeAllCursor if hit else Qt.CursorShape.ArrowCursor)
            hid = hit["id"] if hit else None
            if hid != self.hover_id:
                self.hover_id = hid
                self.update()

    def mouseReleaseEvent(self, e):
        if self.mode:
            mode = self.mode
            self.mode = None
            self.guides = []
            changed = not (mode == "move" and not self.start.get("moved"))
            if self.ed.interactive_id is not None:
                self.ed.interactive_id = None
                self.invalidate()
            if changed:
                self.ed.commit(refresh_panel=True)
            self.update()

    def mouseDoubleClickEvent(self, e):
        l = self.ed.sel()
        if l and l["kind"] == "text":
            self.ed.panel.focus_text()
        elif l and l["kind"] == "image":
            self.ed.replace_image()
        elif not l:
            self.ed.select(None)

    def leaveEvent(self, e):
        if self.hover_id is not None:
            self.hover_id = None
            self.update()

    # ---- drag & drop
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasUrls() or md.hasImage():
            e.acceptProposedAction()
            self.drop_hint = True
            self.update()

    def dragLeaveEvent(self, e):
        self.drop_hint = False
        self.update()

    def dropEvent(self, e):
        self.drop_hint = False
        md = e.mimeData()
        at = self.to_doc(e.position())
        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    self.ed.add_image_file(u.toLocalFile(), at)
        elif md.hasImage():
            self.ed.add_image(D.to_fmt(QImage(md.imageData())), "Pasted image", at)
        self.update()


# ================================================================= layers list
class LayerRow(_Hover):
    toggled_eye = Signal()
    toggled_lock = Signal()

    def __init__(self, ed, layer):
        super().__init__()
        self.ed, self.layer = ed, layer
        self.setFixedHeight(40)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = lu()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        sel = self.layer["id"] == self.ed.sel_id
        p.setPen(Qt.PenStyle.NoPen)
        if sel:
            p.setBrush(with_alpha(T.accent, 190))
        else:
            p.setBrush(white(lerp(10, 80, light) + lerp(26, 60, light) * self._hover))
        p.drawRoundedRect(r, 12, 12)
        col = QColor("#16121f") if sel and T.accent.lightnessF() > 0.68 else (QColor("#ffffff") if sel else ink(235))
        glyph = {"text": ICON["text"], "image": ICON["image"], "shape": ICON["shape"]}[self.layer["kind"]]
        p.setPen(col)
        p.setFont(icon_font(10))
        p.drawText(QRectF(10, 0, 22, self.height()), Qt.AlignmentFlag.AlignCenter, glyph)
        name = self.layer.get("name", "Layer")
        if self.layer["kind"] == "text":
            t = (self.layer.get("text") or "").replace("\n", " ").strip()
            name = t[:26] or "Empty text"
        p.setFont(make_font(9.6, QFont.Weight.DemiBold if sel else QFont.Weight.Normal))
        alpha = 255 if self.layer.get("visible", True) else 110
        p.setPen(with_alpha(col, alpha))
        p.drawText(QRectF(38, 0, self.width() - 110, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(self.width() - 110)))
        p.setFont(icon_font(10))
        p.setPen(with_alpha(col, 230 if self.layer.get("visible", True) else 120))
        p.drawText(self.eye_rect(), Qt.AlignmentFlag.AlignCenter,
                   ICON["eye"] if self.layer.get("visible", True) else ICON["hide"])
        p.setPen(with_alpha(col, 230 if self.layer.get("locked") else 120))
        p.drawText(self.lock_rect(), Qt.AlignmentFlag.AlignCenter,
                   ICON["lock"] if self.layer.get("locked") else ICON["unlock"])

    def eye_rect(self):
        return QRectF(self.width() - 66, 0, 28, self.height())

    def lock_rect(self):
        return QRectF(self.width() - 36, 0, 28, self.height())

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.rect().contains(e.position().toPoint()):
            return
        pos = e.position()
        if self.eye_rect().contains(pos):
            self.ed.toggle_layer(self.layer["id"], "visible")
        elif self.lock_rect().contains(pos):
            self.ed.toggle_layer(self.layer["id"], "locked")
        else:
            self.ed.select(self.layer["id"])


class LayersList(QWidget):
    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(section("LAYERS"))
        head.addStretch()
        self.buttons = {}
        for key, glyph, tip, slot in (("up", ICON["up"], "Bring forward", lambda: ed.move_layer(1)),
                                      ("down", ICON["down"], "Send backward", lambda: ed.move_layer(-1)),
                                      ("copy", ICON["copy"], "Duplicate (Ctrl+D)", ed.duplicate),
                                      ("delete", ICON["delete"], "Delete (Del)", ed.delete)):
            b = IconButton(glyph, tip, 30)
            b.clicked.connect(slot)
            head.addWidget(b)
            self.buttons[key] = b
        lay.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.body = QWidget()
        self.body.setStyleSheet("background: transparent;")
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(0, 0, 6, 0)
        self.rows.setSpacing(4)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)

    def refresh(self):
        while self.rows.count():
            it = self.rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for l in reversed(self.ed.doc["layers"]):
            self.rows.addWidget(LayerRow(self.ed, l))
        bg = BackgroundRow(self.ed)
        self.rows.addWidget(bg)
        self.rows.addStretch()
        has = self.ed.sel() is not None
        for b in self.buttons.values():
            b.set_enabled(has)

    def restyle(self, ink_c):
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }" + scroll_style(ink_c))


class BackgroundRow(_Hover):
    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        self.setFixedHeight(40)
        self.clicked.connect(lambda: ed.select(None))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = lu()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        sel = self.ed.sel_id is None
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(with_alpha(T.accent, 190) if sel else white(lerp(10, 80, light) + lerp(26, 60, light) * self._hover))
        p.drawRoundedRect(r, 12, 12)
        bg = self.ed.doc["bg"]
        sw = QRectF(10, 10, 22, self.height() - 20)
        g = QLinearGradient(sw.topLeft(), sw.bottomRight())
        g.setColorAt(0, QColor(bg["c1"]))
        g.setColorAt(1, QColor(bg["c2"] if bg["mode"] != "solid" else bg["c1"]))
        p.setBrush(g)
        p.setPen(QPen(white(150), 1))
        p.drawRoundedRect(sw, 5, 5)
        col = (QColor("#16121f") if T.accent.lightnessF() > 0.68 else QColor("#ffffff")) if sel else ink(235)
        p.setPen(col)
        p.setFont(make_font(9.6, QFont.Weight.DemiBold if sel else QFont.Weight.Normal))
        p.drawText(QRectF(42, 0, self.width() - 50, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Background")


# ================================================================= properties
class PropsPanel(QWidget):
    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        self.setStyleSheet("background: transparent;")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 10, 0)
        self.lay.setSpacing(8)
        self.text_edit = None
        self.commit_timer = QTimer(self)
        self.commit_timer.setSingleShot(True)
        self.commit_timer.setInterval(700)
        self.commit_timer.timeout.connect(lambda: self.ed.commit())

    # ---- builders
    def target(self):
        return self.ed.sel() or self.ed.doc["bg"]

    def clear(self):
        self.text_edit = None
        while self.lay.count():
            it = self.lay.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
            elif it.layout():
                self._clear_layout(it.layout())

    def _clear_layout(self, lay):
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                self._clear_layout(it.layout())

    def slider(self, title, key, lo, hi, factor=1.0, step=1.0, fmt="{:.0f}", default=None, rebuild=False):
        t = self.target()
        v = t.get(key, 0) * factor
        s = Slider(title, lo, hi, v, step, fmt, None if default is None else default * factor)

        def live(val, k=key, f=factor):
            self.ed.set_prop(k, val / f)
        s.changed.connect(live)
        s.committed.connect(lambda: (self.ed.commit(), self.rebuild() if rebuild else None))
        self.lay.addWidget(s)
        return s

    def color(self, title, key):
        c = ColorRow(title, self.target().get(key, "#ffffff"))
        c.changed.connect(lambda val, k=key: (self.ed.set_prop(k, val), self.ed.commit()))
        self.lay.addWidget(c)
        return c

    def switch(self, title, key, rebuild=False, sub=""):
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(Label(title, 10, QFont.Weight.DemiBold, 225))
        if sub:
            s = Label(sub, 8.8, QFont.Weight.Normal, 150)
            s.setWordWrap(True)
            col.addWidget(s)
        row.addLayout(col, 1)
        sw = Switch(bool(self.target().get(key)))

        def tog(on, k=key):
            self.ed.set_prop(k, on)
            self.ed.commit()
            if rebuild:
                QTimer.singleShot(240, self.rebuild)
        sw.toggled.connect(tog)
        row.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)
        self.lay.addLayout(row)

    def segmented(self, items, key, values, rebuild=True):
        seg = Segmented(items, height=36)
        cur = self.target().get(key)
        seg.set_index(values.index(cur) if cur in values else 0, animate=False)

        def ch(i, k=key):
            self.ed.set_prop(k, values[i])
            self.ed.commit()
            if rebuild:
                QTimer.singleShot(260, self.rebuild)
        seg.changed.connect(ch)
        self.lay.addWidget(seg)

    def combo(self, items, key, labels=None):
        cb = QComboBox()
        cb.setFixedHeight(40)
        for i, it in enumerate(items):
            cb.addItem(labels[i] if labels else it, it)
            if not labels:
                f = QFont(it)
                f.setPointSize(11)
                cb.setItemData(i, f, Qt.ItemDataRole.FontRole)
        cur = self.target().get(key)
        idx = items.index(cur) if cur in items else 0
        cb.setCurrentIndex(idx)
        cb.currentIndexChanged.connect(lambda i, k=key: (self.ed.set_prop(k, cb.itemData(i)), self.ed.commit()))
        self.ed.win.register_edit(cb)
        self.lay.addWidget(cb)
        return cb

    def buttons(self, specs):
        row = QHBoxLayout()
        row.setSpacing(8)
        for text, glyph, slot, primary in specs:
            b = PillButton(text, primary, 0, 38, size=9.2, glyph=glyph)
            b.clicked.connect(slot)
            row.addWidget(b)
        self.lay.addLayout(row)

    def gap(self, h=6):
        self.lay.addSpacing(h)

    # ---- panels
    def rebuild(self):
        sc = self.ed.props_scroll.verticalScrollBar().value()
        self.clear()
        l = self.ed.sel()
        if l is None:
            self.build_background()
        elif l["kind"] == "text":
            self.build_text(l)
        elif l["kind"] == "image":
            self.build_image(l)
        else:
            self.build_shape(l)
        self.lay.addStretch()
        self.ed.win.restyle_inputs(T.ink, lu())
        QTimer.singleShot(0, lambda: self.ed.props_scroll.verticalScrollBar().setValue(sc))

    def build_background(self):
        bg = self.ed.doc["bg"]
        self.lay.addWidget(section("BACKGROUND"))
        self.segmented(["Gradient", "Radial", "Split", "Solid", "Photo"], "mode",
                       ["gradient", "radial", "split", "solid", "image"])
        mode = bg["mode"]
        if mode == "image":
            self.buttons([("Choose photo", ICON["image"], self.ed.choose_bg_image, True)])
            self.slider("Blur", "blur", 0, 60)
            self.slider("Darken", "darken", 0, 100, 100, fmt="{:.0f}%")
            self.color("Fill behind the photo", "c1")
        else:
            labels = {"gradient": ("Start color", "End color"), "radial": ("Center color", "Edge color"),
                      "split": ("Left color", "Right color"), "solid": ("Color", "")}[mode]
            self.color(labels[0], "c1")
            if mode != "solid":
                self.color(labels[1], "c2")
            if mode == "gradient":
                self.slider("Angle", "angle", 0, 360, fmt="{:.0f}°")
            if mode == "split":
                self.slider("Divider position", "split", 10, 90, fmt="{:.0f}%")
                self.slider("Divider tilt", "angle", -40, 40, fmt="{:.0f}°", default=0)
                self.switch("White divider line", "divider")
        self.gap()
        self.lay.addWidget(section("EFFECTS"))
        self.slider("Light rays", "rays", 0, 100, 100, fmt="{:.0f}%", rebuild=True)
        if bg.get("rays", 0) > 0:
            self.slider("Number of rays", "rays_count", 8, 48, step=2)
            self.color("Ray color", "rays_color")
        self.slider("Dark edges (vignette)", "vignette", 0, 100, 100, fmt="{:.0f}%")
        self.gap()
        self.lay.addWidget(section("CANVAS"))
        info = Label(f"{self.ed.doc['w']} x {self.ed.doc['h']} px. Click anything on the canvas to edit it, or "
                     "use the tools on the left to add text, photos, emoji and shapes.", 9.2, QFont.Weight.Normal, 170)
        info.setWordWrap(True)
        self.lay.addWidget(info)

    def build_text(self, l):
        self.lay.addWidget(section("TEXT"))
        te = QPlainTextEdit()
        te.setPlainText(l.get("text", ""))
        te.setFixedHeight(86)
        te.setPlaceholderText("Type your text. Enter = new line.")

        def changed():
            self.ed.set_prop("text", te.toPlainText())
            self.ed.layers.refresh()
            self.commit_timer.start()
        te.textChanged.connect(changed)
        self.ed.win.register_edit(te)
        self.lay.addWidget(te)
        self.text_edit = te
        self.combo(D.available_fonts(), "font")
        self.slider("Size", "size", 16, 420, default=120)
        self.segmented(["Left", "Center", "Right"], "align", ["left", "center", "right"], rebuild=False)
        self.switch("ALL CAPS", "caps")
        self.switch("Extra bold", "bold")
        self.switch("Italic", "italic")
        self.gap()
        self.lay.addWidget(section("COLOR"))
        self.color("Fill", "color")
        self.switch("Gradient fill", "gradient", rebuild=True, sub="Blends from the fill color at the top")
        if l.get("gradient"):
            self.color("Bottom color", "color2")
        self.gap()
        self.lay.addWidget(section("OUTLINE"))
        self.slider("Outline", "outline", 0, 40, default=9)
        self.color("Outline color", "outline_color")
        self.slider("Second outline", "outline2", 0, 40, rebuild=True, default=0)
        if l.get("outline2", 0) > 0:
            self.color("Second outline color", "outline2_color")
        self.slider("Letter spacing", "spacing", -10, 40, default=0)
        self.slider("Line height", "line", 60, 160, 100, fmt="{:.0f}%", default=0.92)
        self.effects(l)

    def build_image(self, l):
        self.lay.addWidget(section("IMAGE"))
        self.buttons([("Replace", ICON["replace"], self.ed.replace_image, False),
                      ("Flip", ICON["flip"], lambda: (self.ed.set_prop("flip", not l.get("flip")),
                                                      self.ed.commit()), False)])
        self.buttons([("Remove background", ICON["cut"], self.ed.cut_out, True)])
        self.slider("Cut-out strength", "cut_tol", 10, 90, default=40)
        hint = Label("Works best with a plain or evenly lit background behind you.", 8.8,
                     QFont.Weight.Normal, 150)
        hint.setWordWrap(True)
        self.lay.addWidget(hint)
        if l.get("src") is not None and l.get("src") is not l.get("img"):
            self.buttons([("Restore original", ICON["undo"], self.ed.restore_image, False)])
        self.slider("Size", "scale", 3, 400, 100, fmt="{:.0f}%")
        self.gap()
        self.lay.addWidget(section("STICKER OUTLINE"))
        self.slider("Outline", "outline", 0, 40, default=0)
        self.color("Outline color", "outline_color")
        self.slider("Round corners", "corner", 0, 100, fmt="{:.0f}%", default=0)
        self.gap()
        self.lay.addWidget(section("ADJUST"))
        self.slider("Brightness", "bright", -100, 100, 100, default=0)
        self.slider("Color", "color", -100, 100, 100, default=0)
        self.slider("Pop", "pop", 0, 100, 100, default=0)
        self.effects(l)

    def build_shape(self, l):
        self.lay.addWidget(section("SHAPE"))
        keys = [k for k, _ in D.SHAPES]
        self.combo(keys, "shape", [n for _, n in D.SHAPES])
        self.slider("Width", "w", 20, 1600, default=320)
        self.slider("Height", "h", 20, 1600, default=200)
        if l["shape"] == "ring":
            self.slider("Ring thickness", "thick", 4, 200, default=26)
        if l["shape"] == "burst":
            self.slider("Points", "points", 6, 30, default=14)
        self.gap()
        self.lay.addWidget(section("COLOR"))
        self.color("Fill", "color")
        self.switch("Gradient fill", "gradient", rebuild=True)
        if l.get("gradient"):
            self.color("Bottom color", "color2")
        self.slider("Outline", "outline", 0, 40, default=0)
        self.color("Outline color", "outline_color")
        self.effects(l)

    def effects(self, l):
        self.gap()
        self.lay.addWidget(section("SHADOW & GLOW"))
        self.slider("Shadow", "shadow", 0, 100, 100, fmt="{:.0f}%", default=0.55)
        self.slider("Shadow distance", "shadow_dist", 0, 60, default=10)
        self.slider("Shadow softness", "shadow_blur", 0, 60, default=14)
        self.slider("Glow", "glow", 0, 100, 100, fmt="{:.0f}%", rebuild=True, default=0)
        if l.get("glow", 0) > 0:
            self.color("Glow color", "glow_color")
            self.slider("Glow size", "glow_size", 4, 80, default=22)
        self.gap()
        self.lay.addWidget(section("POSITION"))
        self.slider("Rotation", "rot", -180, 180, fmt="{:.0f}°", default=0)
        self.slider("Opacity", "opacity", 5, 100, 100, fmt="{:.0f}%", default=1.0)
        self.buttons([("Center", ICON["home"], self.ed.center_layer, False),
                      ("Rename", ICON["text"], self.ed.rename_layer, False)])

    def focus_text(self):
        if self.text_edit:
            self.text_edit.setFocus()
            self.text_edit.selectAll()


# ================================================================= pickers
class EmojiTile(_Hover):
    def __init__(self, ch):
        super().__init__()
        self.ch = ch
        self.setFixedSize(58, 58)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(white(lerp(14, 110, lu()) + 50 * self._hover))
        p.drawRoundedRect(r, 14, 14)
        if not hasattr(self, "img"):
            self.img = D.emoji_image(self.ch, 96)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        side = 34 + 5 * self._hover
        k = side / max(self.img.width(), self.img.height())
        w, h = self.img.width() * k, self.img.height() * k
        p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.img)


class ShapeTile(_Hover):
    def __init__(self, key, name):
        super().__init__()
        self.key, self.name = key, name
        self.setFixedSize(112, 104)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(white(lerp(14, 110, lu()) + 50 * self._hover))
        p.drawRoundedRect(r, 18, 18)
        l = D.shape_layer(self.key)
        k = min(70 / l["w"], 52 / l["h"])
        l["scale"] = k
        path = D.shape_path(l)
        p.save()
        p.translate(r.center().x(), r.top() + 40)
        p.setBrush(T.accent)
        p.setPen(QPen(ink(200), 1.5))
        p.drawPath(path)
        p.restore()
        p.setPen(ink(220))
        p.setFont(make_font(9.2, QFont.Weight.DemiBold))
        p.drawText(QRectF(r.left(), r.bottom() - 28, r.width(), 22), Qt.AlignmentFlag.AlignCenter, self.name)


class EmojiOverlay(Overlay):
    def __init__(self, win):
        super().__init__(win, 560, 520)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.addLayout(card_header("Add an emoji", self.close_overlay, "Big reactions get clicks"))
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, ch in enumerate(D.EMOJIS):
            t = EmojiTile(ch)
            t.clicked.connect(lambda c=ch: (self.close_overlay(), win.editor.add_emoji(c)))
            grid.addWidget(t, i // 8, i % 8)
        lay.addLayout(grid)
        lay.addStretch()


class ShapeOverlay(Overlay):
    def __init__(self, win):
        super().__init__(win, 560, 360)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.addLayout(card_header("Add a shape", self.close_overlay, "Arrows, circles, badges and bursts"))
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (key, name) in enumerate(D.SHAPES):
            t = ShapeTile(key, name)
            t.clicked.connect(lambda k=key: (self.close_overlay(), win.editor.add_shape(k)))
            grid.addWidget(t, i // 4, i % 4)
        lay.addLayout(grid)
        lay.addStretch()


class RenameOverlay(Overlay):
    def __init__(self, win):
        super().__init__(win, 440, 250)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.addLayout(card_header("Rename layer", self.close_overlay))
        self.edit = QLineEdit()
        self.edit.setFixedHeight(44)
        self.edit.returnPressed.connect(self._ok)
        win.register_edit(self.edit)
        lay.addWidget(self.edit)
        lay.addStretch()
        ok = PillButton("Save name", True, 0, 44)
        ok.clicked.connect(self._ok)
        lay.addWidget(ok)

    def open_for(self, name):
        self.edit.setText(name)
        self.open()
        self.edit.setFocus()
        self.edit.selectAll()

    def _ok(self):
        l = self.win.editor.sel()
        if l and self.edit.text().strip():
            l["name"] = self.edit.text().strip()[:40]
            self.win.editor.commit()
        self.close_overlay()


# ================================================================= editor page
class EditorPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.doc = D.new_doc()
        self.cache = D.SpriteCache()
        self.sel_id = None
        self.interactive_id = None
        self.undo_stack, self.redo_stack = [], []
        self.last = D.snapshot(self.doc)
        self.path = None
        self.dirty = False
        self.clip_layer = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # tool rail
        rail = GlassCard(radius=24)
        rail.setFixedWidth(96)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(10, 14, 10, 14)
        rl.setSpacing(8)
        self.tools = {}
        for key, glyph, text, slot in (("text", ICON["text"], "Text", self.add_text),
                                       ("image", ICON["image"], "Photo", self.add_image_dialog),
                                       ("emoji", ICON["emoji"], "Emoji", lambda: win.emoji_picker.open()),
                                       ("shape", ICON["shape"], "Shape", lambda: win.shape_picker.open()),
                                       ("bg", ICON["bg"], "Backdrop", lambda: self.select(None))):
            t = ToolTile(glyph, text)
            t.clicked.connect(slot)
            rl.addWidget(t, 0, Qt.AlignmentFlag.AlignHCenter)
            self.tools[key] = t
        rl.addStretch()
        prev = ToolTile(ICON["preview"], "Preview")
        prev.clicked.connect(lambda: win.preview.open())
        rl.addWidget(prev, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addWidget(rail)

        # center
        center = QVBoxLayout()
        center.setSpacing(10)
        bar = GlassCard(radius=22)
        bar.setFixedHeight(62)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 0, 12, 0)
        bl.setSpacing(8)
        home = IconButton(ICON["back"], "Back to start", 40)
        home.clicked.connect(win.leave_editor)
        bl.addWidget(home)
        self.name_edit = QLineEdit("Untitled")
        self.name_edit.setFixedSize(250, 40)
        self.name_edit.setPlaceholderText("Project name")
        self.name_edit.editingFinished.connect(self._renamed)
        win.register_edit(self.name_edit)
        bl.addWidget(self.name_edit)
        self.size_label = Label("", 9.2, QFont.Weight.Normal, 150)
        bl.addWidget(self.size_label)
        bl.addStretch()
        self.undo_btn = IconButton(ICON["undo"], "Undo (Ctrl+Z)", 40)
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn = IconButton(ICON["redo"], "Redo (Ctrl+Y)", 40)
        self.redo_btn.clicked.connect(self.redo)
        bl.addWidget(self.undo_btn)
        bl.addWidget(self.redo_btn)
        bl.addSpacing(6)
        save = PillButton("Save", False, 100, 42, size=9.8, glyph=ICON["save"])
        save.clicked.connect(lambda: self.save())
        bl.addWidget(save)
        export = PillButton("Export", True, 120, 42, size=9.8, glyph=ICON["download"])
        export.clicked.connect(lambda: win.exporter.open())
        bl.addWidget(export)
        center.addWidget(bar)
        self.canvas = CanvasView(self)
        center.addWidget(self.canvas, 1)
        root.addLayout(center, 1)

        # right panel
        side = GlassCard(radius=24)
        side.setFixedWidth(340)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(18, 16, 8, 14)
        sl.setSpacing(10)
        self.side_title = Label("Background", 14, QFont.Weight.Bold)
        sl.addWidget(self.side_title)
        self.props_scroll = QScrollArea()
        self.props_scroll.setWidgetResizable(True)
        self.props_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.props_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.props_scroll.viewport().setAutoFillBackground(False)
        self.panel = PropsPanel(self)
        self.props_scroll.setWidget(self.panel)
        sl.addWidget(self.props_scroll, 1)
        self.layers = LayersList(self)
        self.layers.setFixedHeight(232)
        sl.addWidget(self.layers)
        root.addWidget(side)

    # ---------------------------------------------------------------- state
    def layer_by_id(self, lid):
        if lid is None:
            return None
        return next((l for l in self.doc["layers"] if l["id"] == lid), None)

    def sel(self):
        return self.layer_by_id(self.sel_id)

    def load(self, doc, name="Untitled", path=None):
        self.doc = doc
        self.cache = D.SpriteCache()
        self.sel_id = None
        self.undo_stack, self.redo_stack = [], []
        self.last = D.snapshot(doc)
        self.path = path
        self.dirty = False
        self.name_edit.setText(name)
        self.size_label.setText(f"{doc['w']} x {doc['h']}")
        self.refresh_all()

    def refresh_all(self):
        self.canvas.invalidate()
        self.layers.refresh()
        self.panel.rebuild()
        self._side_title()
        self._sync_undo()

    def _side_title(self):
        l = self.sel()
        if l is None:
            self.side_title.setText("Background")
        else:
            self.side_title.setText({"text": "Text", "image": "Image", "shape": "Shape"}[l["kind"]])

    def _sync_undo(self):
        self.undo_btn.set_enabled(bool(self.undo_stack))
        self.redo_btn.set_enabled(bool(self.redo_stack))

    def select(self, lid):
        if lid == self.sel_id and lid is not None:
            return
        self.sel_id = lid
        self.layers.refresh()
        self.panel.rebuild()
        self._side_title()
        self.canvas.update()

    def set_prop(self, key, val):
        t = self.sel() or self.doc["bg"]
        t[key] = val
        self.canvas.invalidate()

    def commit(self, refresh_panel=False):
        self.undo_stack.append(self.last)
        if len(self.undo_stack) > 100:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self.last = D.snapshot(self.doc)
        self.dirty = True
        self.cache.prune(self.doc)
        self.layers.refresh()
        self._sync_undo()
        if refresh_panel:
            self.panel.rebuild()
        self.canvas.invalidate()

    def _apply(self, state):
        self.doc = D.snapshot(state)
        self.last = D.snapshot(state)
        if self.layer_by_id(self.sel_id) is None:
            self.sel_id = None
        self.dirty = True
        self.refresh_all()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(D.snapshot(self.doc))
        self._apply(self.undo_stack.pop())

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(D.snapshot(self.doc))
        self._apply(self.redo_stack.pop())

    def _renamed(self):
        if not self.name_edit.text().strip():
            self.name_edit.setText("Untitled")
        self.dirty = True

    # ---------------------------------------------------------------- adding
    def _add(self, l, at=None):
        if at is not None:
            l["x"], l["y"] = at.x(), at.y()
        else:
            l["x"], l["y"] = self.doc["w"] / 2, self.doc["h"] / 2
        self.doc["layers"].append(l)
        self.sel_id = l["id"]
        self.commit()
        self.panel.rebuild()
        self._side_title()

    def add_text(self):
        k = min(self.doc["w"] / 1280, self.doc["h"] / 720)
        l = D.text_layer("YOUR TEXT", size=round(120 * k))
        self._add(l)
        QTimer.singleShot(50, self.panel.focus_text)

    def add_image(self, img, name="Photo", at=None):
        if img is None or img.isNull():
            self.win.toast("That file could not be opened as an image.")
            return
        l = D.image_layer(img, name)
        l["scale"] = min(self.doc["h"] * 0.7 / img.height(), self.doc["w"] * 0.7 / img.width())
        self._add(l, at)

    def add_image_file(self, path, at=None):
        self.add_image(load_image_file(path), Path(path).stem[:30] or "Photo", at)

    def add_image_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self.win, "Add photos", str(Path.home() / "Pictures"), IMAGE_FILTER)
        for f in files:
            self.add_image_file(f)

    def add_emoji(self, ch):
        img = D.emoji_image(ch)
        l = D.image_layer(img, f"Emoji {ch}", outline=8.0)
        l["scale"] = self.doc["h"] * 0.28 / img.height()
        self._add(l)

    def add_shape(self, key):
        l = D.shape_layer(key)
        k = min(self.doc["w"] / 1280, self.doc["h"] / 720)
        l["scale"] = k
        self._add(l)

    def paste(self):
        img = QGuiApplication.clipboard().image()
        if not img.isNull():
            self.add_image(D.to_fmt(img), "Pasted image")
        elif self.clip_layer:
            c = D.copy_layer(self.clip_layer)
            c["x"] += 24
            c["y"] += 24
            self.doc["layers"].append(c)
            self.sel_id = c["id"]
            self.commit(refresh_panel=True)
            self._side_title()

    # ---------------------------------------------------------------- layer ops
    def delete(self):
        l = self.sel()
        if not l:
            return
        self.doc["layers"].remove(l)
        self.sel_id = None
        self.commit(refresh_panel=True)
        self._side_title()

    def duplicate(self):
        l = self.sel()
        if not l:
            return
        c = D.copy_layer(l)
        c["x"] += 24
        c["y"] += 24
        i = self.doc["layers"].index(l)
        self.doc["layers"].insert(i + 1, c)
        self.sel_id = c["id"]
        self.commit(refresh_panel=True)

    def move_layer(self, d):
        l = self.sel()
        if not l:
            return
        L = self.doc["layers"]
        i = L.index(l)
        j = max(0, min(len(L) - 1, i + d))
        if i != j:
            L.insert(j, L.pop(i))
            self.commit()

    def toggle_layer(self, lid, key):
        l = self.layer_by_id(lid)
        if l:
            l[key] = not l.get(key, key == "visible")
            self.commit()
            self.canvas.update()

    def center_layer(self):
        l = self.sel()
        if l:
            l["x"], l["y"] = self.doc["w"] / 2, self.doc["h"] / 2
            self.commit()

    def rename_layer(self):
        l = self.sel()
        if l:
            self.win.renamer.open_for(l.get("name", ""))

    def nudge(self, dx, dy):
        l = self.sel()
        if l and not l.get("locked"):
            l["x"] += dx
            l["y"] += dy
            self.canvas.invalidate()
            self._nudge_timer()

    def _nudge_timer(self):
        if not hasattr(self, "_nt"):
            self._nt = QTimer(self)
            self._nt.setSingleShot(True)
            self._nt.setInterval(400)
            self._nt.timeout.connect(self.commit)
        self._nt.start()

    # ---------------------------------------------------------------- images
    def replace_image(self):
        l = self.sel()
        if not l or l["kind"] != "image":
            return
        f, _ = QFileDialog.getOpenFileName(self.win, "Replace image", str(Path.home() / "Pictures"), IMAGE_FILTER)
        if not f:
            return
        img = load_image_file(f)
        if img is None:
            self.win.toast("That file could not be opened as an image.")
            return
        shown_h = l["img"].height() * l["scale"]
        l["img"] = l["src"] = img
        l["scale"] = shown_h / img.height()
        l["name"] = Path(f).stem[:30]
        self.commit(refresh_panel=True)

    def restore_image(self):
        l = self.sel()
        if l and l["kind"] == "image" and l.get("src") is not None:
            shown_h = l["img"].height() * l["scale"]
            l["img"] = l["src"]
            l["scale"] = shown_h / max(1, l["img"].height()) * 1.0
            self.commit(refresh_panel=True)

    def cut_out(self):
        l = self.sel()
        if not l or l["kind"] != "image":
            return
        self.win.toast("Removing the background...", 1200)
        QTimer.singleShot(60, self._do_cut)

    def _do_cut(self):
        l = self.sel()
        if not l:
            return
        src = l["img"]
        out, method = D.remove_background(src, l.get("cut_tol", 40))
        if out is None:
            self.win.toast("No plain background found around the edges. Try a higher cut-out strength.")
            return
        box = D.alpha_box(out)
        if not box:
            self.win.toast("That removed everything. Try a lower cut-out strength.")
            return
        x0, y0, x1, y1 = box
        m = 2
        x0, y0 = max(0, x0 - m), max(0, y0 - m)
        x1, y1 = min(out.width() - 1, x1 + m), min(out.height() - 1, y1 + m)
        crop = out.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)
        # keep the subject where it was: shift the layer center by the crop offset
        dx = (x0 + crop.width() / 2 - out.width() / 2) * l["scale"]
        dy = (y0 + crop.height() / 2 - out.height() / 2) * l["scale"]
        if l.get("flip"):
            dx = -dx
        a = math.radians(l["rot"])
        l["x"] += dx * math.cos(a) - dy * math.sin(a)
        l["y"] += dx * math.sin(a) + dy * math.cos(a)
        l["img"] = crop
        if l.get("outline", 0) == 0:
            l["outline"] = 10.0
        self.commit(refresh_panel=True)
        self.win.toast("Background removed" + (" with AI." if method == "ai" else ". Added a white sticker outline."))

    def choose_bg_image(self):
        f, _ = QFileDialog.getOpenFileName(self.win, "Background photo", str(Path.home() / "Pictures"), IMAGE_FILTER)
        if not f:
            return
        img = load_image_file(f)
        if img is None:
            self.win.toast("That file could not be opened as an image.")
            return
        self.doc["bg"]["img"] = img
        self.doc["bg"]["mode"] = "image"
        self.commit(refresh_panel=True)

    # ---------------------------------------------------------------- files
    def project_name(self):
        return self.name_edit.text().strip() or "Untitled"

    def save(self, as_new=False, then=None):
        path = self.path
        if as_new or not path:
            folder = Path.home() / "Documents" / "Thumbnail Studio"
            folder.mkdir(parents=True, exist_ok=True)
            safe = "".join(c for c in self.project_name() if c not in '\\/:*?"<>|').strip() or "Untitled"
            path, _ = QFileDialog.getSaveFileName(self.win, "Save project", str(folder / f"{safe}.thumb"),
                                                  "Thumbnail Studio project (*.thumb)")
            if not path:
                return False
        import json
        try:
            data = D.doc_to_json(self.doc, self.cache, self.project_name())
            Path(path).write_text(json.dumps(data), "utf-8")
        except OSError as e:
            self.win.toast(f"Could not save: {e}")
            return False
        self.path = path
        self.dirty = False
        self.win.add_recent(path)
        self.win.toast("Project saved")
        if then:
            then()
        return True

    # ---------------------------------------------------------------- keys
    def keyPressEvent(self, e):
        mods = e.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        k = e.key()
        step = 10 if shift else 1
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete()
        elif ctrl and k == Qt.Key.Key_Z:
            self.redo() if shift else self.undo()
        elif ctrl and k == Qt.Key.Key_Y:
            self.redo()
        elif ctrl and k == Qt.Key.Key_D:
            self.duplicate()
        elif ctrl and k == Qt.Key.Key_C:
            l = self.sel()
            if l:
                self.clip_layer = dict(l)
                QGuiApplication.clipboard().clear()
                self.win.toast("Layer copied. Ctrl+V to paste.")
        elif ctrl and k == Qt.Key.Key_V:
            self.paste()
        elif k == Qt.Key.Key_Left:
            self.nudge(-step, 0)
        elif k == Qt.Key.Key_Right:
            self.nudge(step, 0)
        elif k == Qt.Key.Key_Up:
            self.nudge(0, -step)
        elif k == Qt.Key.Key_Down:
            self.nudge(0, step)
        elif k == Qt.Key.Key_Escape:
            self.select(None)
        elif ctrl and k == Qt.Key.Key_BracketRight:
            self.move_layer(1)
        elif ctrl and k == Qt.Key.Key_BracketLeft:
            self.move_layer(-1)
        else:
            super().keyPressEvent(e)

    def restyle(self, ink_c):
        self.props_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }" + scroll_style(ink_c))
        self.layers.restyle(ink_c)
