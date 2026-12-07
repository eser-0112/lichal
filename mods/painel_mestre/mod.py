"""Mod Painel do Mestre.

- Lista de combatentes: nome, iniciativa e vida (HP). Adiciona os tokens do mapa de uma vez ou um a um.
- "Rolar d20 pra todos" sorteia a iniciativa; a lista fica ordenada da maior pra menor.
- "Próximo turno" passa a vez (conta a rodada), seleciona o token da vez e anuncia no chat da sala.
- Tudo fica salvo em mods_data/painel_mestre e é só do mestre: nada disso viaja pela rede além do aviso de turno.
"""
import random

import glfw

PW, PH = 410, 560
ROWS = 5
MAX_ENT = 60


class Panel:
    modal = False

    def __init__(self, api):
        self.api = api
        self.open = False
        d = api.load_data({}) or {}
        self.ents = [e for e in d.get("ents", []) if isinstance(e, dict) and "name" in e][:MAX_ENT]
        self.turn = int(d.get("turn", 0))
        self.round = int(d.get("round", 1))
        self.say_chat = bool(d.get("say_chat", True))
        self.name = ""
        self.focus = False
        self.top = 0

    # ------------------------------------------------------------ estado
    def save(self):
        self.api.save_data({"ents": self.ents, "turn": self.turn, "round": self.round, "say_chat": self.say_chat})

    def toggle(self):
        self.open = not self.open
        self.focus = False

    def wants_keys(self):
        return self.open and self.focus

    def sort(self):
        cur = self.ents[self.turn]["name"] if 0 <= self.turn < len(self.ents) else None
        self.ents.sort(key=lambda e: -int(e.get("init", 0)))
        if cur is not None:
            self.turn = next((i for i, e in enumerate(self.ents) if e["name"] == cur), 0)

    def add(self, name, hp=0):
        name = str(name).strip()[:24]
        if not name or len(self.ents) >= MAX_ENT:
            return False
        if any(e["name"] == name for e in self.ents):
            n = 2
            while any(e["name"] == f"{name} {n}" for e in self.ents):
                n += 1
            name = f"{name} {n}"
        self.ents.append({"name": name, "init": 0, "hp": int(hp), "max": int(hp)})
        return True

    def add_typed(self):
        if self.add(self.name):
            self.name = ""
            self.save()

    def add_tokens(self):
        sc = getattr(self.api.app, "scene", None)
        n = 0
        for t in getattr(sc, "tokens", []) or []:
            if getattr(t, "ride", False):
                continue
            if any(e["name"] == t.name for e in self.ents):
                continue
            n += self.add(t.name)
        self.api.say(f"{n} token(s) adicionado(s)" if n else "Não há tokens novos no mapa", 3.0)
        self.save()

    def remove(self, i):
        if 0 <= i < len(self.ents):
            del self.ents[i]
            if self.turn > i or self.turn >= len(self.ents):
                self.turn = max(0, self.turn - 1)
            self.save()

    def roll_all(self):
        for e in self.ents:
            e["init"] = random.randint(1, 20)
        self.turn, self.round = 0, 1
        self.sort()
        self.save()

    def bump(self, i, key, delta):
        e = self.ents[i]
        e[key] = max(-999, min(9999, int(e.get(key, 0)) + delta))
        if key == "init":
            self.sort()
        self.save()

    def reset(self):
        self.turn, self.round = 0, 1
        self.save()

    def select_token(self, name):
        app = self.api.app
        for t in getattr(getattr(app, "scene", None), "tokens", []) or []:
            if t.name == name and not getattr(t, "ride", False):
                try:
                    app.selected = t
                except Exception:
                    pass
                return

    def next_turn(self):
        if not self.ents:
            return
        self.turn += 1
        if self.turn >= len(self.ents):
            self.turn, self.round = 0, self.round + 1
        who = self.ents[self.turn]["name"]
        self.select_token(who)
        if self.say_chat and self.api.room_open() and not self.api.is_player():
            self.api.chat_post(f"Rodada {self.round}: turno de {who}")
        self.save()

    # ------------------------------------------------------------ entrada
    def on_char(self, ch):
        if self.focus and ch.isprintable() and len(self.name) < 24:
            self.name += ch

    def on_key(self, key, mods, win):
        if key == glfw.KEY_ESCAPE:
            self.focus = False
        elif key == glfw.KEY_BACKSPACE:
            self.name = self.name[:-1]
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            self.add_typed()

    # ------------------------------------------------------------ desenho
    def draw(self, ui, W, H):
        c = self.api.colors
        x = W - 64 - PW - 12
        h = min(PH, H - 170)
        y = H - 48 - 14 - h
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, f"PAINEL DO MESTRE   Rodada {self.round}", c.TEXT)
        ui.button("pm:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy, iw = x + 12, y + 40, PW - 24
        half = iw // 2 - 3
        ui.button("pm:next", gx, gy, half, 32, "Próximo turno", center=True, active=True, on_click=self.next_turn)
        ui.button("pm:roll", gx + half + 6, gy, half, 32, "Rolar d20 pra todos", center=True, on_click=self.roll_all)
        ui.button("pm:tokens", gx, gy + 38, half, 26, "Pegar tokens do mapa", center=True, on_click=self.add_tokens)
        ui.button("pm:reset", gx + half + 6, gy + 38, half, 26, "Zerar rodada", center=True, on_click=self.reset)
        ay = gy + 72
        fw = iw - 74
        ui.textfield(gx, ay, fw, 28, self.name, "Nome do combatente", self.focus)
        ui.hotspot("pm:field", gx, ay, fw, 28, lambda: setattr(self, "focus", True))
        ui.button("pm:add", gx + fw + 4, ay, 70, 28, "Incluir", center=True, on_click=self.add_typed)
        ly = ay + 38
        rh = 58
        self.top = max(0, min(self.top, max(0, len(self.ents) - ROWS)))
        if not self.ents:
            ui.text(gx, ly + 4, ui.fit_text("Ninguém na lista ainda.", iw), c.DIM)
        for r in range(ROWS):
            i = self.top + r
            if i >= len(self.ents):
                break
            e = self.ents[i]
            ry = ly + r * rh
            now = i == self.turn
            ui.rect(gx, ry, iw, rh - 4, (0.16, 0.2, 0.3, 1.0) if now else (0.1, 0.11, 0.15, 1.0))
            ui.text(gx + 8, ry + 4, ui.fit_text(("> " if now else "") + e["name"], iw - 190), c.ACCENT if now else c.TEXT)
            bx = gx + iw - 176
            ui.text(bx - 34, ry + 4, "Ini", c.DIM)
            ui.button(f"pm:i-{i}", bx, ry + 2, 24, 22, "-", center=True, on_click=lambda i=i: self.bump(i, "init", -1))
            ui.text(bx + 28, ry + 4, f"{e['init']:>2}", c.TEXT)
            ui.button(f"pm:i+{i}", bx + 56, ry + 2, 24, 22, "+", center=True, on_click=lambda i=i: self.bump(i, "init", 1))
            ui.button(f"pm:x{i}", gx + iw - 28, ry + 2, 24, 22, "x", center=True, on_click=lambda i=i: self.remove(i))
            hy = ry + 28
            ui.text(gx + 8, hy + 3, f"HP {e['hp']}", c.TEXT if e["hp"] > 0 else (0.9, 0.4, 0.4, 1.0))
            for k, (lab, d) in enumerate((("-5", -5), ("-1", -1), ("+1", 1), ("+5", 5))):
                ui.button(f"pm:h{i}{lab}", gx + 90 + k * 40, hy, 36, 22, lab, center=True,
                          on_click=lambda i=i, d=d: self.bump(i, "hp", d))
        ui.button("pm:up", gx + iw - 56, ly + ROWS * rh, 26, 22, "^", center=True,
                  on_click=lambda: setattr(self, "top", max(0, self.top - 1)))
        ui.button("pm:dn", gx + iw - 28, ly + ROWS * rh, 26, 22, "v", center=True,
                  on_click=lambda: setattr(self, "top", min(max(0, len(self.ents) - ROWS), self.top + 1)))
        ui.button("pm:chat", gx, ly + ROWS * rh, iw - 66, 22,
                  "Avisar o turno no chat: " + ("sim" if self.say_chat else "não"), center=True, active=self.say_chat,
                  on_click=lambda: (setattr(self, "say_chat", not self.say_chat), self.save()))


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Mestre", p.toggle)
