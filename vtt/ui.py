"""UI 2D mínima: retângulos + texto (atlas de glifos gerado com Pillow), desenhada com moderngl.
Modo "semi-imediato": a cada frame você desenha os widgets; eles também ficam registrados
pra tratar clique/arraste no frame seguinte."""
import glob
import math
import os

import moderngl
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import colorpick

CHARS = (
    "".join(chr(c) for c in range(32, 127))
    + "áàâãäéèêíìîóòôõöúùûüçñÁÀÂÃÄÉÈÊÍÌÎÓÒÔÕÖÚÙÛÜÇÑ°ºª"
)

VS = """
#version 330
uniform vec2 screen;
in vec2 in_pos;
in vec2 in_uv;
in vec4 in_col;
out vec2 uv;
out vec4 col;
void main() {
    uv = in_uv;
    col = in_col;
    gl_Position = vec4(in_pos.x / screen.x * 2.0 - 1.0, 1.0 - in_pos.y / screen.y * 2.0, 0.0, 1.0);
}
"""

FS = """
#version 330
uniform sampler2D tex;
in vec2 uv;
in vec4 col;
out vec4 frag;
void main() {
    frag = col * vec4(1.0, 1.0, 1.0, texture(tex, uv).a);
}
"""

IMG_FS = """
#version 330
uniform sampler2D tex;
in vec2 uv;
in vec4 col;
out vec4 frag;
void main() {
    vec4 t = texture(tex, uv);   // alfa pré-multiplicado
    frag = vec4(t.rgb / max(t.a, 1e-4), t.a) * col;
}
"""

# cores (r, g, b, a)
PANEL_BG = (0.082, 0.086, 0.118, 0.96)
PANEL_EDGE = (0.20, 0.21, 0.30, 1.0)
BTN = (0.155, 0.165, 0.225, 1.0)
BTN_HOVER = (0.225, 0.240, 0.330, 1.0)
BTN_ACTIVE = (0.480, 0.380, 0.880, 1.0)
TEXT = (0.93, 0.94, 0.97, 1.0)
DIM = (0.58, 0.60, 0.68, 1.0)
TRACK = (0.14, 0.15, 0.20, 1.0)
ACCENT = (0.560, 0.470, 0.950, 1.0)

MAX_VERTS = 240000

_HERE = os.path.dirname(os.path.abspath(__file__))
_FONT_CANDIDATES = [
    os.path.join(_HERE, "..", "fonts", "DejaVuSans.ttf"),  # vai junto com o programa (Windows, macOS...)
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/Library/Fonts/Arial.ttf",
]


def _load_font(px):
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, px)
        except Exception:
            pass
    for name in ("NotoSans-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Roboto-Regular.ttf"):
        for path in glob.glob(f"/usr/share/fonts/**/{name}", recursive=True):
            try:
                return ImageFont.truetype(path, px)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=px)  # Pillow >= 10.1 (fonte embutida, escalável)
    except TypeError:
        return ImageFont.load_default()


class Glyph:
    __slots__ = ("u0", "v0", "u1", "v1", "w", "adv")

    def __init__(self, u0, v0, u1, v1, w, adv):
        self.u0, self.v0, self.u1, self.v1, self.w, self.adv = u0, v0, u1, v1, w, adv


class Atlas:
    def __init__(self, ctx, px):
        font = _load_font(px)
        ascent, descent = font.getmetrics()
        self.line_h = ascent + descent
        self.cell_h = self.line_h + 2
        aw = 512

        placed = []
        x = y = 1
        for ch in CHARS:
            adv = float(font.getlength(ch))
            w = int(math.ceil(adv)) + 2
            if x + w + 1 > aw:
                x = 1
                y += self.cell_h + 1
            placed.append((ch, x, y, w, adv))
            x += w + 1
        need = y + self.cell_h + 6
        ah = 64
        while ah < need:
            ah *= 2

        img = Image.new("RGBA", (aw, ah), (255, 255, 255, 0))
        self.glyphs = {}
        for ch, gx, gy, w, adv in placed:
            layer = Image.new("L", (w, self.cell_h), 0)
            ImageDraw.Draw(layer).text((1, 1), ch, font=font, fill=255)
            img.paste((255, 255, 255, 255), (gx, gy), layer)
            self.glyphs[ch] = Glyph(gx / aw, gy / ah, (gx + w) / aw, (gy + self.cell_h) / ah, w, adv)
        # bloco branco opaco 3x3 no canto: usado pelos retângulos
        for yy in range(ah - 3, ah):
            for xx in range(aw - 3, aw):
                img.putpixel((xx, yy), (255, 255, 255, 255))
        self.white_uv = ((aw - 1.5) / aw, (ah - 1.5) / ah)

        self.tex = ctx.texture((aw, ah), 4, img.tobytes())
        self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)


class UI:
    def __init__(self, ctx, scale=1.0, images=None):
        self.ctx = ctx
        self.images = images
        self.scale = max(float(scale), 1.0)
        self.atlas = Atlas(ctx, int(round(15 * self.scale)))
        self.prog = ctx.program(vertex_shader=VS, fragment_shader=FS)
        self.prog_img = ctx.program(vertex_shader=VS, fragment_shader=IMG_FS)
        self.vbo = ctx.buffer(reserve=MAX_VERTS * 8 * 4, dynamic=True)
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "2f 2f 4f", "in_pos", "in_uv", "in_col")])
        self.vao_img = ctx.vertex_array(self.prog_img, [(self.vbo, "2f 2f 4f", "in_pos", "in_uv", "in_col")])
        self._images = []       # miniaturas do frame: (textura, x, y, w, h)

        self.w = self.h = 1
        self.mouse = (-1.0, -1.0)
        self.verts = []
        self.widgets = []       # do frame anterior (usado nos cliques)
        self.panels = []
        self._new_widgets = []
        self._new_panels = []
        self.pressed = None

    # ------------------------------------------------------------------
    @property
    def line_h(self):
        return self.atlas.line_h / self.scale

    def begin(self, w, h, mouse):
        self.w, self.h, self.mouse = max(w, 1), max(h, 1), mouse
        self.verts = []
        self._images = []
        self._new_widgets = []
        self._new_panels = []
        self.clip_y = None

    def end(self):
        self.widgets = self._new_widgets
        self.panels = self._new_panels
        n = len(self.verts) // 8        # lista plana: 8 números por vértice
        ctx = self.ctx
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
        if 0 < n and n * 8 * 4 <= self.vbo.size:
            self.vbo.write(np.array(self.verts, dtype="f4").tobytes())
            self.prog["screen"].value = (float(self.w), float(self.h))
            self.atlas.tex.use(0)
            self.prog["tex"].value = 0
            self.vao.render(moderngl.TRIANGLES, vertices=n)
        # miniaturas (imagens RGBA) por cima, uma por vez
        if self._images:
            self.prog_img["screen"].value = (float(self.w), float(self.h))
            self.prog_img["tex"].value = 0
            for tex, x, y, w, h, *uv in self._images:
                self.verts = []
                u0, v0, u1, v1 = uv if uv else (0.0, 0.0, 1.0, 1.0)
                self._quad(x, y, x + w, y + h, u0, v0, u1, v1, (1.0, 1.0, 1.0, 1.0))
                self.vbo.write(np.array(self.verts, dtype="f4").tobytes())
                tex.use(0)
                self.vao_img.render(moderngl.TRIANGLES, vertices=6)
        ctx.disable(moderngl.BLEND)
        ctx.enable(moderngl.DEPTH_TEST)

    # ------------------------------------------------------------------ desenho
    def _quad(self, x0, y0, x1, y1, u0, v0, u1, v1, c):
        r, g, b, a = c
        self.verts.extend((x0, y0, u0, v0, r, g, b, a, x1, y0, u1, v0, r, g, b, a, x1, y1, u1, v1, r, g, b, a,
                           x0, y0, u0, v0, r, g, b, a, x1, y1, u1, v1, r, g, b, a, x0, y1, u0, v1, r, g, b, a))

    def rect(self, x, y, w, h, color):
        u, v = self.atlas.white_uv
        self._quad(x, y, x + w, y + h, u, v, u, v, color)

    clip_y = None       # (topo, base): widgets fora dessa faixa de y não recebem clique (conteúdo rolado)

    def _reg(self, rec):
        c = self.clip_y
        if c is not None:
            mid = rec["y"] + rec["h"] / 2
            if mid < c[0] or mid > c[1]:
                return
        self._new_widgets.append(rec)

    def rrect(self, x, y, w, h, color, r=6.0):
        """Retângulo de cantos arredondados (aproximado em faixas: barato e sem shader extra)."""
        r = max(0.0, min(float(r), w / 2.0, h / 2.0))
        if r < 1.5:
            self.rect(x, y, w, h, color)
            return
        k = 3
        rh = r / k
        for i in range(k):
            t = r - (i + 0.5) * rh
            inset = r - math.sqrt(max(r * r - t * t, 0.0))
            self.rect(x + inset, y + i * rh, w - 2 * inset, rh, color)
            self.rect(x + inset, y + h - (i + 1) * rh, w - 2 * inset, rh, color)
        self.rect(x, y + r, w, h - 2 * r, color)

    def disc(self, cx, cy, r, color):
        n = max(int(math.ceil(r * 2)), 2)
        for i in range(n):
            dy = (i + 0.5) / n * 2 * r - r
            half = math.sqrt(max(r * r - dy * dy, 0.0))
            self.rect(cx - half, cy - r + i * (2 * r / n), 2 * half, 2 * r / n + 0.2, color)

    def polygon(self, pts, color):
        """Preenche um polígono (pode ser côncavo) em faixas de 1 px."""
        ys = [p[1] for p in pts]
        y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))
        n = len(pts)
        for y in range(y0, y1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                (xa, ya), (xb, yb) = pts[i], pts[(i + 1) % n]
                if (ya <= yc < yb) or (yb <= yc < ya):
                    xs.append(xa + (yc - ya) / (yb - ya) * (xb - xa))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.rect(xs[j], y, xs[j + 1] - xs[j], 1.0, color)

    def line(self, x0, y0, x1, y1, width, color):
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * width / 2, dx / ln * width / 2
        self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color)

    def icon(self, name, cx, cy, s, color):
        """Ícones vetoriais pequenos das ferramentas (desenhados com formas simples). s = lado em px."""
        k = s / 20.0
        P = lambda pts: [(cx + (px - 10) * k, cy + (py - 10) * k) for px, py in pts]
        if name == "select":        # seta de cursor
            self.polygon(P([(4, 2), (4, 17), (8, 13), (11, 19), (13.5, 18), (10.5, 12), (16, 12)]), color)
        elif name == "token":       # peão: cabeça + corpo
            self.disc(cx, cy - 4.5 * k, 3.6 * k, color)
            self.polygon(P([(4, 17), (6, 10), (14, 10), (16, 17)]), color)
        elif name == "box":         # cubo
            self.polygon(P([(10, 2), (17, 6), (17, 14), (10, 18), (3, 14), (3, 6)]), color)
            c2 = (color[0] * 0.35, color[1] * 0.35, color[2] * 0.35, 1.0)
            self.line(*P([(3, 6)])[0], *P([(10, 10)])[0], 1.4 * k, c2)
            self.line(*P([(17, 6)])[0], *P([(10, 10)])[0], 1.4 * k, c2)
            self.line(*P([(10, 10)])[0], *P([(10, 18)])[0], 1.4 * k, c2)
        elif name == "erase":       # X
            self.line(*P([(4, 4)])[0], *P([(16, 16)])[0], 3.0 * k, color)
            self.line(*P([(16, 4)])[0], *P([(4, 16)])[0], 3.0 * k, color)
        elif name == "terrain":     # montanhas
            self.polygon(P([(1, 17), (8, 4), (12.5, 12), (14.5, 8.5), (19, 17)]), color)
        elif name == "area":        # retângulo tracejado
            for a, b in ((3, 3), (3, 17)):
                for i in range(3):
                    x = 3 + i * 6
                    self.rect(*P([(x, a)])[0], 4 * k, 2 * k, color)
            for i in range(3):
                y = 3 + i * 6
                self.rect(*P([(3, y)])[0], 2 * k, 4 * k, color)
                self.rect(*P([(15, y)])[0], 2 * k, 4 * k, color)
        elif name == "brush":       # pincel
            self.line(*P([(16, 3)])[0], *P([(8, 11)])[0], 3.4 * k, color)
            self.disc(*P([(6, 14)])[0], 4.2 * k, color)
        elif name == "undo":        # seta que volta
            self.polygon(P([(2, 9), (8, 3), (8, 15)]), color)
            self.line(*P([(7, 9)])[0], *P([(14, 9)])[0], 2.6 * k, color)
            self.line(*P([(14, 9)])[0], *P([(14, 15)])[0], 2.6 * k, color)
            self.line(*P([(14, 15)])[0], *P([(9, 15)])[0], 2.6 * k, color)
        elif name == "redo":        # seta que avança
            self.polygon(P([(18, 9), (12, 3), (12, 15)]), color)
            self.line(*P([(13, 9)])[0], *P([(6, 9)])[0], 2.6 * k, color)
            self.line(*P([(6, 9)])[0], *P([(6, 15)])[0], 2.6 * k, color)
            self.line(*P([(6, 15)])[0], *P([(11, 15)])[0], 2.6 * k, color)
        elif name == "ruler":       # régua: barra com marcas
            self.polygon(P([(2, 13), (13, 2), (18, 7), (7, 18)]), color)
            c2 = (color[0] * 0.3, color[1] * 0.3, color[2] * 0.3, 1.0)
            for t in (0.25, 0.5, 0.75):
                ax, ay = 2 + (13 - 2) * t + 0.0, 13 + (2 - 13) * t
                self.line(*P([(ax + 1.2, ay + 1.2)])[0], *P([(ax + 3.2, ay + 3.2)])[0], 1.3 * k, c2)
        elif name == "pencil":      # lápis
            self.polygon(P([(3, 17), (4.5, 12), (14, 2.5), (17.5, 6), (8, 15.5)]), color)
            self.polygon(P([(3, 17), (4.5, 12), (8, 15.5)]), (color[0] * 0.45, color[1] * 0.45, color[2] * 0.45, 1.0))
        elif name == "bucket":      # balde
            self.polygon(P([(3, 8), (13, 3), (18, 11), (8, 16)]), color)
            self.disc(*P([(16.5, 15.5)])[0], 2.2 * k, color)
        else:
            self.disc(cx, cy, 5 * k, color)

    def tile(self, wid, x, y, w, h, label, icon, active=False, on_click=None):
        """Botão de ferramenta no estilo Owlbear: ícone em cima, nome embaixo."""
        rec = {"id": wid, "kind": "button", "x": x, "y": y, "w": w, "h": h, "on_click": on_click, "on_press": None}
        hover = self._inside(rec, *self.mouse)
        col = BTN_ACTIVE if active else (BTN_HOVER if hover else BTN)
        self.rrect(x, y, w, h, col, 8)
        if active:
            self.rrect(x + 1, y + 1, w - 2, 5, (1, 1, 1, 0.10), 4)
        ink = (1, 1, 1, 1) if active else (TEXT if hover else (0.80, 0.82, 0.90, 1))
        self.icon(icon, x + w / 2, y + h * 0.38, 20, ink)
        label = self.fit_text(label, w - 6)
        self.text(x + (w - self.text_width(label)) / 2, y + h - self.line_h - 4, label, ink if active else DIM if not hover else TEXT)
        self._reg(rec)

    def icon_button(self, wid, x, y, s, icon, tip, active=False, on_click=None, enabled=True):
        """Botão quadrado só com ícone; o nome aparece numa dica ao passar o mouse."""
        rec = {"id": wid, "kind": "button", "x": x, "y": y, "w": s, "h": s,
               "on_click": on_click if enabled else None, "on_press": None}
        hover = enabled and self._inside(rec, *self.mouse)
        col = BTN_ACTIVE if active else (BTN_HOVER if hover else BTN)
        self.rrect(x, y, s, s, col, 9)
        if active:
            self.rrect(x + 1, y + 1, s - 2, 5, (1, 1, 1, 0.10), 4)
        if not enabled:
            ink = (0.45, 0.46, 0.52, 1)
        else:
            ink = (1, 1, 1, 1) if active else (TEXT if hover else (0.80, 0.82, 0.90, 1))
        self.icon(icon, x + s / 2, y + s / 2, s * 0.5, ink)
        if hover and tip:
            self._tip = (tip, x, y, s)
        if enabled:
            self._reg(rec)

    def draw_tip(self, W, H):
        """Dica do botão de ícone sob o mouse (desenhada por cima de tudo, à esquerda do botão)."""
        tip = getattr(self, "_tip", None)
        self._tip = None
        if not tip:
            return
        text, x, y, s = tip
        tw = self.text_width(text) + 16
        th = self.line_h + 10
        tx = x - tw - 8
        ty = y + (s - th) / 2
        self.rrect(tx, ty, tw, th, (0.05, 0.055, 0.08, 0.96), 6)
        self.text(tx + 8, ty + 5, text, TEXT)

    def text_width(self, s):
        g = self.atlas.glyphs
        return sum((g.get(ch) or g["?"]).adv for ch in s) / self.scale

    def fit_text(self, s, max_w):
        """Corta o texto com '...' se não couber em max_w."""
        if self.text_width(s) <= max_w:
            return s
        while s and self.text_width(s + "...") > max_w:
            s = s[:-1]
        return s + "..."

    def image(self, x, y, w, h, path):
        """Miniatura de uma imagem (mantém a proporção, centralizada em w x h)."""
        tex = self.images.get(path) if self.images is not None else None
        if tex is None:
            self.rect(x, y, w, h, (0.25, 0.25, 0.3, 1.0))
            return
        aspect = tex.size[0] / tex.size[1]
        iw, ih = (w, w / aspect) if aspect > 1.0 else (h * aspect, h)
        self._images.append((tex, x + (w - iw) / 2, y + (h - ih) / 2, iw, ih))

    def image_view(self, x, y, w, h, path, zoom, cx, cy):
        """Mostra a parte de uma imagem numa janela w x h. zoom 1 = imagem inteira cabendo na janela;
        (cx, cy) = centro da parte vista, em 0..1 da imagem. Devolve (largura, altura) da imagem em zoom 1."""
        self.rect(x, y, w, h, (0.05, 0.055, 0.08, 1.0))
        tex = self.images.get(path) if getattr(self, "images", None) is not None else None
        if tex is None:
            return None
        aspect = tex.size[0] / tex.size[1]
        fw, fh = (w, w / aspect) if w / h < aspect else (h * aspect, h)
        iw, ih = fw * zoom, fh * zoom
        vw, vh = min(w, iw), min(h, ih)
        u_w, v_h = vw / iw, vh / ih
        u0 = min(max(cx - u_w / 2, 0.0), 1.0 - u_w)
        v0 = min(max(cy - v_h / 2, 0.0), 1.0 - v_h)
        self._images.append((tex, x + (w - vw) / 2, y + (h - vh) / 2, vw, vh, u0, v0, u0 + u_w, v0 + v_h))
        return fw, fh

    def text(self, x, y, s, color=TEXT):
        k = 1.0 / self.scale
        gl = self.atlas.glyphs
        cx = x
        y = round(y * self.scale) * k
        for ch in s:
            g = gl.get(ch) or gl["?"]
            px = round((cx - 1 * k) * self.scale) * k
            self._quad(px, y, px + g.w * k, y + self.atlas.cell_h * k, g.u0, g.v0, g.u1, g.v1, color)
            cx += g.adv * k
        return cx - x

    # ------------------------------------------------------------------ widgets
    def _inside(self, w, mx, my):
        return w["x"] <= mx <= w["x"] + w["w"] and w["y"] <= my <= w["y"] + w["h"]

    def panel(self, x, y, w, h):
        """Cartão flutuante de cantos arredondados (a área toda continua valendo pra clique no painel)."""
        m = 5 if min(w, h) > 60 else 0
        self.rrect(x + m, y + m, w - 2 * m, h - 2 * m, PANEL_EDGE, 12 if m else 8)
        self.rrect(x + m + 1, y + m + 1, w - 2 * m - 2, h - 2 * m - 2, PANEL_BG, 11 if m else 7)
        self._new_panels.append((x, y, w, h))

    def button(self, wid, x, y, w, h, label, active=False, swatch=None, shortcut=None,
               on_click=None, on_press=None, enabled=True, thumb=None, center=False):
        rec = {"id": wid, "kind": "button", "x": x, "y": y, "w": w, "h": h,
               "on_click": on_click, "on_press": on_press}
        hover = enabled and self._inside(rec, *self.mouse)
        col = BTN_ACTIVE if active else (BTN_HOVER if hover else BTN)
        self.rrect(x, y, w, h, col, 6 if h >= 20 else 4)
        ty = y + (h - self.line_h) / 2
        tx = x + 10
        if swatch is not None:
            self.rrect(x + 8, y + h / 2 - 8, 16, 16, (0.0, 0.0, 0.0, 0.55), 4)
            self.rrect(x + 9, y + h / 2 - 7, 14, 14, (*swatch, 1.0), 3)
            tx = x + 32
        elif thumb is not None:
            size = h - 8
            self.image(x + 5, y + 4, size, size, thumb)
            tx = x + 5 + size + 8
        if center or (w <= 40 and swatch is None and thumb is None and not shortcut):
            label = self.fit_text(label, w - 4)
            tx = x + (w - self.text_width(label)) / 2  # botão estreito (ex.: "x"): texto centralizado
        else:
            label = self.fit_text(label, x + w - 8 - tx - (self.text_width(shortcut) + 8 if shortcut else 0))
        self.text(tx, ty, label, TEXT if enabled else DIM)
        if shortcut:
            self.text(x + w - 10 - self.text_width(shortcut), ty, shortcut, DIM if not active else TEXT)
        if enabled:
            self._reg(rec)

    def swatch(self, wid, x, y, size, color, active=False, on_click=None):
        """Quadradinho de cor clicável."""
        rec = {"id": wid, "kind": "button", "x": x, "y": y, "w": size, "h": size,
               "on_click": on_click, "on_press": None}
        hover = self._inside(rec, *self.mouse)
        self.rrect(x - 2, y - 2, size + 4, size + 4, ACCENT if active else (BTN_HOVER if hover else (0, 0, 0, 0.5)), 5)
        self.rrect(x, y, size, size, (*color, 1.0), 4)
        self._reg(rec)

    def hotspot(self, wid, x, y, w, h, on_click=None):
        """Área clicável invisível. Devolve True se o mouse está em cima."""
        rec = {"id": wid, "kind": "button", "x": x, "y": y, "w": w, "h": h, "on_click": on_click, "on_press": None}
        self._reg(rec)
        return self._inside(rec, *self.mouse)

    def disable_widgets(self):
        """Tira os widgets já desenhados do registro de cliques (continuam visíveis). Usado sob janelas modais."""
        self._new_widgets = []

    def textfield(self, x, y, w, h, value, placeholder="", focused=True):
        """Caixa de texto (só desenha; quem trata as teclas é o App)."""
        import time as _t

        self.rrect(x, y, w, h, ACCENT if focused else BTN_HOVER, 6)
        self.rrect(x + 1, y + 1, w - 2, h - 2, TRACK, 5)
        ty = y + (h - self.line_h) / 2
        if value:
            shown = value
            while shown and self.text_width(shown) > w - 20:
                shown = shown[1:]  # mostra o fim se não couber
            tw = self.text(x + 10, ty, shown, TEXT)
        else:
            self.text(x + 10, ty, placeholder, DIM)
            tw = 0.0
        if focused and int(_t.time() * 2) % 2 == 0:
            self.rect(x + 10 + tw + 1, ty, 2, self.line_h, TEXT)

    def checkbox(self, wid, x, y, size, checked, on_click=None):
        rec = {"id": wid, "kind": "button", "x": x, "y": y, "w": size, "h": size,
               "on_click": on_click, "on_press": None}
        hover = self._inside(rec, *self.mouse)
        self.rrect(x, y, size, size, BTN_HOVER if hover else BTN, 4)
        if checked:
            m = size * 0.22
            self.rrect(x + m, y + m, size - 2 * m, size - 2 * m, ACCENT, 3)
        self._reg(rec)

    def color_wheel(self, wid, cx, cy, R, hsv, on_change):
        """Anel de matiz + triângulo de saturação/brilho (cores interpoladas nos vértices). Ocupa 2R x 2R."""
        u, v = self.atlas.white_uv
        n = 72
        a0 = lambda k: 2.0 * math.pi * k / n          # noqa: E731
        r_in = R * colorpick.RING_IN
        for k in range(n):
            c0, c1 = colorpick.hsv_to_rgb((k / n, 1.0, 1.0)), colorpick.hsv_to_rgb(((k + 1) / n, 1.0, 1.0))
            p0, p1 = a0(k), a0(k + 1) + 0.012          # sobreposição minúscula: sem fresta entre as fatias
            quad = [(cx + R * math.cos(p0), cy + R * math.sin(p0), c0), (cx + R * math.cos(p1), cy + R * math.sin(p1), c1),
                    (cx + r_in * math.cos(p1), cy + r_in * math.sin(p1), c1), (cx + r_in * math.cos(p0), cy + r_in * math.sin(p0), c0)]
            for i in (0, 1, 2, 0, 2, 3):
                qx, qy, col = quad[i]
                self.verts.extend((qx, qy, u, v, col[0], col[1], col[2], 1.0))
        pure = colorpick.hsv_to_rgb((hsv[0], 1.0, 1.0))
        tri = colorpick.triangle(cx, cy, R, hsv[0])
        for (tx, ty), col in zip(tri, (pure, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0))):
            self.verts.extend((tx, ty, u, v, col[0], col[1], col[2], 1.0))
        ring_m, tri_m = colorpick.marker_positions(cx, cy, R, hsv)
        for mx_, my_ in (ring_m, tri_m):
            self.rect(mx_ - 6, my_ - 6, 12, 12, (0.0, 0.0, 0.0, 0.9))
            self.rect(mx_ - 4, my_ - 4, 8, 8, (1.0, 1.0, 1.0, 1.0))
        rec = {"id": wid, "kind": "wheel", "x": cx - R, "y": cy - R, "w": 2 * R, "h": 2 * R,
               "cx": cx, "cy": cy, "R": R, "hsv": tuple(hsv), "on_change": on_change, "zone": None}
        self._reg(rec)

    def _wheel_move(self, w, mx, my):
        hsv = colorpick.pick(w["cx"], w["cy"], w["R"], w["hsv"], mx, my, w["zone"])
        if hsv != w["hsv"]:
            w["hsv"] = hsv
            w["on_change"](hsv)

    def slider(self, wid, x, y, w, value, vmin, vmax, label, set_fn):
        """Slider horizontal. Ocupa ~40 unidades de altura."""
        self.text(x, y, label, TEXT)
        ty = y + 26
        rec = {"id": wid, "kind": "slider", "x": x, "y": ty - 10, "w": w, "h": 24,
               "vmin": vmin, "vmax": vmax, "set": set_fn}
        frac = 0.0 if vmax == vmin else (value - vmin) / (vmax - vmin)
        frac = min(max(frac, 0.0), 1.0)
        self.rrect(x, ty - 3, w, 6, TRACK, 3)
        if frac > 0.01:
            self.rrect(x, ty - 3, max(w * frac, 6), 6, ACCENT, 3)
        hover = self._inside(rec, *self.mouse) or self.pressed is not None and self.pressed.get("id") == wid
        self.disc(x + w * frac, ty, 8 if hover else 7, (1, 1, 1, 1) if hover else (0.88, 0.89, 0.95, 1))
        self._reg(rec)

    # ------------------------------------------------------------------ eventos
    def over_panel(self, mx, my):
        return any(x <= mx <= x + w and y <= my <= y + h for x, y, w, h in self.panels)

    def hit(self, mx, my):
        for w in reversed(self.widgets):
            if self._inside(w, mx, my):
                return w
        return None

    def _slide(self, w, mx):
        frac = min(max((mx - w["x"]) / max(w["w"], 1), 0.0), 1.0)
        w["set"](w["vmin"] + (w["vmax"] - w["vmin"]) * frac)

    def press(self, mx, my):
        w = self.hit(mx, my)
        self.pressed = w
        if w is not None:
            if w.get("on_press"):
                w["on_press"]()
            if w["kind"] == "slider":
                self._slide(w, mx)
            elif w["kind"] == "wheel":
                w["zone"] = colorpick.zone_at(w["cx"], w["cy"], w["R"], w["hsv"], mx, my)
                self._wheel_move(w, mx, my)
        return w

    def drag(self, mx, my):
        w = self.pressed
        if w is not None and w["kind"] == "slider":
            self._slide(w, mx)
            return True
        if w is not None and w["kind"] == "wheel":
            self._wheel_move(w, mx, my)
            return True
        return False

    def release(self, mx, my):
        w, self.pressed = self.pressed, None
        if w is not None and w["kind"] == "button" and w.get("on_click") and self._inside(w, mx, my):
            w["on_click"]()
        return w
