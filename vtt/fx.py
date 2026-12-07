"""Coisas "de mesa" que valem nos dois modos (2D e 3D): condições dos tokens, auras, régua, ping e desenhos.

Aqui fica só a parte sem tela (dados e contas), pra o 2D, o 3D e a rede usarem a mesma coisa.
"""
from __future__ import annotations

import math
import os
import tempfile
import time

# id, nome, sigla no ícone, cor
CONDITIONS = [
    ("cego", "Cego", "CG", (0.45, 0.45, 0.50)),
    ("enfeiticado", "Enfeitiçado", "EN", (0.90, 0.40, 0.65)),
    ("amedrontado", "Amedrontado", "AM", (0.55, 0.35, 0.80)),
    ("agarrado", "Agarrado", "AG", (0.80, 0.55, 0.25)),
    ("paralisado", "Paralisado", "PA", (0.30, 0.65, 0.85)),
    ("envenenado", "Envenenado", "EV", (0.35, 0.75, 0.25)),
    ("contido", "Contido", "CT", (0.65, 0.50, 0.35)),
    ("atordoado", "Atordoado", "AT", (0.90, 0.80, 0.25)),
    ("inconsciente", "Inconsciente", "IC", (0.25, 0.30, 0.55)),
    ("concentrando", "Concentrando", "CO", (0.30, 0.80, 0.80)),
    ("sangrando", "Sangrando", "SG", (0.80, 0.15, 0.15)),
    ("abencoado", "Abençoado", "AB", (0.95, 0.85, 0.45)),
]
COND_IDS = [c[0] for c in CONDITIONS]
COND_BY_ID = {c[0]: c for c in CONDITIONS}
AURA_COLORS = [(0.95, 0.75, 0.25), (0.90, 0.30, 0.25), (0.35, 0.65, 0.95), (0.45, 0.85, 0.40),
               (0.75, 0.45, 0.95), (0.95, 0.95, 0.95)]
AURA_MAX = 30.0
ICON_DIR = os.path.join(tempfile.gettempdir(), "lichal-icones")


def clean_conds(v):
    """Lista de condições vinda de fora: só ids conhecidos, sem repetir, na ordem da tabela."""
    if not isinstance(v, (list, tuple, set, frozenset)):
        return []
    s = {str(x) for x in v}
    return [c for c in COND_IDS if c in s]


def icon_path(cid):
    """Caminho do ícone (PNG redondo com a sigla) da condição; cria o arquivo na primeira vez."""
    c = COND_BY_ID.get(cid)
    if c is None:
        return ""
    path = os.path.join(ICON_DIR, f"cond_{cid}.png")
    if os.path.isfile(path):
        return path
    try:
        from PIL import Image, ImageDraw
        from .ui import _load_font

        S = 96
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        col = tuple(int(v * 255) for v in c[3])
        d.ellipse((2, 2, S - 3, S - 3), fill=(15, 15, 20, 255))
        d.ellipse((8, 8, S - 9, S - 9), fill=col + (255,))
        font = _load_font(34)
        l, t, r, b = d.textbbox((0, 0), c[2], font=font)
        d.text(((S - (r - l)) / 2 - l, (S - (b - t)) / 2 - t - 1), c[2], font=font, fill=(255, 255, 255, 255),
               stroke_width=2, stroke_fill=(10, 10, 14, 255))
        os.makedirs(ICON_DIR, exist_ok=True)
        img.save(path)
        return path
    except Exception:
        return ""


# ---------------------------------------------------------------- medir
CELL_FT, CELL_M = 5.0, 1.0       # uma casa = 5 pés = 1 m (mesa de jogo; o valor "real" seria 1,5 m)
RULES = (("dnd", "Diagonal 5-10-5"), ("reta", "Linha reta"))


def measure(a, b, rule="dnd"):
    """Distância entre dois pontos do chão, em casas. 'dnd': a diagonal alterna 1 e 2 casas (5-10-5);
    'reta': distância em linha reta."""
    dx, dz = abs(b[0] - a[0]), abs(b[1] - a[1])
    if rule == "dnd":
        hi, lo = max(dx, dz), min(dx, dz)
        return hi + int(lo) // 2 if abs(hi - round(hi)) < 1e-6 and abs(lo - round(lo)) < 1e-6 else math.hypot(dx, dz)
    return math.hypot(dx, dz)


def measure_text(cells):
    c = round(cells * 2) / 2
    return f"{c:g} casas · {c * CELL_FT:g} pés · {c * CELL_M:g} m"


def snap_center(p):
    return (math.floor(p[0]) + 0.5, math.floor(p[1]) + 0.5)


# ---------------------------------------------------------------- cores por jogador
_PALETTE = [(0.95, 0.45, 0.35), (0.35, 0.75, 0.95), (0.55, 0.90, 0.45), (0.95, 0.80, 0.30),
            (0.80, 0.50, 0.95), (0.95, 0.55, 0.80), (0.35, 0.90, 0.80), (0.95, 0.65, 0.30)]


def color_for(name):
    h = 0
    for ch in str(name):
        h = (h * 31 + ord(ch)) & 0xFFFF
    return _PALETTE[h % len(_PALETTE)]


# ---------------------------------------------------------------- desenhos (guardados no mapa)
DRAW_KINDS = ("pen", "line", "arrow", "rect", "circle")
DRAW_MAX = 400            # desenhos por mapa
DRAW_PTS = 400            # pontos por traço
DRAW_WIDTHS = (0.05, 0.10, 0.20)
DRAW_COLORS = [(0.95, 0.30, 0.25), (0.98, 0.65, 0.20), (0.97, 0.88, 0.30), (0.40, 0.85, 0.40),
               (0.30, 0.70, 0.95), (0.65, 0.45, 0.95), (0.95, 0.95, 0.95), (0.10, 0.10, 0.12)]


def clean_drawing(d, owner=""):
    """Desenho vindo de fora (rede ou arquivo): devolve um dict limpo ou None."""
    try:
        k = str(d["k"])
        if k not in DRAW_KINDS:
            return None
        pts = [(float(p[0]), float(p[1])) for p in d["pts"][:DRAW_PTS]]
        if len(pts) < (1 if k == "pen" else 2) or not all(math.isfinite(v) and abs(v) < 5000 for p in pts for v in p):
            return None
        col = [min(max(float(v), 0.0), 1.0) for v in d["c"][:3]]
        if len(col) < 3:
            return None
        w = min(max(float(d.get("w", 0.1)), 0.02), 0.4)
        return {"id": int(d.get("id", 0)), "o": str(d.get("o", owner))[:40], "k": k,
                "pts": [[round(x, 3), round(z, 3)] for x, z in pts], "c": [round(v, 3) for v in col], "w": round(w, 3)}
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def simplify(pts, tol=0.03):
    """Douglas-Peucker: tira pontos que quase não mudam a forma (traço à mão livre fica leve na rede)."""
    pts = list(pts)
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, az), (bx, bz) = pts[a], pts[b]
        dx, dz = bx - ax, bz - az
        n = math.hypot(dx, dz)
        far, idx = 0.0, -1
        for i in range(a + 1, b):
            px, pz = pts[i]
            d = math.hypot(px - ax, pz - az) if n < 1e-9 else abs(dx * (az - pz) - (ax - px) * dz) / n
            if d > far:
                far, idx = d, i
        if far > tol and idx >= 0:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def drawing_lines(d):
    """Um desenho como lista de polilinhas [(x, z), ...]."""
    pts = [tuple(p) for p in d["pts"]]
    k = d["k"]
    if k == "pen":
        return [pts] if len(pts) > 1 else [[pts[0], (pts[0][0] + 0.01, pts[0][1])]]
    a, b = pts[0], pts[-1]
    if k == "line":
        return [[a, b]]
    if k == "arrow":
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        L = min(0.45, max(math.hypot(b[0] - a[0], b[1] - a[1]) * 0.35, 0.15))
        h1 = (b[0] - L * math.cos(ang - 0.45), b[1] - L * math.sin(ang - 0.45))
        h2 = (b[0] - L * math.cos(ang + 0.45), b[1] - L * math.sin(ang + 0.45))
        return [[a, b], [h1, b, h2]]
    if k == "rect":
        return [[a, (b[0], a[1]), b, (a[0], b[1]), a]]
    if k == "circle":
        r = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(16, min(64, int(r * 8)))
        return [[(a[0] + r * math.cos(2 * math.pi * i / n), a[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]]
    return []


# ---------------------------------------------------------------- efeitos passageiros (ping, cursor, régua dos outros)
PING_LIFE, CURSOR_LIFE, RULER_LIFE = 2.6, 3.0, 6.0


class FxState:
    """Coisas que aparecem por pouco tempo e não ficam no mapa: pings, cursores e réguas de quem está medindo."""

    def __init__(self):
        self.pings = []          # (x, z, cor, nome, hora)
        self.cursors = {}        # quem -> (x, z, cor, hora)
        self.rulers = {}         # quem -> (a, b, cor, regra, hora)

    def add_ping(self, x, z, col, who, now=None):
        self.pings.append((float(x), float(z), tuple(col), str(who), time.time() if now is None else now))
        del self.pings[:-24]

    def set_cursor(self, who, x, z, col, now=None):
        self.cursors[str(who)] = (float(x), float(z), tuple(col), time.time() if now is None else now)

    def set_ruler(self, who, a, b, col, rule="dnd", now=None):
        if a is None:
            self.rulers.pop(str(who), None)
        else:
            self.rulers[str(who)] = (tuple(a), tuple(b), tuple(col), rule, time.time() if now is None else now)

    def drop(self, who):
        self.cursors.pop(str(who), None)
        self.rulers.pop(str(who), None)

    def primitives(self, now=None):
        """Primitivas pro desenho: ('line', pts, cor, largura, alfa) | ('ring', p, raio, cor, alfa) |
        ('disc', p, raio, cor, alfa) | ('text', p, texto, cor)."""
        now = time.time() if now is None else now
        out = []
        self.pings = [p for p in self.pings if now - p[4] < PING_LIFE]
        for x, z, col, who, t in self.pings:
            k = (now - t) / PING_LIFE
            for j in range(2):                                     # dois anéis que abrem e somem
                kk = k - j * 0.18
                if 0 <= kk < 1:
                    out.append(("ring", (x, z), 0.25 + 1.6 * kk, col, 0.95 * (1 - kk)))
            out.append(("disc", (x, z), 0.16, col, 0.9 * (1 - k * 0.6)))
            if who:
                out.append(("text", (x, z - 0.55), who, col))
        for who in [w for w, c in self.cursors.items() if now - c[3] > CURSOR_LIFE]:
            del self.cursors[who]
        for who, (x, z, col, _t) in self.cursors.items():
            out.append(("disc", (x, z), 0.11, col, 0.95))
            out.append(("text", (x + 0.1, z + 0.35), who, col))
        for who in [w for w, r in self.rulers.items() if now - r[4] > RULER_LIFE]:
            del self.rulers[who]
        for who, (a, b, col, rule, _t) in self.rulers.items():
            out += ruler_primitives(a, b, col, rule)
        return out


def ruler_primitives(a, b, col, rule="dnd"):
    n = measure(a, b, rule)
    return [("line", [a, b], col, 0.07, 0.95), ("disc", a, 0.12, col, 0.95), ("disc", b, 0.12, col, 0.95),
            ("text", ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 0.45), measure_text(n), col)]


def drawing_primitives(drawings):
    out = []
    for d in drawings:
        for pl in drawing_lines(d):
            out.append(("line", pl, tuple(d["c"]), d["w"], 0.95))
    return out
