"""Mod Câmeras.

Enquadre a vista onde quiser (3D e 2D), clique em "Salvar vista atual" e ela vira uma câmera com nome.
"Ver" volta exatamente àquele enquadramento (ótimo pra cantinhos pequenos ou longe demais pra focar a mão).
"Atualizar" regrava a câmera com a vista de agora, "Voltar" retorna à vista de antes do último "Ver".
Vale pra todos (mestre e jogadores): é só a SUA vista, nada viaja pela rede. Fica salvo em mods_data/cameras.
"""
import glfw

PW, PH = 380, 520
ROWS = 7
MAX_CAMS = 40


def grab(app):
    c, c2 = app.camera, app.cam2d
    return {"t": [float(v) for v in c.target], "d": float(c.distance), "yaw": float(c.yaw), "pitch": float(c.pitch),
            "fly": bool(c.fly), "eye": [float(v) for v in c.eye], "cx": float(c2.cx), "cz": float(c2.cz),
            "ppc": float(c2.ppc)}


def apply(app, v):
    c, c2 = app.camera, app.cam2d
    c.target[:] = v["t"]
    c.distance, c.yaw, c.pitch = v["d"], v["yaw"], v["pitch"]
    c.fly = bool(v.get("fly", False))
    c.eye[:] = v["eye"]
    c2.cx, c2.cz = v["cx"], v["cz"]
    c2.ppc = min(max(v["ppc"], c2.min_ppc), c2.max_ppc)


def valid(v):
    try:
        return (len(v["t"]) == 3 and len(v["eye"]) == 3
                and all(isinstance(float(v[k]), float) for k in ("d", "yaw", "pitch", "cx", "cz", "ppc")))
    except (KeyError, TypeError, ValueError):
        return False


class Panel:
    modal = False

    def __init__(self, api):
        self.api = api
        self.open = False
        d = api.load_data({}) or {}
        self.cams = [c for c in d.get("cams", []) if isinstance(c, dict) and "name" in c and valid(c.get("v", {}))][:MAX_CAMS]
        self.name = ""
        self.focus = False
        self.top = 0
        self.back = None

    def save(self):
        self.api.save_data({"cams": self.cams})

    def toggle(self):
        self.open = not self.open
        self.focus = False

    def wants_keys(self):
        return self.open and self.focus

    def add(self):
        if len(self.cams) >= MAX_CAMS:
            self.api.say("Limite de câmeras atingido.", 3.0)
            return
        name = self.name.strip()[:22] or f"Câmera {len(self.cams) + 1}"
        base, n = name, 2
        while any(c["name"] == name for c in self.cams):
            name, n = f"{base} {n}", n + 1
        self.cams.append({"name": name, "v": grab(self.api.app)})
        self.name = ""
        self.save()
        self.api.say(f"Vista salva: {name}", 2.5)

    def go(self, i):
        if 0 <= i < len(self.cams):
            self.back = grab(self.api.app)
            apply(self.api.app, self.cams[i]["v"])

    def live(self, i):
        """Janelinha com a câmera ao vivo (só no núcleo novo; sem ele não faz nada)."""
        app = self.api.app
        if not hasattr(app, "set_pip"):
            self.api.say("Essa versão do Lichal ainda não tem câmera ao vivo. Atualize.", 3.5)
            return
        if 0 <= i < len(self.cams):
            app.set_pip(self.cams[i]["v"], self.cams[i]["name"])

    def update(self, i):
        if 0 <= i < len(self.cams):
            self.cams[i]["v"] = grab(self.api.app)
            self.save()
            self.api.say(f"{self.cams[i]['name']} atualizada.", 2.5)

    def remove(self, i):
        if 0 <= i < len(self.cams):
            del self.cams[i]
            self.save()

    def come_back(self):
        if self.back is not None:
            cur = grab(self.api.app)
            apply(self.api.app, self.back)
            self.back = cur

    def on_char(self, ch):
        if self.focus and ch.isprintable() and len(self.name) < 22:
            self.name += ch

    def on_key(self, key, mods, win):
        if key == glfw.KEY_ESCAPE:
            self.focus = False
        elif key == glfw.KEY_BACKSPACE:
            self.name = self.name[:-1]
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            self.add()

    def draw(self, ui, W, H):
        c = self.api.colors
        x = W - 64 - PW - 12
        h = min(PH, H - 170)
        y = H - 48 - 14 - h
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, "CÂMERAS", c.TEXT)
        ui.button("cm:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy, iw = x + 12, y + 40, PW - 24
        fw = iw - 140
        ui.textfield(gx, gy, fw, 28, self.name, "Nome da câmera (opcional)", self.focus)
        ui.hotspot("cm:field", gx, gy, fw, 28, lambda: setattr(self, "focus", True))
        ui.button("cm:add", gx + fw + 4, gy, 136, 28, "Salvar vista atual", center=True, active=True, on_click=self.add)
        ui.button("cm:back", gx, gy + 34, iw, 24, "Voltar à vista de antes", center=True, on_click=self.come_back)
        ly = gy + 66
        rh = 50
        self.top = max(0, min(self.top, max(0, len(self.cams) - ROWS)))
        if not self.cams:
            ui.text(gx, ly + 4, ui.fit_text("Nenhuma câmera. Enquadre e salve.", iw), c.DIM)
        for r in range(ROWS):
            i = self.top + r
            if i >= len(self.cams) or ly + r * rh + rh > y + h - 30:
                break
            ry = ly + r * rh
            ui.rect(gx, ry, iw, rh - 4, (0.1, 0.11, 0.15, 1.0))
            ui.text(gx + 8, ry + 4, ui.fit_text(self.cams[i]["name"], iw - 16), c.TEXT)
            ui.button(f"cm:go{i}", gx + 6, ry + 22, 70, 22, "Ver", center=True, active=True, on_click=lambda i=i: self.go(i))
            ui.button(f"cm:lv{i}", gx + 80, ry + 22, 84, 22, "Ao vivo", center=True, on_click=lambda i=i: self.live(i))
            ui.button(f"cm:up{i}", gx + 168, ry + 22, 90, 22, "Atualizar", center=True, on_click=lambda i=i: self.update(i))
            ui.button(f"cm:x{i}", gx + iw - 70, ry + 22, 64, 22, "Apagar", center=True, on_click=lambda i=i: self.remove(i))
        by = y + h - 28
        ui.button("cm:pu", gx + iw - 56, by, 26, 22, "^", center=True, on_click=lambda: setattr(self, "top", max(0, self.top - 1)))
        ui.button("cm:pd", gx + iw - 28, by, 26, 22, "v", center=True,
                  on_click=lambda: setattr(self, "top", min(max(0, len(self.cams) - ROWS), self.top + 1)))


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Câmeras", p.toggle)
