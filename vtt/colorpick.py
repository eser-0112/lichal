"""Seletor de cor: anel de matiz + triângulo de saturação/brilho + código hex.

Tudo aqui é conta pura (sem OpenGL), então dá pra testar. O triângulo gira junto com o matiz, no estilo clássico:
um vértice é a cor pura, outro é branco, o outro é preto. Qualquer ponto dentro é a mistura (coordenadas
baricêntricas) das três cores, que é exatamente o par saturação/brilho do HSV.
"""
from __future__ import annotations

import colorsys
import math

RING_IN = 0.80       # raio interno do anel (fração do raio total)
TRI_R = 0.76         # raio do círculo onde o triângulo está inscrito


def hsv_to_rgb(hsv):
    return tuple(float(v) for v in colorsys.hsv_to_rgb(*hsv))


def rgb_to_hsv(rgb, keep_hue=None):
    h, s, v = colorsys.rgb_to_hsv(*[min(max(float(c), 0.0), 1.0) for c in rgb])
    if keep_hue is not None and (s < 1e-6 or v < 1e-6):
        h = keep_hue                       # cinza/preto não têm matiz: não deixa o anel pular
    return h, s, v


def to_hex(rgb):
    r, g, b = (int(round(min(max(c, 0.0), 1.0) * 255)) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def parse_hex(text):
    """'#RRGGBB', 'RRGGBB', '#RGB' ou 'RGB' -> (r, g, b) em 0..1. None se for inválido."""
    t = (text or "").strip().lstrip("#")
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    if len(t) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in t):
        return None
    return tuple(int(t[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def clean_hex_char(ch):
    """Só deixa passar o que faz parte de um código de cor."""
    return ch if ch in "#0123456789abcdefABCDEF" else ""


# ---------------------------------------------------------------- geometria
def triangle(cx, cy, R, hue):
    """Vértices (cor pura, branco, preto) do triângulo, em coordenadas de tela (y pra baixo)."""
    rt = R * TRI_R
    a0 = hue * 2.0 * math.pi
    return [(cx + rt * math.cos(a0 + k * 2.0 * math.pi / 3.0), cy + rt * math.sin(a0 + k * 2.0 * math.pi / 3.0))
            for k in range(3)]


def barycentric(p, tri):
    (x1, y1), (x2, y2), (x3, y3) = tri
    det = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
    a = ((y2 - y3) * (p[0] - x3) + (x3 - x2) * (p[1] - y3)) / det
    b = ((y3 - y1) * (p[0] - x3) + (x1 - x3) * (p[1] - y3)) / det
    return a, b, 1.0 - a - b


def zone_at(cx, cy, R, hsv, px, py):
    """'ring' se o ponto cai no anel, 'tri' se cai no triângulo, senão None."""
    d = math.hypot(px - cx, py - cy)
    if RING_IN * R <= d <= R:
        return "ring"
    if d < RING_IN * R:
        a, b, c = barycentric((px, py), triangle(cx, cy, R, hsv[0]))
        if min(a, b, c) >= -0.04:
            return "tri"
    return None


def pick(cx, cy, R, hsv, px, py, zone):
    """Move o seletor pro ponto (px, py) dentro da zona dada. Devolve o novo (h, s, v)."""
    h, s, v = hsv
    if zone == "ring":
        return (math.atan2(py - cy, px - cx) / (2.0 * math.pi)) % 1.0, s, v
    if zone == "tri":
        a, b, c = barycentric((px, py), triangle(cx, cy, R, h))
        a, b, c = max(a, 0.0), max(b, 0.0), max(c, 0.0)       # fora do triângulo: gruda na borda
        tot = a + b + c
        if tot <= 1e-9:
            return hsv
        a, b = a / tot, b / tot
        v = a + b
        return h, (a / v if v > 1e-6 else s), v
    return hsv


def marker_positions(cx, cy, R, hsv):
    """((x, y) do marcador no anel, (x, y) do marcador no triângulo)."""
    h, s, v = hsv
    mid = R * (1.0 + RING_IN) / 2.0
    a0 = h * 2.0 * math.pi
    ring = (cx + mid * math.cos(a0), cy + mid * math.sin(a0))
    (ax, ay), (bx, by), (zx, zy) = triangle(cx, cy, R, h)
    a, b, c = v * s, v * (1.0 - s), 1.0 - v
    return ring, (a * ax + b * bx + c * zx, a * ay + b * by + c * zy)
