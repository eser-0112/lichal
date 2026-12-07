"""Mod Modificadores: lista de bônus por sistema (atributos, resistências, perícias), só local.

Oferece pro mod Dados (api.export): entries() -> [{"name", "value", "group"}] só com valores diferentes de 0.
"""
import glfw

SYSTEMS = ["D&D 5E / 5.5", "Tormenta20", "Ordem Paranormal", "Outro"]
_ATTR6 = ["Força", "Destreza", "Constituição", "Inteligência", "Sabedoria", "Carisma"]
GROUPS = {
    "D&D 5E / 5.5": [
        ("Atributos", _ATTR6),
        ("Resistências", ["Res. " + a for a in _ATTR6]),
        ("Perícias", ["Acrobacia", "Adestrar Animais", "Arcanismo", "Atletismo", "Atuação", "Enganação",
                      "Furtividade", "História", "Intimidação", "Intuição", "Investigação", "Medicina", "Natureza",
                      "Percepção", "Persuasão", "Prestidigitação", "Religião", "Sobrevivência"]),
        ("Outros", ["Bônus de proficiência", "Iniciativa", "Atq. corpo a corpo", "Atq. à distância", "Dano", "CD de magia"]),
    ],
    "Tormenta20": [
        ("Atributos", _ATTR6),
        ("Perícias", ["Acrobacia", "Adestramento", "Atletismo", "Atuação", "Cavalgar", "Conhecimento", "Cura",
                      "Diplomacia", "Enganação", "Fortitude", "Furtividade", "Guerra", "Iniciativa", "Intimidação",
                      "Intuição", "Investigação", "Jogatina", "Ladinagem", "Luta", "Misticismo", "Nobreza", "Ofício",
                      "Percepção", "Pilotagem", "Pontaria", "Reflexos", "Religião", "Sobrevivência", "Vontade"]),
        ("Outros", ["Ataque", "Dano", "CD de magia"]),
    ],
    "Ordem Paranormal": [
        ("Atributos", ["Agilidade", "Força", "Intelecto", "Presença", "Vigor"]),
        ("Perícias", ["Acrobacia", "Adestramento", "Artes", "Atletismo", "Atualidades", "Ciências", "Crime",
                      "Diplomacia", "Enganação", "Fortitude", "Furtividade", "Iniciativa", "Intimidação", "Intuição",
                      "Investigação", "Luta", "Medicina", "Ocultismo", "Percepção", "Pilotagem", "Pontaria",
                      "Profissão", "Reflexos", "Religião", "Sobrevivência", "Tática", "Tecnologia", "Vontade"]),
        ("Outros", ["Ataque", "Dano"]),
    ],
    "Outro": [],
}
COL_W, ROW_H = 300, 28


class Store:
    """Dados guardados: {"system": str, "values": {sistema: {nome: int}}, "custom": {sistema: [nomes]}}."""

    def __init__(self, api):
        self.api = api
        d = api.load_data({}) or {}
        self.system = d.get("system") if d.get("system") in SYSTEMS else SYSTEMS[0]
        self.values = d.get("values") if isinstance(d.get("values"), dict) else {}
        self.custom = d.get("custom") if isinstance(d.get("custom"), dict) else {}

    def save(self):
        self.api.save_data({"system": self.system, "values": self.values, "custom": self.custom})

    def rows(self):
        groups = [(g, list(names)) for g, names in GROUPS[self.system]]
        extra = [n for n in self.custom.get(self.system, []) if isinstance(n, str)]
        if extra or self.system == "Outro":
            groups.append(("Meus" if self.system != "Outro" else "Modificadores", extra))
        return groups

    def get(self, name):
        v = self.values.get(self.system, {}).get(name, 0)
        return v if isinstance(v, int) else 0

    def set(self, name, v):
        self.values.setdefault(self.system, {})[name] = max(-99, min(99, int(v)))
        self.save()

    def add_custom(self, name):
        name = name.strip()[:24]
        if not name:
            return False
        lst = self.custom.setdefault(self.system, [])
        if name in lst or any(name in names for _g, names in GROUPS[self.system]):
            return False
        lst.append(name)
        self.save()
        return True

    def remove_custom(self, name):
        lst = self.custom.get(self.system, [])
        if name in lst:
            lst.remove(name)
            self.values.get(self.system, {}).pop(name, None)
            self.save()

    def entries(self):
        out = []
        for g, names in self.rows():
            for n in names:
                v = self.get(n)
                if v:
                    out.append({"name": n, "value": v, "group": g})
        return out


class Window:
    modal = True

    def __init__(self, api, store=None):
        self.api = api
        self.store = store or Store(api)
        self.open = False
        self.focus = None        # nome do modificador sendo digitado, ou "@novo"
        self.buf = ""
        self.new_name = ""

    def toggle(self):
        self.open = not self.open
        if not self.open:
            self._commit()

    def wants_keys(self):
        return True

    def _commit(self):
        if self.focus and self.focus != "@novo":
            try:
                v = int(self.buf.replace("+", "")) if self.buf not in ("", "-") else 0
            except ValueError:
                v = 0
            self.store.set(self.focus, v)
        self.focus, self.buf = None, ""

    def _focus(self, name):
        self._commit()
        self.focus = name
        if name != "@novo":
            self.buf = str(self.store.get(name)) if self.store.get(name) else ""

    def bump(self, name, d):
        self._commit()
        self.store.set(name, self.store.get(name) + d)

    def set_system(self, s):
        self._commit()
        self.store.system = s
        self.store.save()

    def on_char(self, ch):
        if self.focus == "@novo":
            if ch.isprintable() and len(self.new_name) < 24:
                self.new_name += ch
        elif self.focus and (ch.isdigit() or (ch == "-" and not self.buf)) and len(self.buf) < 3:
            self.buf += ch

    def on_key(self, key, mods, win):
        if key == glfw.KEY_ESCAPE:
            if self.focus:
                self.focus, self.buf, self.new_name = None, "", ""
            else:
                self.toggle()
        elif key == glfw.KEY_BACKSPACE:
            if self.focus == "@novo":
                self.new_name = self.new_name[:-1]
            else:
                self.buf = self.buf[:-1]
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            if self.focus == "@novo":
                if self.store.add_custom(self.new_name):
                    self.new_name = ""
            else:
                self._commit()

    def draw(self, ui, W, H):
        c = self.api.colors
        st = self.store
        ui.rect(0, 0, W, H, (0, 0, 0, 0.62))
        bw, bh = min(W - 40, 960), min(H - 40, 620)
        x0, y0 = (W - bw) / 2, (H - bh) / 2
        ui.panel(x0, y0, bw, bh)
        ui.rect(x0, y0, bw, 3, c.ACCENT)
        ui.text(x0 + 16, y0 + 14, "MODIFICADORES", c.TEXT)
        ui.button("mod:m:close", x0 + bw - 100, y0 + 8, 88, 26, "Fechar", center=True, on_click=self.toggle)
        x = x0 + 16
        sw = (bw - 32 - 12) / 4
        for i, s in enumerate(SYSTEMS):
            ui.button(f"mod:m:sys:{i}", x + i * (sw + 4), y0 + 44, sw, 28, s, center=True, active=st.system == s,
                      on_click=lambda s=s: self.set_system(s))
        ui.text(x, y0 + 80, ui.fit_text("Clique no número e digite, ou use - e +. Só aparecem no Dados os que não forem 0.",
                                        bw - 32), c.DIM)
        top = y0 + 108
        cols = max(1, int((bw - 32) // COL_W))
        col, y = 0, top
        per_col = int((bh - 108 - 70) // ROW_H)
        used = 0
        for g, names in st.rows():
            if used and used + 2 > per_col:
                col, used = col + 1, 0
            if col >= cols:
                break
            cx = x + col * COL_W
            ui.text(cx, top + used * ROW_H + 4, g.upper(), c.DIM)
            used += 1
            for n in names:
                if used >= per_col:
                    col, used = col + 1, 0
                    if col >= cols:
                        break
                    cx = x + col * COL_W
                ry = top + used * ROW_H
                self._row(ui, cx, ry, COL_W - 14, n, g in ("Meus", "Modificadores"))
                used += 1
        ny = y0 + bh - 52
        ui.text(x, ny - 18, "NOVO MODIFICADOR", c.DIM)
        ui.textfield(x, ny, 300, 30, self.new_name, "Nome (ex.: Ataque com arco)", self.focus == "@novo")
        ui._reg({"id": "mod:m:newf", "kind": "button", "x": x, "y": ny, "w": 300, "h": 30,
                 "on_click": lambda: self._focus("@novo"), "on_press": None})
        ui.button("mod:m:add", x + 308, ny, 110, 30, "Adicionar", center=True,
                  on_click=lambda: st.add_custom(self.new_name) and setattr(self, "new_name", ""))

    def _row(self, ui, x, y, w, name, removable):
        c = self.api.colors
        st = self.store
        label_w = w - 118 - (22 if removable else 0)
        ui.text(x, y + 5, ui.fit_text(name, label_w), c.TEXT)
        bx = x + label_w + 4
        ui.button(f"mod:m:-:{name}", bx, y, 24, 24, "-", center=True, on_click=lambda n=name: self.bump(n, -1))
        focused = self.focus == name
        txt = (self.buf + "_") if focused else (f"{st.get(name):+d}" if st.get(name) else "0")
        ui.button(f"mod:m:v:{name}", bx + 26, y, 44, 24, txt, center=True, active=focused,
                  on_click=lambda n=name: self._focus(n))
        ui.button(f"mod:m:+:{name}", bx + 72, y, 24, 24, "+", center=True, on_click=lambda n=name: self.bump(n, 1))
        if removable:
            ui.button(f"mod:m:x:{name}", bx + 100, y, 20, 24, "x", center=True,
                      on_click=lambda n=name: st.remove_custom(n))


class Exports:
    def __init__(self, store):
        self._s = store

    def entries(self):
        return self._s.entries()

    def system(self):
        return self._s.system


def register(api):
    win = Window(api)
    api.set_overlay(win)
    api.add_bar_button("Modific.", win.toggle)
    api.export(Exports(win.store))
