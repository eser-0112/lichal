"""Mod Casa.

Gera a estrutura de uma casa (oca por dentro, pro mestre decorar): chão, paredes, janelas, porta na frente,
uma laje por andar, escada ligando os andares (com vão na laje) e teto. Cada andar já fica na altura certa,
então o corte por andar do programa funciona sem ajuste. A casa entra no centro da vista num passo só (Ctrl+Z desfaz).

Tudo que o mod faz passa por api.place_props; ele não conhece o resto do programa.
"""
STORY = 2.4          # altura de um andar (piso a piso)
WALL_H = 2.25        # altura da parede; o resto é a laje (0.15)
SLAB = STORY - WALL_H
DOOR_H = 2.0
MIN_W, MIN_D, MAX_W, MAX_D, MAX_FLOORS = 4, 4, 24, 24, 6

WALL = (0.55, 0.50, 0.45)
FLOOR = (0.50, 0.44, 0.36)
SLAB_COL = (0.52, 0.44, 0.34)
ROOF = (0.36, 0.29, 0.23)
DOOR = (0.45, 0.28, 0.14)
STAIR = (0.56, 0.53, 0.48)


def stairs_for(w, d, level):
    """Escada que sobe do andar `level`: (células, orient). Alterna de canto pra não empilhar uma na outra."""
    if level % 2 == 0:
        return [(1, 1), (1, 2)], 0                      # sobe pra +z
    return [(w - 2, d - 2), (w - 2, d - 3)], 2          # sobe pra -z


def can_stairs(w, d):
    return w >= 4 and d >= 5


def build(w, d, floors, windows=True, stairs=True, roof=True):
    """Devolve a lista de grupos pro api.place_props (células relativas ao canto da casa)."""
    w = max(MIN_W, min(MAX_W, int(w)))
    d = max(MIN_D, min(MAX_D, int(d)))
    floors = max(1, min(MAX_FLOORS, int(floors)))
    use_stairs = stairs and floors > 1 and can_stairs(w, d)
    allc = [(x, z) for x in range(w) for z in range(d)]
    edge = [(x, z) for (x, z) in allc if x in (0, w - 1) or z in (0, d - 1)]
    door = (w // 2, 0)
    g = [{"kind": "floor", "cells": allc, "elev": 0.0, "color": FLOOR, "size": (1.0, 0.05, 1.0)}]

    def is_window(c, f):
        x, z = c
        if not windows or (x in (0, w - 1) and z in (0, d - 1)):
            return False
        if z in (0, d - 1):
            return (x - 1) % 3 == 1 and not (f == 0 and c == door)
        return (z - 1) % 3 == 1

    for f in range(floors):
        e = f * STORY
        plain, wins = [], []
        for c in edge:
            if f == 0 and c == door:
                continue
            (wins if is_window(c, f) else plain).append(c)
        if f > 0 and door not in plain and door not in wins:
            wins.append(door) if windows else plain.append(door)
        g.append({"kind": "wall", "cells": plain, "elev": e, "size": (1.0, WALL_H, 1.0), "color": WALL})
        if wins:
            g.append({"kind": "wall", "cells": wins, "elev": e, "size": (1.0, WALL_H, 1.0), "color": WALL, "win": True})
        if f == 0:
            g.append({"kind": "door", "cells": [door], "elev": 0.0, "size": (1.0, DOOR_H, 0.2),
                      "orient": 0, "color": DOOR})
            g.append({"kind": "wall", "cells": [door], "elev": DOOR_H, "size": (1.0, WALL_H - DOOR_H, 1.0),
                      "color": WALL})
        if use_stairs and f < floors - 1:
            cells, orient = stairs_for(w, d, f)
            g.append({"kind": "stairs", "cells": cells[:1], "elev": e, "size": (1.0, STORY, 2.0),
                      "orient": orient, "color": STAIR, "_anchor": cells})
    for f in range(1, floors):                          # laje de cada andar (menos o vão da escada de baixo)
        hole = set()
        if use_stairs:
            hole = set(stairs_for(w, d, f - 1)[0])
        g.append({"kind": "slab", "cells": [c for c in allc if c not in hole], "elev": f * STORY - SLAB,
                  "size": (1.0, SLAB, 1.0), "color": SLAB_COL})
    if roof:
        g.append({"kind": "ceiling", "cells": allc, "elev": (floors - 1) * STORY + WALL_H,
                  "size": (1.0, SLAB, 1.0), "color": ROOF})
    # a escada é uma peça só de 2 células de comprimento: ancora na célula de menor x/z da dupla
    for grp in g:
        a = grp.pop("_anchor", None)
        if a:
            grp["cells"] = [(min(c[0] for c in a), min(c[1] for c in a))]
    return g


def count(groups):
    return sum(len(x["cells"]) for x in groups)


class Panel:
    modal = False
    PW, PH = 300, 360

    def __init__(self, api):
        self.api = api
        self.open = False
        d = api.load_data({}) or {}
        self.w = int(d.get("w", 8))
        self.d = int(d.get("d", 8))
        self.floors = int(d.get("floors", 2))
        self.windows = bool(d.get("windows", True))
        self.stairs = bool(d.get("stairs", True))
        self.roof = bool(d.get("roof", True))

    def toggle(self):
        self.open = not self.open

    def save(self):
        self.api.save_data({"w": self.w, "d": self.d, "floors": self.floors, "windows": self.windows,
                            "stairs": self.stairs, "roof": self.roof})

    def step(self, name, delta, lo, hi):
        setattr(self, name, max(lo, min(hi, getattr(self, name) + delta)))
        self.save()

    def flip(self, name):
        setattr(self, name, not getattr(self, name))
        self.save()

    def place(self):
        if self.api.is_player():
            self.api.say("Só o mestre constrói", 2.0)
            return
        groups = build(self.w, self.d, self.floors, self.windows, self.stairs, self.roof)
        cx, cz = self.api.view_cell()
        origin = (cx - self.w // 2, cz - self.d // 2)
        base = self.api.ground_at((cx, cz))
        for grp in groups:                              # a casa apoia no chão do ponto onde a vista está
            grp["elev"] = grp.get("elev", 0.0) + base
        n = self.api.place_props(groups, origin)
        if n:
            self.api.say(f"Casa colocada: {n} peças ({self.w}x{self.d}, {self.floors} andar(es)). Ctrl+Z desfaz", 4.0)
        else:
            self.api.say("Não coube: tem algo no caminho (ou só o mestre constrói)", 4.0)

    def draw(self, ui, W, H):
        c = self.api.colors
        PW = self.PW
        x = W - 64 - PW - 12
        h = min(self.PH, H - 170)
        y = H - 48 - 14 - h
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, "CASA", c.TEXT)
        ui.button("casa:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy = x + 12, y + 44

        def row(label, name, lo, hi, yy):
            ui.text(gx, yy + 6, label, c.TEXT)
            ui.button(f"casa:{name}-", gx + 150, yy, 30, 28, "-", center=True,
                      on_click=lambda: self.step(name, -1, lo, hi))
            ui.text(gx + 190, yy + 6, str(getattr(self, name)), c.TEXT)
            ui.button(f"casa:{name}+", gx + 226, yy, 30, 28, "+", center=True,
                      on_click=lambda: self.step(name, 1, lo, hi))

        row("Largura (células)", "w", MIN_W, MAX_W, gy)
        row("Profundidade", "d", MIN_D, MAX_D, gy + 34)
        row("Andares", "floors", 1, MAX_FLOORS, gy + 68)
        ty = gy + 108
        for i, (name, label) in enumerate((("windows", "Janelas"), ("stairs", "Escada entre andares"),
                                           ("roof", "Teto no último andar"))):
            ui.button(f"casa:t:{name}", gx, ty + i * 30, PW - 24, 26, f"{label}: " + ("sim" if getattr(self, name) else "não"),
                      center=True, active=getattr(self, name), on_click=lambda n=name: self.flip(n))
        by = ty + 100
        if self.floors > 1 and self.stairs and not can_stairs(self.w, self.d):
            ui.text(gx, by - 4, ui.fit_text("Escada precisa de 4x5 ou mais", PW - 24), c.DIM)
        ui.button("casa:go", gx, by + 16, PW - 24, 34, "Colocar no centro da tela", center=True, active=True,
                  on_click=self.place)
        ui.text(gx, by + 60, ui.fit_text("A casa nasce oca, pra você decorar.", PW - 24), c.DIM)
        ui.text(gx, by + 80, ui.fit_text("Ctrl+Z desfaz a casa inteira.", PW - 24), c.DIM)


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Casa", p.toggle)
