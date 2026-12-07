"""Mod Criador de Tokens.

Monta um personagem .json do Lichal sem sair do programa (é a mesma coisa de tools/criar_personagem.py):
nome, imagens (mini 2D, frente, costas, caído), modelo 3D opcional com escala/giro, e tamanho do token.
"Criar" grava o arquivo em mods_data/criador_tokens/ e, se for o mestre, já importa em Meus.
Dica: arraste a imagem pra cima do painel que ela entra no campo selecionado.
"""
import os
import re
import tempfile
import types

import glfw

PW, PH = 380, 560
SLOTS = (("mini", "Mini 2D (tabuleiro)"), ("front", "Frente (3D)"), ("back", "Costas (3D)"), ("down", "Caído (3D)"))


class Panel:
    modal = False

    def __init__(self, api):
        self.api = api
        self.open = False
        self.name = ""
        self.focus = False
        self.files = {k: "" for k, _ in SLOTS}
        self.model = ""
        self.mscale = 4.0
        self.yaw = 0
        self.flip = False
        self.size = 1.0
        self.slot = "mini"

    def toggle(self):
        self.open = not self.open
        self.focus = False

    def wants_keys(self):
        return self.open and self.focus

    # ------------------------------------------------------------ arquivos
    def pick(self, slot):
        self.slot = slot
        self.api.pick_file("Imagem: " + dict(SLOTS)[slot], "image", lambda p, s=slot: self.files.__setitem__(s, str(p)))

    def pick_model(self):
        self.api.pick_file("Modelo 3D (STL, OBJ, PLY, GLB)", "model", lambda p: setattr(self, "model", str(p)))

    def on_drop(self, paths):
        for p in paths[:1]:
            ext = os.path.splitext(p)[1].lower()
            if ext in (".stl", ".obj", ".ply", ".glb"):
                self.model = p
            else:
                self.files[self.slot] = p

    def step(self, name, d, lo, hi, nd=1):
        setattr(self, name, round(max(lo, min(hi, getattr(self, name) + d)), nd))

    # ------------------------------------------------------------ criar
    def create(self):
        if not self.name.strip():
            self.api.say("Dê um nome ao personagem", 3.0)
            return None
        base = self.files["front"] or self.files["mini"] or self.files["back"]
        if not base:
            self.api.say("Escolha pelo menos uma imagem", 3.0)
            return None
        from vtt import charfile, models
        from vtt.images import pretty_name
        layer = types.SimpleNamespace(name="Normal", front=self.files["front"] or base, back=self.files["back"],
                                      mini=self.files["mini"] or base, down=self.files["down"], visible=True)
        out_dir = os.path.join(self.api.data_dir, "personagens")
        os.makedirs(out_dir, exist_ok=True)
        slug = re.sub(r"[^\w\-]+", "_", self.name.strip()) or "personagem"
        out = os.path.join(out_dir, slug + ".json")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                model = None
                if self.model:
                    lm, _tris = models.import_model(self.model, tmp)
                    model = {"path": lm, "mscale": self.mscale, "yaw": float(self.yaw), "flip": 1 if self.flip else 0}
                charfile.export_character(out, self.name.strip(), [layer], sizes=(self.size,) * 3, model=model)
        except models.ModelError as e:
            self.api.say(f"Modelo não serve: {e}", 5.0)
            return None
        except (ValueError, OSError) as e:
            self.api.say(f"Não deu: {e}", 5.0)
            return None
        self.api.say(f"Personagem salvo: {os.path.basename(out)}", 4.0)
        imp = getattr(self.api.app, "import_character_file", None)
        if imp is not None:
            imp(out)
        return out

    # ------------------------------------------------------------ entrada
    def on_char(self, ch):
        if self.focus and ch.isprintable() and len(self.name) < 32:
            self.name += ch

    def on_key(self, key, mods, win):
        if key in (glfw.KEY_ESCAPE, glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            self.focus = False
        elif key == glfw.KEY_BACKSPACE:
            self.name = self.name[:-1]

    # ------------------------------------------------------------ desenho
    def draw(self, ui, W, H):
        c = self.api.colors
        x = W - 64 - PW - 12
        h = min(PH, H - 170)
        y = H - 48 - 14 - h
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, "CRIADOR DE TOKENS", c.TEXT)
        ui.button("ct:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy, iw = x + 12, y + 40, PW - 24
        ui.text(gx, gy, "NOME", c.DIM)
        ui.textfield(gx, gy + 18, iw, 28, self.name, "Nome do personagem", self.focus)
        ui.hotspot("ct:field", gx, gy + 18, iw, 28, lambda: setattr(self, "focus", True))
        sy = gy + 56
        for i, (k, label) in enumerate(SLOTS):
            f = self.files[k]
            ui.button(f"ct:s{k}", gx, sy + i * 34, iw - 40, 30,
                      label + ": " + (os.path.basename(f) if f else "escolher..."), active=self.slot == k,
                      thumb=f or None, on_click=lambda k=k: self.pick(k))
            ui.button(f"ct:x{k}", gx + iw - 36, sy + i * 34, 36, 30, "x", center=True, enabled=bool(f),
                      on_click=lambda k=k: self.files.__setitem__(k, ""))
        my = sy + len(SLOTS) * 34 + 6
        ui.button("ct:model", gx, my, iw - 40, 30, "Modelo 3D: " + (os.path.basename(self.model) if self.model else "(opcional)"),
                  on_click=self.pick_model)
        ui.button("ct:xmodel", gx + iw - 36, my, 36, 30, "x", center=True, enabled=bool(self.model),
                  on_click=lambda: setattr(self, "model", ""))

        def row(label, name, d, lo, hi, yy, fmt="{}"):
            ui.text(gx, yy + 6, label, c.TEXT)
            ui.button(f"ct:{name}-", gx + 190, yy, 30, 28, "-", center=True, on_click=lambda: self.step(name, -d, lo, hi))
            ui.text(gx + 230, yy + 6, fmt.format(getattr(self, name)), c.TEXT)
            ui.button(f"ct:{name}+", gx + 290, yy, 30, 28, "+", center=True, on_click=lambda: self.step(name, d, lo, hi))

        ry = my + 40
        if self.model:
            row("Largura do modelo (células)", "mscale", 0.5, 0.5, 30, ry)
            row("Giro do modelo (graus)", "yaw", 45, -180, 180, ry + 32, "{:.0f}")
            ui.button("ct:flip", gx, ry + 64, iw, 26, "Modelo deitado de lado: " + ("sim" if self.flip else "não"), center=True,
                      active=self.flip, on_click=lambda: setattr(self, "flip", not self.flip))
            ry += 98
        row("Tamanho do token", "size", 0.25, 0.3, 4.0, ry, "{:.2f}")
        ui.button("ct:go", gx, ry + 42, iw, 34, "Criar e importar", center=True, active=True, on_click=self.create)
        ui.text(gx, ry + 84, ui.fit_text("Arraste imagens ou modelos pra cá. O .json fica em", iw), c.DIM)
        ui.text(gx, ry + 102, ui.fit_text("mods_data/criador_tokens/personagens.", iw), c.DIM)


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Criar token", p.toggle)
