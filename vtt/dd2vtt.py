"""Leitor de mapas .dd2vtt (Dungeondraft / Universal VTT): imagem + grade + paredes + portas + luzes.
Só lê e valida (conta pura, sem OpenGL). As paredes são linhas finas; aqui viram células de parede (o VTT
trabalha em células): cada ponto da linha cai na célula onde ele está."""
from __future__ import annotations

import base64
import binascii
import json
import math
import os

MAX_FILE = 80 * 1024 * 1024
MAX_WALL_CELLS = 30000
MAX_LIGHTS = 300
MAX_DOORS = 600


def _pt(d):
    return float(d["x"]), float(d["y"])


def _hex_rgb(text, default=(1.0, 0.8, 0.5)):
    t = str(text or "").lstrip("#")
    if len(t) == 8:
        t = t[2:]                              # AARRGGBB
    if len(t) != 6:
        return default
    try:
        return tuple(int(t[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return default


def _cell_of(x, y):
    return int(math.floor(x + 1e-6)), int(math.floor(y + 1e-6))


def segment_cells(a, b, step=0.2):
    """Células por onde o segmento a-b passa (amostrando de 0,2 em 0,2 célula)."""
    (x0, y0), (x1, y1) = a, b
    n = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / step)))
    out = []
    for i in range(n + 1):
        t = i / n
        c = _cell_of(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
        if not out or out[-1] != c:
            out.append(c)
    return out


def parse(path):
    """Lê o arquivo e devolve um dict: image (bytes), ppg, size (células), walls {(x,y)}, doors [...], lights [...].
    Levanta ValueError (frase em português) se não for um .dd2vtt aproveitável."""
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise ValueError("arquivo grande demais (máx. 80 MB)")
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError(f"não consegui abrir: {e}") from e
    except json.JSONDecodeError as e:
        raise ValueError("não é um .dd2vtt (JSON inválido)") from e
    if not isinstance(data, dict) or "image" not in data or "resolution" not in data:
        raise ValueError("não é um .dd2vtt (faltam imagem e resolução)")
    try:
        img = base64.b64decode(data["image"], validate=False)
    except (binascii.Error, ValueError, TypeError) as e:
        raise ValueError("imagem do mapa corrompida") from e
    if len(img) < 16:
        raise ValueError("imagem do mapa vazia")
    try:
        res = data["resolution"]
        ppg = float(res["pixels_per_grid"])
        sx, sy = _pt(res["map_size"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError("resolução do mapa inválida") from e
    if not (4 <= ppg <= 2000) or not (1 <= sx <= 500 and 1 <= sy <= 500):
        raise ValueError("tamanho de grade fora do aceitável")

    walls = set()
    lines = list(data.get("line_of_sight") or []) + list(data.get("objects_line_of_sight") or [])
    for line in lines:
        try:
            pts = [_pt(p) for p in line]
        except (KeyError, TypeError, ValueError):
            continue
        for a, b in zip(pts, pts[1:]):
            for c in segment_cells(a, b):
                if 0 <= c[0] < sx and 0 <= c[1] < sy:
                    walls.add(c)
            if len(walls) > MAX_WALL_CELLS:
                raise ValueError("paredes demais nesse mapa")

    doors = []
    for p in list(data.get("portals") or [])[:MAX_DOORS]:
        try:
            a, b = (_pt(q) for q in p["bounds"][:2])
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 0.2:
            continue
        horizontal = abs(b[0] - a[0]) >= abs(b[1] - a[1])
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        n = max(1, min(4, int(round(length))))
        cx, cy = _cell_of(mx, my)
        if horizontal:
            cell = (int(math.floor(mx - n / 2 + 0.5 + 1e-6)), cy)
        else:
            cell = (cx, int(math.floor(my - n / 2 + 0.5 + 1e-6)))
        doors.append({"cell": cell, "orient": 0 if horizontal else 1, "length": n, "open": not bool(p.get("closed", True))})

    lights = []
    for l in list(data.get("lights") or [])[:MAX_LIGHTS]:
        try:
            x, y = _pt(l["position"])
            rng = float(l.get("range", 6.0))
        except (KeyError, TypeError, ValueError):
            continue
        lights.append({"cell": _cell_of(x, y), "radius": min(max(rng, 1.0), 30.0), "color": _hex_rgb(l.get("color"))})
    return {"image": img, "ppg": ppg, "size": (int(sx), int(sy)), "walls": walls, "doors": doors, "lights": lights}
