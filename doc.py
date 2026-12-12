"""
The thumbnail document: background + layers (text, image, shape), rendering with outlines,
shadows and glow, hit testing, background removal, templates and project files.

A document is a plain dict: {"w", "h", "bg": {...}, "layers": [layer dicts]}.
Layer positions are in document pixels (x, y = center), rot in degrees, scale is uniform.
"""
import base64
import itertools
import json
import math
import random
from array import array
from collections import deque

from PySide6.QtCore import Qt, QRectF, QPointF, QBuffer, QByteArray, QIODevice
from PySide6.QtGui import (QImage, QPainter, QColor, QLinearGradient, QRadialGradient, QPen, QBrush, QFont,
                           QFontMetricsF, QPainterPath, QTransform, QFontDatabase)

FMT = QImage.Format.Format_ARGB32_Premultiplied
_ids = itertools.count(1)

SIZES = [("YouTube", "1280 x 720", 1280, 720), ("Shorts / TikTok", "1080 x 1920", 1080, 1920),
         ("Square", "1080 x 1080", 1080, 1080), ("Full HD", "1920 x 1080", 1920, 1080)]

FONT_CHOICES = ["Impact", "Arial Black", "Segoe UI Black", "Bahnschrift", "Segoe UI Variable Display",
                "Franklin Gothic Medium", "Comic Sans MS", "Georgia", "Verdana", "Trebuchet MS",
                "Segoe Print", "Consolas", "Arial"]

SHAPES = [("rect", "Box"), ("round", "Rounded"), ("pill", "Pill"), ("ellipse", "Circle"), ("ring", "Ring"),
          ("arrow", "Arrow"), ("burst", "Burst"), ("star", "Star")]

EMOJIS = ["😱", "🤯", "😂", "😭", "😡", "🥶", "🤑", "😍", "🤔", "😎", "💀", "👀", "🔥", "💯", "❗", "❓",
          "⚠️", "✅", "❌", "💰", "💎", "🏆", "⭐", "🎉", "💥", "⚡", "❤️", "👑", "🚀", "🎮", "📈", "📉",
          "👉", "👈", "👆", "👇", "🙏", "👍", "👎", "🤝", "🍕", "🎁"]

POS_KEYS = {"id", "name", "x", "y", "rot", "opacity", "visible", "locked", "shadow", "shadow_dist", "glow",
            "cut_tol"}


def new_id():
    return next(_ids)


def available_fonts():
    fams = set(QFontDatabase.families())
    return [f for f in FONT_CHOICES if f in fams] or ["Arial"]


# ================================================================= layer factories
COMMON = {"x": 640.0, "y": 360.0, "rot": 0.0, "scale": 1.0, "opacity": 1.0, "visible": True, "locked": False,
          "shadow": 0.55, "shadow_dist": 10.0, "shadow_blur": 14.0, "glow": 0.0, "glow_color": "#fde047",
          "glow_size": 22.0}


def _layer(kind, name, **kw):
    l = dict(COMMON)
    l.update(kind=kind, name=name, id=new_id())
    l.update(kw)
    return l


def text_layer(text="YOUR TEXT", **kw):
    base = dict(text=text, font="Impact", size=120.0, bold=False, italic=False, caps=True, color="#ffffff",
                gradient=False, color2="#fde047", outline=9.0, outline_color="#000000", outline2=0.0,
                outline2_color="#ffffff", spacing=0.0, line=0.92, align="center")
    base.update(kw)
    return _layer("text", base.pop("name", "Text"), **base)


def image_layer(img, name="Image", **kw):
    base = dict(img=img, src=img, outline=0.0, outline_color="#ffffff", corner=0.0, bright=0.0, color=0.0,
                pop=0.0, flip=False, cut_tol=40.0)
    base.update(kw)
    return _layer("image", name, **base)


def shape_layer(shape="round", **kw):
    names = dict(SHAPES)
    base = dict(shape=shape, w=320.0, h=200.0, color="#ef4444", gradient=False, color2="#f97316", outline=0.0,
                outline_color="#000000", thick=26.0, points=14)
    if shape == "arrow":
        base.update(w=300.0, h=150.0, outline=7.0)
    elif shape in ("ellipse", "ring"):
        base.update(w=260.0, h=260.0)
    elif shape in ("burst", "star"):
        base.update(w=300.0, h=300.0, color="#fde047", outline=8.0)
    elif shape == "pill":
        base.update(w=360.0, h=110.0)
    base.update(kw)
    return _layer("shape", base.pop("name", names.get(shape, "Shape")), **base)


def default_bg():
    return {"mode": "gradient", "c1": "#f97316", "c2": "#db2777", "angle": 135.0, "img": None, "blur": 0.0,
            "darken": 0.0, "rays": 0.0, "rays_color": "#ffffff", "rays_count": 18, "vignette": 0.35,
            "split": 50.0, "divider": True}


def new_doc(w=1280, h=720):
    return {"w": w, "h": h, "bg": default_bg(), "layers": []}


def snapshot(doc):
    return {"w": doc["w"], "h": doc["h"], "bg": dict(doc["bg"]), "layers": [dict(l) for l in doc["layers"]]}


def copy_layer(l):
    c = dict(l)
    c["id"] = new_id()
    return c


# ================================================================= image helpers
def to_fmt(img):
    return img if img.format() == FMT else img.convertToFormat(FMT)


def silhouette(img, color):
    out = QImage(img.size(), FMT)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawImage(0, 0, img)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), QColor(color))
    p.end()
    return out


def blur(img, radius):
    """Cheap soft blur: shrink, then scale back up smoothly (twice for a rounder falloff)."""
    if radius < 1 or img.isNull():
        return img
    f = max(1.0, radius / 1.6)
    w, h = img.width(), img.height()
    sw, sh = max(1, int(w / f)), max(1, int(h / f))
    small = img.scaled(sw, sh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    mid = small.scaled(max(1, sw * 2), max(1, sh * 2), Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    mid = mid.scaled(max(1, sw), max(1, sh), Qt.AspectRatioMode.IgnoreAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)
    return mid.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def alpha_box(img):
    """Bounding box (x0, y0, x1, y1) of non-transparent pixels, or None."""
    a = img.convertToFormat(QImage.Format.Format_ARGB32)
    w, h, bpl = a.width(), a.height(), a.bytesPerLine()
    data = bytes(a.constBits())
    top, bottom, left, right = None, None, w, -1
    for y in range(h):
        alpha = data[y * bpl + 3: y * bpl + w * 4: 4]
        stripped = alpha.lstrip(b"\x00")
        if not stripped:
            continue
        if top is None:
            top = y
        bottom = y
        lead = len(alpha) - len(stripped)
        trail = len(alpha) - len(alpha.rstrip(b"\x00"))
        left = min(left, lead)
        right = max(right, w - 1 - trail)
    if top is None:
        return None
    return left, top, right, bottom


def crop_alpha(img, margin=2):
    box = alpha_box(img)
    if not box:
        return img
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0 - margin), max(0, y0 - margin)
    x1, y1 = min(img.width() - 1, x1 + margin), min(img.height() - 1, y1 + margin)
    return img.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)


def emoji_image(ch, px=360):
    s = int(px * 1.5)
    img = QImage(s, s, FMT)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    f = QFont("Segoe UI Emoji")
    f.setPixelSize(px)
    p.setFont(f)
    p.drawText(QRectF(0, 0, s, s), Qt.AlignmentFlag.AlignCenter, ch)
    p.end()
    return crop_alpha(img, 4)


def placeholder_person(c1="#94a3b8", c2="#475569"):
    """A friendly 'your photo here' silhouette with a transparent background."""
    w, h = 520, 640
    img = QImage(w, h, FMT)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    body = QPainterPath()
    body.moveTo(20, h)
    body.cubicTo(20, 470, 120, 400, w / 2, 400)
    body.cubicTo(w - 120, 400, w - 20, 470, w - 20, h)
    body.closeSubpath()
    neck = QPainterPath()
    neck.addRoundedRect(QRectF(w / 2 - 55, 300, 110, 130), 40, 40)
    head = QPainterPath()
    head.addEllipse(QRectF(w / 2 - 130, 60, 260, 290))
    p.drawPath(body.united(neck).united(head))
    p.setPen(QColor(255, 255, 255, 230))
    f = QFont("Segoe UI Variable Display")
    f.setPixelSize(30)
    f.setWeight(QFont.Weight.Bold)
    p.setFont(f)
    p.drawText(QRectF(0, 500, w, 50), Qt.AlignmentFlag.AlignCenter, "YOUR PHOTO")
    f.setPixelSize(19)
    f.setWeight(QFont.Weight.Normal)
    p.setFont(f)
    p.drawText(QRectF(0, 542, w, 40), Qt.AlignmentFlag.AlignCenter, "click Replace image")
    p.end()
    return img


def adjust_image(img, bright, color, pop):
    """Brightness (-1..1), color (-1 grey .. 1 vivid), pop (0..1 punchy contrast)."""
    out = to_fmt(img).copy()
    if not (bright or color or pop):
        return out
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    if color < 0:
        grey = img.convertToFormat(QImage.Format.Format_Grayscale8)
        p.setOpacity(min(1.0, -color))
        p.drawImage(0, 0, grey)
    if pop > 0 or color > 0:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
        p.setOpacity(min(1.0, pop * 0.8 + max(0.0, color) * 0.5))
        p.drawImage(0, 0, img)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    if bright:
        p.setOpacity(min(1.0, abs(bright) * 0.6))
        p.fillRect(out.rect(), QColor("#ffffff") if bright > 0 else QColor("#000000"))
    p.end()
    # SourceAtop/Overlay keep alpha, but Overlay can lift transparent edges: restore the alpha mask
    if img.hasAlphaChannel():
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, img)
        p.end()
    return out


def remove_background(img, tolerance=40):
    """Cut the subject out. Uses the rembg AI model when installed, else a smart flood fill
    from the edges (works best on plain or softly lit backgrounds). Returns (image, method)."""
    try:
        from rembg import remove  # optional, heavy
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        out = QImage()
        out.loadFromData(remove(bytes(ba)))
        if not out.isNull():
            return to_fmt(out), "ai"
    except Exception:
        pass
    src = img.convertToFormat(QImage.Format.Format_ARGB32)
    k = min(1.0, 460 / max(src.width(), src.height()))
    W, H = max(2, int(src.width() * k)), max(2, int(src.height() * k))
    small = src.scaled(W, H, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_ARGB32)
    bpl = small.bytesPerLine()
    data = bytes(small.constBits())
    n = W * H
    R, G, B, A = array("B", bytes(n)), array("B", bytes(n)), array("B", bytes(n)), array("B", bytes(n))
    for y in range(H):
        row = data[y * bpl: y * bpl + W * 4]
        o = y * W
        B[o:o + W] = array("B", row[0::4])
        G[o:o + W] = array("B", row[1::4])
        R[o:o + W] = array("B", row[2::4])
        A[o:o + W] = array("B", row[3::4])
    bg = bytearray(n)
    seed = array("i", [0]) * n
    q = deque()
    top = list(range(W))
    left = [y * W for y in range(H)]
    right = [y * W + W - 1 for y in range(H)]
    bottom = [n - W + i for i in range(W)]

    def median(ids):
        return tuple(sorted(c[i] for i in ids)[len(ids) // 2] for c in (R, G, B))
    refs = [median(top), median(left), median(right)]
    near = (tolerance * 1.6) ** 2 * 3

    def bg_like(i):
        if A[i] < 20:
            return True
        return any((R[i] - r) ** 2 + (G[i] - g) ** 2 + (B[i] - b) ** 2 < near for r, g, b in refs)
    # the subject often touches the bottom (or a side) edge: only seed from edge pixels that look like backdrop
    for i in top + left + right + bottom:
        if not bg[i] and bg_like(i):
            bg[i] = 1
            seed[i] = i
            q.append(i)
    local = (tolerance * 0.45) ** 2 * 3
    glob = (tolerance * 2.2) ** 2 * 3
    while q:
        i = q.popleft()
        s = seed[i]
        r0, g0, b0 = R[s], G[s], B[s]
        r1, g1, b1 = R[i], G[i], B[i]
        x = i % W
        for j in (i - W if i >= W else -1, i + W if i + W < n else -1,
                  i - 1 if x > 0 else -1, i + 1 if x < W - 1 else -1):
            if j < 0 or bg[j]:
                continue
            if A[j] < 20:
                bg[j] = 1
                seed[j] = s
                q.append(j)
                continue
            r, g, b = R[j], G[j], B[j]
            dl = (r - r1) ** 2 + (g - g1) ** 2 + (b - b1) ** 2
            if dl > local:
                continue
            dg = (r - r0) ** 2 + (g - g0) ** 2 + (b - b0) ** 2
            if dg > glob:
                continue
            bg[j] = 1
            seed[j] = s
            q.append(j)
    if sum(bg) > n * 0.97:
        return None, "none"
    mask_bytes = bytes(0 if v else 255 for v in bg)
    mask = QImage(mask_bytes, W, H, W, QImage.Format.Format_Alpha8).copy()
    full = mask.scaled(src.width(), src.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    out = to_fmt(img).copy()
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawImage(0, 0, full)
    p.end()
    return out, "flood"


# ================================================================= geometry of content
def text_path(l):
    font = QFont(l["font"])
    font.setPixelSize(max(4, int(round(l["size"] * l["scale"]))))
    if l.get("bold"):
        font.setWeight(QFont.Weight.Black)
    font.setItalic(bool(l.get("italic")))
    if l.get("spacing"):
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, l["spacing"] * l["scale"])
    text = l.get("text", "") or ""
    if l.get("caps"):
        text = text.upper()
    lines = text.split("\n")
    fm = QFontMetricsF(font)
    lh = fm.height() * l.get("line", 1.0)
    widths = [fm.horizontalAdvance(t) for t in lines]
    maxw = max(widths) if widths else 0
    total = lh * (len(lines) - 1) + fm.ascent() + fm.descent()
    y0 = -total / 2 + fm.ascent()
    path = QPainterPath()
    for i, (t, w) in enumerate(zip(lines, widths)):
        if l.get("align") == "left":
            x = -maxw / 2
        elif l.get("align") == "right":
            x = maxw / 2 - w
        else:
            x = -w / 2
        path.addText(x, y0 + i * lh, font, t)
    return path


def star_path(w, h, points, inner, jitter, seed):
    rng = random.Random(seed)
    path = QPainterPath()
    n = max(3, int(points)) * 2
    for i in range(n):
        a = -math.pi / 2 + i * 2 * math.pi / n
        k = 1.0 if i % 2 == 0 else inner
        if jitter:
            k *= 1 + rng.uniform(-jitter, jitter)
        pt = QPointF(math.cos(a) * w / 2 * k, math.sin(a) * h / 2 * k)
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def shape_path(l):
    w, h = l["w"] * l["scale"], l["h"] * l["scale"]
    r = QRectF(-w / 2, -h / 2, w, h)
    s = l["shape"]
    path = QPainterPath()
    if s == "rect":
        path.addRect(r)
    elif s == "round":
        rad = min(w, h) * 0.22
        path.addRoundedRect(r, rad, rad)
    elif s == "pill":
        path.addRoundedRect(r, min(w, h) / 2, min(w, h) / 2)
    elif s == "ellipse":
        path.addEllipse(r)
    elif s == "ring":
        t = min(l.get("thick", 26) * l["scale"], min(w, h) / 2 - 1)
        path.addEllipse(r)
        inner = QPainterPath()
        inner.addEllipse(r.adjusted(t, t, -t, -t))
        path = path.subtracted(inner)
    elif s == "arrow":
        shaft = h * 0.40
        head = min(w * 0.45, h * 0.95)
        path.moveTo(-w / 2, -shaft / 2)
        path.lineTo(w / 2 - head, -shaft / 2)
        path.lineTo(w / 2 - head, -h / 2)
        path.lineTo(w / 2, 0)
        path.lineTo(w / 2 - head, h / 2)
        path.lineTo(w / 2 - head, shaft / 2)
        path.lineTo(-w / 2, shaft / 2)
        path.closeSubpath()
    elif s == "burst":
        path = star_path(w, h, l.get("points", 14), 0.70, 0.12, int(l.get("points", 14)) * 7 + 3)
    elif s == "star":
        path = star_path(w, h, 5, 0.45, 0, 0)
    else:
        path.addRect(r)
    return path


# ================================================================= sprites (cached renders)
class Sprite:
    def __init__(self, img, rect, bounds):
        self.img, self.rect, self.bounds = img, rect, bounds
        self._shadow = {}
        self._glow = {}

    def shadow(self, radius):
        key = round(radius)
        if key not in self._shadow:
            self._shadow = {key: blur(silhouette(self.img, "#000000"), radius)}
        return self._shadow[key]

    def glow(self, radius, color):
        key = (round(radius), color)
        if key not in self._glow:
            self._glow = {key: blur(silhouette(self.img, color), radius)}
        return self._glow[key]


def layer_key(l, with_scale=True):
    out = []
    for k in sorted(l):
        if k in POS_KEYS or (k == "scale" and not with_scale):
            continue
        v = l[k]
        if isinstance(v, QImage):
            v = v.cacheKey()
        out.append((k, v))
    return tuple(out)


def _pad(l):
    return int(max(l.get("shadow_blur", 0), l.get("glow_size", 0)) * 1.6 + 8)


def build_text(l):
    path = text_path(l)
    sc = l["scale"]
    o1, o2 = max(0.0, l.get("outline", 0)) * sc, max(0.0, l.get("outline2", 0)) * sc
    tb = path.boundingRect()
    if tb.isEmpty():
        tb = QRectF(-60 * sc, -30 * sc, 120 * sc, 60 * sc)
    bounds = tb.adjusted(-(o1 + o2), -(o1 + o2), o1 + o2, o1 + o2)
    pad = _pad(l)
    rect = bounds.adjusted(-pad, -pad, pad, pad)
    img = QImage(max(1, int(math.ceil(rect.width()))), max(1, int(math.ceil(rect.height()))), FMT)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(-rect.left(), -rect.top())
    if o2 > 0:
        p.strokePath(path, QPen(QColor(l["outline2_color"]), 2 * (o1 + o2), Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if o1 > 0:
        p.strokePath(path, QPen(QColor(l["outline_color"]), 2 * o1, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if l.get("gradient"):
        g = QLinearGradient(QPointF(0, tb.top()), QPointF(0, tb.bottom()))
        g.setColorAt(0, QColor(l["color"]))
        g.setColorAt(1, QColor(l["color2"]))
        brush = QBrush(g)
    else:
        brush = QBrush(QColor(l["color"]))
    p.fillPath(path, brush)
    p.end()
    return Sprite(img, rect, bounds)


def build_shape(l):
    path = shape_path(l)
    sc = l["scale"]
    o = max(0.0, l.get("outline", 0)) * sc
    sb = path.boundingRect()
    bounds = sb.adjusted(-o, -o, o, o)
    pad = _pad(l)
    rect = bounds.adjusted(-pad, -pad, pad, pad)
    img = QImage(max(1, int(math.ceil(rect.width()))), max(1, int(math.ceil(rect.height()))), FMT)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(-rect.left(), -rect.top())
    if o > 0:
        p.strokePath(path, QPen(QColor(l["outline_color"]), 2 * o, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if l.get("gradient"):
        g = QLinearGradient(QPointF(0, sb.top()), QPointF(0, sb.bottom()))
        g.setColorAt(0, QColor(l["color"]))
        g.setColorAt(1, QColor(l["color2"]))
        p.fillPath(path, QBrush(g))
    else:
        p.fillPath(path, QColor(l["color"]))
    p.end()
    return Sprite(img, rect, bounds)


def build_image(l):
    src = l["img"]
    sc = l["scale"]
    w, h = max(1, int(round(src.width() * sc))), max(1, int(round(src.height() * sc)))
    pic = src.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    pic = to_fmt(pic)
    if l.get("flip"):
        pic = pic.flipped(Qt.Orientation.Horizontal)
    pic = adjust_image(pic, l.get("bright", 0), l.get("color", 0), l.get("pop", 0))
    corner = l.get("corner", 0)
    if corner > 0:
        rounded = QImage(pic.size(), FMT)
        rounded.fill(Qt.GlobalColor.transparent)
        p = QPainter(rounded)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        rad = min(w, h) / 2 * min(1.0, corner / 100)
        clip.addRoundedRect(QRectF(0, 0, w, h), rad, rad)
        p.setClipPath(clip)
        p.drawImage(0, 0, pic)
        p.end()
        pic = rounded
    o = max(0.0, l.get("outline", 0))
    bounds = QRectF(-w / 2 - o, -h / 2 - o, w + 2 * o, h + 2 * o)
    pad = _pad(l)
    rect = bounds.adjusted(-pad, -pad, pad, pad)
    img = QImage(max(1, int(math.ceil(rect.width()))), max(1, int(math.ceil(rect.height()))), FMT)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    ox, oy = -rect.left() - w / 2, -rect.top() - h / 2
    if o > 0:
        sil = silhouette(pic, l["outline_color"])
        # firm up soft (semi-transparent) edges so the outline is solid instead of dotted
        sp = QPainter(sil)
        for _ in range(3):
            sp.drawImage(0, 0, sil)
        sp.end()
        steps = max(16, int(o * 3))
        for ring in (1.0, 0.66, 0.33):
            rr = o * ring
            for i in range(steps):
                a = i * 2 * math.pi / steps
                p.drawImage(QPointF(ox + math.cos(a) * rr, oy + math.sin(a) * rr), sil)
    p.drawImage(QPointF(ox, oy), pic)
    p.end()
    return Sprite(img, rect, bounds)


class SpriteCache:
    def __init__(self):
        self.items = {}      # id -> (key, Sprite)
        self.bg = {}

    def get(self, l, stale_ok=False):
        key = layer_key(l)
        hit = self.items.get(l["id"])
        if hit and hit[0] == key:
            return hit[1]
        if stale_ok and hit and l["kind"] == "image" and hit[2] == layer_key(l, False):
            # cheap preview while dragging a scale handle: stretch the old render
            old = hit[1]
            k = l["scale"] / max(1e-6, hit[3])
            s = Sprite(old.img, QRectF(old.rect.left() * k, old.rect.top() * k, old.rect.width() * k,
                                       old.rect.height() * k),
                       QRectF(old.bounds.left() * k, old.bounds.top() * k, old.bounds.width() * k,
                              old.bounds.height() * k))
            s._shadow, s._glow = old._shadow, old._glow
            return s
        kind = l["kind"]
        sp = build_text(l) if kind == "text" else build_shape(l) if kind == "shape" else build_image(l)
        self.items[l["id"]] = (key, sp, layer_key(l, False), l["scale"])
        return sp

    def prune(self, doc):
        ids = {l["id"] for l in doc["layers"]}
        for k in list(self.items):
            if k not in ids:
                del self.items[k]


# ================================================================= rendering
def draw_background(p, doc, cache):
    W, H = doc["w"], doc["h"]
    bg = doc["bg"]
    rect = QRectF(0, 0, W, H)
    c1, c2 = QColor(bg["c1"]), QColor(bg["c2"])
    mode = bg["mode"]
    p.setPen(Qt.PenStyle.NoPen)
    if mode == "gradient":
        a = math.radians(bg.get("angle", 135))
        dx, dy = math.cos(a), math.sin(a)
        half = (abs(dx) * W + abs(dy) * H) / 2
        g = QLinearGradient(QPointF(W / 2 - dx * half, H / 2 - dy * half), QPointF(W / 2 + dx * half, H / 2 + dy * half))
        g.setColorAt(0, c1)
        g.setColorAt(1, c2)
        p.fillRect(rect, g)
    elif mode == "radial":
        g = QRadialGradient(QPointF(W / 2, H / 2), max(W, H) * 0.72)
        g.setColorAt(0, c1)
        g.setColorAt(1, c2)
        p.fillRect(rect, g)
    elif mode == "split":
        p.fillRect(rect, c1)
        p.save()
        p.translate(W * bg.get("split", 50) / 100, H / 2)
        p.rotate(bg.get("angle", 0))
        big = max(W, H) * 3
        p.fillRect(QRectF(0, -big / 2, big, big), c2)
        if bg.get("divider"):
            p.fillRect(QRectF(-9, -big / 2, 18, big), QColor(0, 0, 0, 200))
            p.fillRect(QRectF(-5, -big / 2, 10, big), QColor("#ffffff"))
        p.restore()
    elif mode == "image" and isinstance(bg.get("img"), QImage) and not bg["img"].isNull():
        p.fillRect(rect, c1)
        key = (bg["img"].cacheKey(), W, H, round(bg.get("blur", 0)))
        pic = cache.bg.get(key)
        if pic is None:
            src = bg["img"]
            k = max(W / src.width(), H / src.height())
            sw, sh = int(math.ceil(src.width() * k)), int(math.ceil(src.height() * k))
            pic = src.scaled(sw, sh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pic = pic.copy((sw - W) // 2, (sh - H) // 2, W, H)
            pic = blur(to_fmt(pic), bg.get("blur", 0) * 0.6)
            cache.bg = {key: pic}
        p.drawImage(rect, pic)
        if bg.get("darken", 0) > 0:
            p.fillRect(rect, QColor(0, 0, 0, int(220 * bg["darken"])))
    else:
        p.fillRect(rect, c1)
    if bg.get("rays", 0) > 0:
        n = max(4, int(bg.get("rays_count", 18)))
        cx, cy = W / 2, H / 2
        rad = math.hypot(W, H)
        col = QColor(bg.get("rays_color", "#ffffff"))
        g = QRadialGradient(QPointF(cx, cy), rad * 0.6)
        g.setColorAt(0, QColor(col.red(), col.green(), col.blue(), int(150 * bg["rays"])))
        g.setColorAt(1, QColor(col.red(), col.green(), col.blue(), int(40 * bg["rays"])))
        path = QPainterPath()
        step = 2 * math.pi / n
        for i in range(0, n, 2):
            a0, a1 = i * step, (i + 1) * step
            path.moveTo(cx, cy)
            path.lineTo(cx + math.cos(a0) * rad, cy + math.sin(a0) * rad)
            path.lineTo(cx + math.cos(a1) * rad, cy + math.sin(a1) * rad)
            path.closeSubpath()
        p.fillPath(path, QBrush(g))
    if bg.get("vignette", 0) > 0:
        g = QRadialGradient(QPointF(W / 2, H / 2), math.hypot(W, H) / 2)
        g.setColorAt(0.45, QColor(0, 0, 0, 0))
        g.setColorAt(1, QColor(0, 0, 0, int(230 * bg["vignette"])))
        p.fillRect(rect, g)


def draw_layer(p, l, cache, stale_ok=False):
    if not l.get("visible", True):
        return
    sp = cache.get(l, stale_ok)
    op = clamp01(l.get("opacity", 1.0))
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if l.get("shadow", 0) > 0:
        d = l.get("shadow_dist", 10)
        p.save()
        p.translate(l["x"] + d * 0.45, l["y"] + d)
        p.rotate(l["rot"])
        p.setOpacity(op * min(1.0, l["shadow"]))
        p.drawImage(sp.rect, sp.shadow(l.get("shadow_blur", 14)))
        p.restore()
    p.translate(l["x"], l["y"])
    p.rotate(l["rot"])
    if l.get("glow", 0) > 0:
        gi = sp.glow(l.get("glow_size", 22), l.get("glow_color", "#fde047"))
        p.setOpacity(op * min(1.0, l["glow"]))
        p.drawImage(sp.rect, gi)
        if l["glow"] > 0.6:
            p.drawImage(sp.rect, gi)
    p.setOpacity(op)
    p.drawImage(sp.rect, sp.img)
    p.restore()


def clamp01(v):
    return max(0.0, min(1.0, v))


def render(p, doc, cache, stale_id=None):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setClipRect(QRectF(0, 0, doc["w"], doc["h"]))
    draw_background(p, doc, cache)
    for l in doc["layers"]:
        draw_layer(p, l, cache, stale_ok=(l["id"] == stale_id))
    p.restore()


def render_image(doc, cache, scale=1.0):
    img = QImage(max(1, int(doc["w"] * scale)), max(1, int(doc["h"] * scale)), FMT)
    img.fill(QColor("#000000"))
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(scale, scale)
    render(p, doc, cache)
    p.end()
    return img


# ================================================================= hit testing
def layer_transform(l):
    t = QTransform()
    t.translate(l["x"], l["y"])
    t.rotate(l["rot"])
    return t


def to_local(l, pt):
    inv, ok = layer_transform(l).inverted()
    return inv.map(pt)


def hit_layer(doc, cache, pt):
    for l in reversed(doc["layers"]):
        if not l.get("visible", True) or l.get("locked"):
            continue
        b = cache.get(l).bounds
        if b.adjusted(-6, -6, 6, 6).contains(to_local(l, pt)):
            return l
    return None


def readability(doc, cache):
    """Warnings for text that gets too small in a feed (thumbnail shown ~168 px wide)."""
    out = []
    k = 168 / doc["w"]
    for l in doc["layers"]:
        if l["kind"] != "text" or not l.get("visible", True) or not (l.get("text") or "").strip():
            continue
        lines = max(1, len(l["text"].split("\n")))
        line_h = cache.get(l).bounds.height() / lines
        px = line_h * k
        if px < 8:
            out.append((l, px))
    return out


# ================================================================= files
def img_to_b64(img, fmt="PNG", quality=-1):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, fmt, quality)
    return base64.b64encode(bytes(ba)).decode("ascii")


def b64_to_img(s):
    img = QImage()
    img.loadFromData(base64.b64decode(s))
    return to_fmt(img)


def image_bytes(img, fmt, quality=-1):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, fmt, quality)
    return bytes(ba)


def doc_to_json(doc, cache, name=""):
    images = {}

    def ref(img):
        if not isinstance(img, QImage) or img.isNull():
            return None
        key = str(img.cacheKey())
        if key not in images:
            images[key] = img_to_b64(img)
        return {"$img": key}

    layers = []
    for l in doc["layers"]:
        d = {k: (ref(v) if isinstance(v, QImage) else v) for k, v in l.items() if k != "id"}
        layers.append(d)
    bg = {k: (ref(v) if isinstance(v, QImage) else v) for k, v in doc["bg"].items()}
    preview = render_image(doc, cache, 360 / doc["w"])
    return {"app": "ThumbnailStudio", "version": 1, "name": name, "w": doc["w"], "h": doc["h"],
            "bg": bg, "layers": layers, "images": images, "preview": img_to_b64(preview, "JPG", 82)}


def doc_from_json(data):
    imgs = {k: b64_to_img(v) for k, v in data.get("images", {}).items()}

    def val(v):
        if isinstance(v, dict) and "$img" in v:
            return imgs.get(v["$img"])
        return v

    doc = new_doc(int(data.get("w", 1280)), int(data.get("h", 720)))
    doc["bg"].update({k: val(v) for k, v in data.get("bg", {}).items()})
    for d in data.get("layers", []):
        kind = d.get("kind")
        base = text_layer() if kind == "text" else shape_layer() if kind == "shape" else \
            image_layer(QImage()) if kind == "image" else None
        if base is None:
            continue
        base.update({k: val(v) for k, v in d.items()})
        base["id"] = new_id()
        if kind == "image" and (not isinstance(base.get("img"), QImage) or base["img"].isNull()):
            continue
        if kind == "image" and not isinstance(base.get("src"), QImage):
            base["src"] = base["img"]
        doc["layers"].append(base)
    return doc


def read_project(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if data.get("app") != "ThumbnailStudio":
        raise ValueError("This is not a Thumbnail Studio project.")
    return data


def read_preview(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return b64_to_img(data["preview"]), data.get("name", "")
    except Exception:
        return None, ""


# ================================================================= templates
def fit_doc(doc, l, frac_h=0.85):
    """Scale an image layer to a share of the canvas height."""
    l["scale"] = 720 * frac_h / l["img"].height()
    return l


def _scale_layout(doc, base_w=1280, base_h=720):
    """Templates are designed on 1280x720; move/scale them onto other canvas sizes."""
    W, H = doc["w"], doc["h"]
    if (W, H) == (base_w, base_h):
        return doc
    k = min(W / base_w, H / base_h)
    kx = ky = ks = k
    if H > W * 1.2:
        # tall canvas: bigger elements, pulled toward the middle, spread out vertically
        base = W / base_w
        kx, ky, ks = base * 0.9, base * 2.4, base * 1.6
    for l in doc["layers"]:
        l["x"] = W / 2 + (l["x"] - base_w / 2) * kx
        l["y"] = H / 2 + (l["y"] - base_h / 2) * ky
        l["scale"] *= ks
    return doc


def template_names():
    return ["Blank", "Shocked", "Versus", "Tutorial", "Before / After", "Top 10", "Gaming"]


def make_template(name, w=1280, h=720):
    doc = new_doc(w, h)
    bg = doc["bg"]
    L = doc["layers"]
    person = placeholder_person()
    if name == "Blank":
        bg.update(mode="gradient", c1="#4f46e5", c2="#db2777", angle=135, vignette=0.25)
        L.append(text_layer("YOUR TITLE", x=640, y=360, size=150, name="Title"))
    elif name == "Shocked":
        bg.update(mode="radial", c1="#fde047", c2="#ea580c", rays=0.8, rays_color="#ffffff", vignette=0.45)
        img = image_layer(person, "Your photo", x=930, y=430, outline=12, outline_color="#ffffff", shadow=0.6)
        L.append(fit_doc(doc, img, 0.95))
        L.append(text_layer("I CAN'T\nBELIEVE IT", x=390, y=330, size=150, color="#ffffff", outline=11,
                            outline_color="#000000", rot=-4, name="Title"))
        L.append(shape_layer("arrow", x=640, y=560, w=260, h=120, rot=-18, color="#ef4444", outline=8,
                             outline_color="#ffffff", name="Arrow"))
        L.append(image_layer(emoji_image("😱"), "Emoji", x=1160, y=120, scale=0.45, rot=12, outline=8))
    elif name == "Versus":
        bg.update(mode="split", c1="#2563eb", c2="#dc2626", angle=12, divider=True, vignette=0.35, rays=0.25)
        a = fit_doc(doc, image_layer(person, "Left photo", x=300, y=420, outline=10), 0.9)
        b = fit_doc(doc, image_layer(placeholder_person("#fca5a5", "#7f1d1d"), "Right photo", x=980, y=420,
                                     outline=10), 0.9)
        L += [a, b]
        L.append(shape_layer("burst", x=640, y=360, w=290, h=290, color="#fde047", outline=9, points=12,
                             name="VS burst"))
        L.append(text_layer("VS", x=640, y=362, size=150, color="#ef4444", outline=9, outline2=7,
                            outline2_color="#ffffff", rot=-6, name="VS"))
    elif name == "Tutorial":
        bg.update(mode="gradient", c1="#0f172a", c2="#1d4ed8", angle=120, vignette=0.4)
        L.append(fit_doc(doc, image_layer(person, "Your photo", x=1030, y=430, outline=0, shadow=0.7), 0.9))
        L.append(shape_layer("round", x=330, y=170, w=420, h=120, color="#22c55e", outline=0, name="Badge"))
        L.append(text_layer("BEGINNER", x=330, y=172, size=72, color="#ffffff", outline=0, shadow=0.3,
                            font="Arial Black", name="Badge text"))
        L.append(text_layer("HOW TO\nSTART IN\n5 MINUTES", x=380, y=440, size=104, color="#ffffff",
                            gradient=True, color2="#93c5fd", outline=7, align="left", name="Title"))
    elif name == "Before / After":
        bg.update(mode="split", c1="#475569", c2="#16a34a", angle=0, divider=True, vignette=0.3)
        L.append(fit_doc(doc, image_layer(placeholder_person("#cbd5e1", "#334155"), "Before photo", x=320, y=440,
                                          outline=8), 0.8))
        L.append(fit_doc(doc, image_layer(placeholder_person("#bbf7d0", "#14532d"), "After photo", x=960, y=440,
                                          outline=8), 0.8))
        L.append(shape_layer("pill", x=320, y=90, w=300, h=96, color="#0f172a", name="Before pill"))
        L.append(text_layer("BEFORE", x=320, y=92, size=64, outline=0, shadow=0, font="Arial Black",
                            name="Before"))
        L.append(shape_layer("pill", x=960, y=90, w=300, h=96, color="#fde047", name="After pill"))
        L.append(text_layer("AFTER", x=960, y=92, size=64, color="#14532d", outline=0, shadow=0,
                            font="Arial Black", name="After"))
    elif name == "Top 10":
        bg.update(mode="radial", c1="#a855f7", c2="#1e1b4b", rays=0.45, rays_color="#f0abfc", vignette=0.5)
        L.append(text_layer("TOP", x=420, y=200, size=130, color="#ffffff", outline=8, name="Top"))
        L.append(text_layer("10", x=420, y=420, size=320, color="#fde047", gradient=True, color2="#f97316",
                            outline=12, glow=0.8, glow_color="#f0abfc", glow_size=30, name="Number"))
        L.append(text_layer("THINGS YOU\nDIDN'T KNOW", x=420, y=620, size=58, color="#ffffff", outline=6,
                            name="Subtitle"))
        L.append(fit_doc(doc, image_layer(person, "Your photo", x=1010, y=440, outline=12,
                                          outline_color="#fde047"), 0.9))
    elif name == "Gaming":
        bg.update(mode="radial", c1="#16a34a", c2="#020617", rays=0.6, rays_color="#4ade80", vignette=0.55)
        L.append(fit_doc(doc, image_layer(person, "Your photo", x=320, y=430, outline=10,
                                          outline_color="#4ade80", glow=0.7, glow_color="#22c55e"), 0.92))
        L.append(text_layer("EPIC\nWIN!", x=880, y=330, size=190, color="#ffffff", gradient=True,
                            color2="#86efac", outline=10, outline_color="#052e16", glow=0.9,
                            glow_color="#22c55e", glow_size=34, rot=-5, name="Title"))
        L.append(image_layer(emoji_image("🏆"), "Emoji", x=1120, y=580, scale=0.5, rot=10, outline=8))
        L.append(image_layer(emoji_image("🔥"), "Emoji 2", x=640, y=600, scale=0.4, rot=-12, outline=8))
    return _scale_layout(doc)
