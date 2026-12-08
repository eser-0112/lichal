"""Mod Espelho.

Monta um espelho como peça do mapa: moldura embaixo e em cima e, no meio, o vidro claro (mais fino que a moldura,
então a moldura "sai" um pouco). Largura de 1 a 6 casas, altura de 0,8 a 3 m, na direção X ou Z, e com a base a
uma altura do chão à escolha (0 = encostado no chão; mais alto = pendurado na parede). Não reflete a cena: é uma peça
bonita, sem custo de desempenho. Tudo passa por api.place_props (Ctrl+Z desfaz o espelho inteiro).
"""
FRAME_T = 0.12       # espessura da moldura
GLASS_T = 0.07       # espessura do vidro
BAND = 0.10          # altura de cada faixa da moldura
GLASS = (0.78, 0.90, 0.98)
FRAMES = (("Ouro", (0.80, 0.62, 0.20)), ("Madeira", (0.42, 0.26, 0.13)),
          ("Prata", (0.72, 0.74, 0.78)), ("Ébano", (0.12, 0.10, 0.10)))
MIN_W, MAX_W = 1, 6
MIN_H, MAX_H = 0.8, 3.0


def build(w, h, axis, lift, frame):
    """Grupos pro api.place_props, na célula (0, 0). `axis` = "x" (espelho ao longo do eixo X, fino em Z) ou "z";
    `lift` = altura da base; `frame` = índice da moldura. São 3 caixas empilhadas: moldura, vidro, moldura."""
    w = max(MIN_W, min(MAX_W, int(w)))
    h = max(MIN_H, min(MAX_H, float(h)))
    col = FRAMES[int(frame) % len(FRAMES)][1]
    glass_h = max(0.2, h - 2 * BAND)

    def box(t, hh, elev, color):
        size = (float(w), hh, t) if axis == "x" else (t, hh, float(w))
        return {"kind": "box", "cells": [(0, 0)], "elev": round(elev, 3), "size": size, "color": color}

    return [box(FRAME_T, BAND, lift, col),
            box(GLASS_T, glass_h, lift + BAND, GLASS),
            box(FRAME_T, BAND, lift + BAND + glass_h, col)]


class Panel:
    modal = False
    PW, PH = 300, 360

    def __init__(self, api):
        self.api = api
        self.open = False
        d = api.load_data({}) or {}
        self.w = int(d.get("w", 2))
        self.h = float(d.get("h", 1.8))
        self.axis = d.get("axis", "x") if d.get("axis") in ("x", "z") else "x"
        self.lift = float(d.get("lift", 0.0))
        self.frame = int(d.get("frame", 0)) % len(FRAMES)

    def toggle(self):
        self.open = not self.open

    def save(self):
        self.api.save_data({"w": self.w, "h": self.h, "axis": self.axis, "lift": self.lift, "frame": self.frame})

    def step(self, name, delta, lo, hi):
        v = getattr(self, name) + delta
        setattr(self, name, round(max(lo, min(hi, v)), 2) if isinstance(v, float) else max(lo, min(hi, v)))
        self.save()

    def cycle_frame(self):
        self.frame = (self.frame + 1) % len(FRAMES)
        self.save()

    def flip_axis(self):
        self.axis = "z" if self.axis == "x" else "x"
        self.save()

    def place(self):
        if self.api.is_player():
            self.api.say("Só o mestre constrói", 2.0)
            return
        groups = build(self.w, self.h, self.axis, self.lift, self.frame)
        cx, cz = self.api.view_cell()
        base = self.api.ground_at((cx, cz))
        for g in groups:
            g["elev"] = round(g["elev"] + base, 3)
        n = self.api.place_props(groups, (cx, cz))
        if n:
            self.api.say(f"Espelho colocado ({self.w} casa(s), {self.h:g} m). Ctrl+Z desfaz", 4.0)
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
        ui.text(x + 12, y + 10, "ESPELHO", c.TEXT)
        ui.button("esp:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy = x + 12, y + 44

        def row(label, name, shown, d, lo, hi, yy):
            ui.text(gx, yy + 6, label, c.TEXT)
            ui.button(f"esp:{name}-", gx + 150, yy, 30, 28, "-", center=True, on_click=lambda: self.step(name, -d, lo, hi))
            ui.text(gx + 190, yy + 6, shown, c.TEXT)
            ui.button(f"esp:{name}+", gx + 236, yy, 30, 28, "+", center=True, on_click=lambda: self.step(name, d, lo, hi))

        row("Largura (casas)", "w", str(self.w), 1, MIN_W, MAX_W, gy)
        row("Altura (m)", "h", f"{self.h:g}", 0.2, MIN_H, MAX_H, gy + 34)
        row("Base do chão (m)", "lift", f"{self.lift:g}", 0.25, 0.0, 2.0, gy + 68)
        ui.button("esp:axis", gx, gy + 108, PW - 24, 26, "Direção: " + ("ao longo de X" if self.axis == "x" else "ao longo de Z"),
                  center=True, on_click=self.flip_axis)
        ui.button("esp:frame", gx, gy + 138, PW - 24, 26, "Moldura: " + FRAMES[self.frame][0], center=True,
                  on_click=self.cycle_frame)
        ui.button("esp:go", gx, gy + 180, PW - 24, 34, "Colocar no centro da tela", center=True, active=True,
                  on_click=self.place)
        ui.text(gx, gy + 226, ui.fit_text("Peça decorativa: não reflete a cena.", PW - 24), c.DIM)
        ui.text(gx, gy + 246, ui.fit_text("Ctrl+Z desfaz o espelho inteiro.", PW - 24), c.DIM)


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Espelho", p.toggle)
