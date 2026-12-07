"""Mod Gerador de Mapas.

Dois estilos, os dois com semente (a mesma semente dá o mesmo mapa):
- Masmorra: salas retangulares ligadas por corredores de 1 casa, com porta em cada entrada de sala.
- Caverna: paredes irregulares, uma região só (as "bolhas" soltas são descartadas).
O mapa é limitado (até 48x48) de propósito: poucas peças pra renderizar de uma vez. Entra no centro da vista num
passo só (Ctrl+Z desfaz). Tudo passa por api.place_props.
"""
import random

WALL_H = 2.25
DOOR_H = 2.0
MIN_SIDE, MAX_SIDE = 16, 48
STYLES = ("Masmorra", "Caverna")
COLORS = {"Masmorra": ((0.42, 0.40, 0.38), (0.30, 0.29, 0.29)), "Caverna": ((0.36, 0.32, 0.28), (0.26, 0.23, 0.21))}
DOOR_COL = (0.45, 0.28, 0.14)
NEI8 = [(dx, dz) for dx in (-1, 0, 1) for dz in (-1, 0, 1) if dx or dz]


def _rooms(rng, w, d, n):
    rooms = []
    for _ in range(n * 12):
        if len(rooms) >= n:
            break
        rw, rd = rng.randint(4, 8), rng.randint(4, 8)
        if rw + 4 > w or rd + 4 > d:
            continue
        x, z = rng.randint(2, w - rw - 2), rng.randint(2, d - rd - 2)
        if any(x - 3 < r[0] + r[2] and r[0] - 3 < x + rw and z - 3 < r[1] + r[3] and r[1] - 3 < z + rd for r in rooms):
            continue
        rooms.append((x, z, rw, rd))
    return rooms


def _center(r):
    return r[0] + r[2] // 2, r[1] + r[3] // 2


def _path(rng, a, b):
    (x0, z0), (x1, z1) = _center(a), _center(b)
    out = []
    horiz_first = rng.random() < 0.5
    def seg(p, q):
        (px, pz), (qx, qz) = p, q
        if px != qx:
            s = 1 if qx > px else -1
            return [(x, pz) for x in range(px, qx + s, s)]
        s = 1 if qz > pz else -1
        return [(px, z) for z in range(pz, qz + s, s)]
    corner = (x1, z0) if horiz_first else (x0, z1)
    out = seg((x0, z0), corner) + seg(corner, (x1, z1))[1:]
    return out


def dungeon(seed, w, d, nrooms):
    """Devolve (chão, portas): chão = conjunto de células, portas = {célula: orient}."""
    rng = random.Random(seed)
    rooms = _rooms(rng, w, d, nrooms)
    floor, doors = set(), {}
    inside = lambda r, c: r[0] <= c[0] < r[0] + r[2] and r[1] <= c[1] < r[1] + r[3]
    for r in rooms:
        floor |= {(x, z) for x in range(r[0], r[0] + r[2]) for z in range(r[1], r[1] + r[3])}
    order = sorted(range(len(rooms)), key=lambda i: _center(rooms[i]))
    for ai, bi in zip(order, order[1:]):
        a, b = rooms[ai], rooms[bi]
        path = _path(rng, a, b)
        floor |= set(path)
        for r in (a, b):
            for i, c in enumerate(path):
                if inside(r, c):
                    continue
                for j in (i - 1, i + 1):
                    if 0 <= j < len(path) and inside(r, path[j]):
                        dx, dz = c[0] - path[j][0], c[1] - path[j][1]
                        doors[c] = 0 if dz else 1
    return floor, doors


def cave(seed, w, d, fill=0.46):
    rng = random.Random(seed)
    g = {(x, z) for x in range(1, w - 1) for z in range(1, d - 1) if rng.random() > fill}
    for _ in range(4):
        new = set()
        for x in range(1, w - 1):
            for z in range(1, d - 1):
                n = sum((x + dx, z + dz) in g for dx, dz in NEI8)
                if n >= 5 or (n >= 4 and (x, z) in g):
                    new.add((x, z))
        g = new
    best, seen = set(), set()
    for s in g:                                  # fica só a maior região conectada
        if s in seen:
            continue
        comp, stack = {s}, [s]
        while stack:
            cx, cz = stack.pop()
            for nx, nz in ((cx + 1, cz), (cx - 1, cz), (cx, cz + 1), (cx, cz - 1)):
                if (nx, nz) in g and (nx, nz) not in comp:
                    comp.add((nx, nz))
                    stack.append((nx, nz))
        seen |= comp
        if len(comp) > len(best):
            best = comp
    return best


def walls_of(floor):
    return {(x + dx, z + dz) for x, z in floor for dx, dz in NEI8} - floor


def generate(style, seed, w, d, nrooms=8, doors=True):
    """Devolve (grupos pro place_props, chão, paredes). Células relativas ao canto do mapa."""
    w = max(MIN_SIDE, min(MAX_SIDE, int(w)))
    d = max(MIN_SIDE, min(MAX_SIDE, int(d)))
    if style == "Caverna":
        floor, door_map = cave(seed, w, d), {}
    else:
        floor, door_map = dungeon(seed, w, d, int(nrooms))
        if not doors:
            door_map = {}
    walls = walls_of(floor)
    fc, wc = COLORS.get(style, COLORS["Masmorra"])
    g = []
    if floor:
        g.append({"kind": "floor", "cells": sorted(floor), "elev": 0.0, "size": (1.0, 0.05, 1.0), "color": fc})
    if walls:
        g.append({"kind": "wall", "cells": sorted(walls), "elev": 0.0, "size": (1.0, WALL_H, 1.0), "color": wc})
    for o in (0, 1):
        cells = sorted(c for c, v in door_map.items() if v == o)
        if cells:
            g.append({"kind": "door", "cells": cells, "elev": 0.0, "size": (1.0, DOOR_H, 0.2), "orient": o,
                      "color": DOOR_COL})
    return g, floor, walls


def count(groups):
    return sum(len(x["cells"]) for x in groups)


class Panel:
    modal = False
    PW, PH = 330, 560
    PREV = 200

    def __init__(self, api):
        self.api = api
        self.open = False
        d = api.load_data({}) or {}
        self.style = d.get("style", "Masmorra") if d.get("style") in STYLES else "Masmorra"
        self.w = int(d.get("w", 32))
        self.d = int(d.get("d", 32))
        self.rooms = int(d.get("rooms", 8))
        self.doors = bool(d.get("doors", True))
        self.seed = int(d.get("seed", 1))
        self._key, self._cache = None, None

    def toggle(self):
        self.open = not self.open

    def save(self):
        self.api.save_data({"style": self.style, "w": self.w, "d": self.d, "rooms": self.rooms, "doors": self.doors,
                            "seed": self.seed})

    def step(self, name, delta, lo, hi):
        setattr(self, name, max(lo, min(hi, getattr(self, name) + delta)))
        self.save()

    def flip_style(self):
        self.style = STYLES[(STYLES.index(self.style) + 1) % len(STYLES)]
        self.save()

    def reroll(self):
        self.seed = random.randint(1, 99999)
        self.save()

    def current(self):
        key = (self.style, self.seed, self.w, self.d, self.rooms, self.doors)
        if key != self._key:
            self._cache = generate(self.style, self.seed, self.w, self.d, self.rooms, self.doors)
            self._key = key
        return self._cache

    def place(self):
        if self.api.is_player():
            self.api.say("Só o mestre constrói", 2.0)
            return
        groups, floor, _w = self.current()
        if not floor:
            self.api.say("Esse mapa saiu vazio; sorteie outro", 3.0)
            return
        cx, cz = self.api.view_cell()
        base = self.api.ground_at((cx, cz))
        groups = [dict(g, elev=g.get("elev", 0.0) + base) for g in groups]
        n = self.api.place_props(groups, (cx - self.w // 2, cz - self.d // 2))
        self.api.say(f"{self.style}: {n} peças colocadas. Ctrl+Z desfaz" if n else
                     "Não coube (só o mestre constrói, ou é peça demais)", 4.0)

    def draw(self, ui, W, H):
        c = self.api.colors
        PW = self.PW
        x = W - 64 - PW - 12
        h = min(self.PH, H - 170)
        y = H - 48 - 14 - h
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, "GERADOR DE MAPAS", c.TEXT)
        ui.button("gm:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy = x + 12, y + 40
        ui.button("gm:style", gx, gy, PW - 24, 28, "Estilo: " + self.style + " (clique pra trocar)", center=True,
                  active=True, on_click=self.flip_style)

        def row(label, name, d, lo, hi, yy):
            ui.text(gx, yy + 6, label, c.TEXT)
            ui.button(f"gm:{name}-", gx + 170, yy, 30, 26, "-", center=True, on_click=lambda: self.step(name, -d, lo, hi))
            ui.text(gx + 212, yy + 5, str(getattr(self, name)), c.TEXT)
            ui.button(f"gm:{name}+", gx + 262, yy, 30, 26, "+", center=True, on_click=lambda: self.step(name, d, lo, hi))

        row("Largura", "w", 4, MIN_SIDE, MAX_SIDE, gy + 34)
        row("Profundidade", "d", 4, MIN_SIDE, MAX_SIDE, gy + 64)
        yy = gy + 94
        if self.style == "Masmorra":
            row("Salas", "rooms", 1, 2, 16, yy)
            ui.button("gm:doors", gx, yy + 30, PW - 24, 24, "Portas nas salas: " + ("sim" if self.doors else "não"),
                      center=True, active=self.doors, on_click=lambda: (setattr(self, "doors", not self.doors), self.save()))
            yy += 60
        ui.text(gx, yy + 4, f"Semente {self.seed}", c.TEXT)
        ui.button("gm:reroll", gx + 150, yy, PW - 24 - 150, 26, "Sortear outro", center=True, on_click=self.reroll)
        py = yy + 34
        groups, floor, walls = self.current()
        P = self.PREV
        px = gx + (PW - 24 - P) // 2
        ui.rect(px, py, P, P, (0.05, 0.055, 0.08, 1.0))
        cell = max(1, P // max(self.w, self.d))
        for cx_, cz_ in walls:
            if 0 <= cx_ < self.w and 0 <= cz_ < self.d:
                ui.rect(px + cx_ * cell, py + cz_ * cell, cell, cell, (0.30, 0.30, 0.34, 1.0))
        for cx_, cz_ in floor:
            ui.rect(px + cx_ * cell, py + cz_ * cell, cell, cell, (0.72, 0.66, 0.50, 1.0))
        total = count(groups)
        ui.text(gx, py + P + 6, f"{total} peças", c.DIM if total < 4000 else (0.9, 0.4, 0.4, 1.0))
        ui.button("gm:go", gx, py + P + 30, PW - 24, 34, "Colocar no centro da tela", center=True, active=True,
                  on_click=self.place)


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Mapas", p.toggle)
