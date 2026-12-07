"""Mod Dados.

- Sequência d4 d6 d8 d10 d12 d20 d100, quantidade, e um campo pra escrever qualquer dado (1d20+5, 3d6-1, 2d20kh1).
- Se o mod Modificadores estiver instalado, dá pra marcar bônus (Destreza, Furtividade...) e eles são somados.
- O resultado vai pro chat da sala como uma frase ("rolou 1d20+5: [14] +5 = 19"); o histórico daqui é lido do chat,
  então quem não tem o mod vê as jogadas no chat normal e nada de código viaja pela rede.
- Mestre: joga escondido (só ele vê), a menos que ligue "Mostrar meus dados".
"""
import random
import re

import glfw

DICE = [4, 6, 8, 10, 12, 20, 100]
MAX_DICE, MAX_SIDES, MAX_TERMS = 50, 1000, 8
PW, PH = 310, 500
ROLL_RE = re.compile(r"^rolou (.+?): (.+) = (-?\d+)(?: \((.*)\))?$")
_TERM = re.compile(r"([+-]?)\s*(?:(\d*)d(\d+)(?:(k[hl])(\d+))?|(\d+))", re.I)


def parse(expr):
    """'1d20+5' -> [(sinal, ('d', n, lados, keep, k)) | (sinal, ('c', valor))]. None se não entender."""
    s = re.sub(r"\s+", "", expr or "").lower()
    if not s:
        return None
    pos, terms = 0, []
    while pos < len(s):
        m = _TERM.match(s, pos)
        if not m or m.end() == pos:
            return None
        sign = -1 if m.group(1) == "-" else 1
        if pos > 0 and not m.group(1):
            return None
        if m.group(3):
            n = int(m.group(2) or 1)
            sides = int(m.group(3))
            keep = (m.group(4), int(m.group(5))) if m.group(4) else None
            if not (1 <= n <= MAX_DICE and 2 <= sides <= MAX_SIDES) or (keep and not 1 <= keep[1] <= n):
                return None
            terms.append((sign, ("d", n, sides, keep)))
        else:
            terms.append((sign, ("c", int(m.group(6)))))
        pos = m.end()
    return terms if 0 < len(terms) <= MAX_TERMS else None


def roll(terms, rng=random):
    """Rola. Devolve (total, texto_dos_dados) ex.: (19, '[14] +5')."""
    total, parts = 0, []
    for sign, t in terms:
        if t[0] == "d":
            _k, n, sides, keep = t
            rolls = [rng.randint(1, sides) for _ in range(n)]
            used = rolls
            if keep:
                order = sorted(rolls, reverse=(keep[0] == "kh"))
                used = order[:keep[1]]
            val = sum(used)
            shown = "[" + ",".join(str(r) for r in rolls) + "]" if len(rolls) <= 12 else f"[{n} dados]"
            if keep:
                shown += f"->{','.join(str(r) for r in used)}"
            parts.append(("-" if sign < 0 else ("+" if parts else "")) + shown)
        else:
            val = t[1]
            parts.append(("-" if sign < 0 else "+") + str(val) if parts or sign < 0 else str(val))
        total += sign * val
    return total, " ".join(parts)


def expr_text(terms):
    out = ""
    for sign, t in terms:
        piece = f"{t[1]}d{t[2]}" + (f"{t[3][0]}{t[3][1]}" if t[3] else "") if t[0] == "d" else str(t[1])
        out += (("-" if sign < 0 else "+") if out or sign < 0 else "") + piece
    return out


class Panel:
    modal = False

    def __init__(self, api):
        self.api = api
        self.open = False
        self.qty = 1
        self.text = ""
        self.focus = False
        self.picked = set()
        self.show_mods = False
        self.show_host = bool((api.load_data({}) or {}).get("show_host", False))
        self.local = []          # jogadas só minhas: (posição no chat, texto)
        self.scroll = 0
        self._ui = None

    # ------------------------------------------------------------ estado
    def toggle(self):
        self.open = not self.open
        self.focus = False

    def wants_keys(self):
        return self.open and self.focus

    def mods_api(self):
        return self.api.other("modificadores")

    def mod_entries(self):
        m = self.mods_api()
        try:
            return m.entries() if m is not None else []
        except Exception:
            return []

    def set_show_host(self):
        self.show_host = not self.show_host
        d = self.api.load_data({}) or {}
        d["show_host"] = self.show_host
        self.api.save_data(d)

    # ------------------------------------------------------------ jogar
    def do_roll(self, expr, label=""):
        terms = parse(expr)
        if terms is None:
            self.api.say("Não entendi o dado. Exemplos: 1d20+5, 3d6, 2d20kh1", 4.0)
            return
        bonus = [e for e in self.mod_entries() if e["name"] in self.picked]
        for e in bonus:
            terms.append((1 if e["value"] >= 0 else -1, ("c", abs(e["value"]))))
        names = ", ".join(e["name"] for e in bonus)
        total, shown = roll(terms)
        text = f"rolou {expr_text(terms)}: {shown} = {total}" + (f" ({names})" if names else "")
        hidden = (not self.api.is_player()) and not self.show_host and self.api.room_open()
        if hidden or not self.api.room_open():
            self.local.append((len(self.api.chat_messages()), text, hidden))
            del self.local[:-40]
        else:
            if not self.api.chat_post(text):
                self.api.say("Calma: espere um instante pra jogar de novo", 2.0)
        self.scroll = 0

    def roll_die(self, sides):
        self.do_roll(f"{self.qty}d{sides}")

    def roll_typed(self):
        self.do_roll(self.text)
        self.text = ""

    def history(self):
        """[(quem, texto, escondido)] em ordem; do chat (todos) + jogadas só minhas."""
        out = []
        chat = self.api.chat_messages()
        loc = list(self.local)
        for i, m in enumerate(chat):
            while loc and loc[0][0] <= i:
                out.append((self.api.my_name(), loc[0][1], loc.pop(0)[2]))
            t = str(m.get("text", ""))
            if t.startswith("rolou ") and ROLL_RE.match(t):
                out.append((str(m.get("from", "?")), t, False))
        for p, t, h in loc:
            out.append((self.api.my_name(), t, h))
        return out

    # ------------------------------------------------------------ entrada
    def on_char(self, ch):
        if self.focus and ch.isprintable() and len(self.text) < 40:
            self.text += ch

    def on_key(self, key, mods, win):
        if key == glfw.KEY_ESCAPE:
            self.focus = False
        elif key == glfw.KEY_BACKSPACE:
            self.text = self.text[:-1]
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            self.roll_typed()
        elif key == glfw.KEY_V and mods & glfw.MOD_CONTROL:
            try:
                clip = glfw.get_clipboard_string(win) or b""
                clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
            except Exception:
                clip = ""
            self.text = (self.text + "".join(c for c in clip if c.isprintable()))[:40]

    # ------------------------------------------------------------ desenho
    def draw(self, ui, W, H):
        c = self.api.colors
        x = W - 64 - PW - 12
        h = min(PH, H - 170)
        y = H - 48 - 14 - h        # sobe da barra de baixo, pra não cobrir a caixa da sala no topo
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, "DADOS", c.TEXT)
        ui.button("dado:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy = x + 12, y + 40
        bw = (PW - 24 - 6 * 3) / 4
        for i, s in enumerate(DICE):
            ui.button(f"dado:d{s}", gx + (i % 4) * (bw + 3), gy + (i // 4) * 34, bw, 30, f"d{s}", center=True,
                      on_click=lambda s=s: self.roll_die(s))
        ui.button("dado:qless", gx + 3 * (bw + 3), gy + 34, 22, 30, "-", center=True,
                  on_click=lambda: setattr(self, "qty", max(1, self.qty - 1)))
        ui.text(gx + 3 * (bw + 3) + 2, gy + 68, f"x{self.qty}", c.TEXT)
        ui.button("dado:qmore", gx + 3 * (bw + 3) + 24, gy + 34, 22, 30, "+", center=True,
                  on_click=lambda: setattr(self, "qty", min(20, self.qty + 1)))
        ty = gy + 92
        ui.text(gx, ty - 2, "OU ESCREVA (ex.: 1d20+5)", c.DIM)
        ui.textfield(gx, ty + 18, PW - 24 - 76, 30, self.text, "1d20+5", self.focus)
        ui._reg({"id": "dado:field", "kind": "button", "x": gx, "y": ty + 18, "w": PW - 24 - 76, "h": 30,
                 "on_click": lambda: setattr(self, "focus", True), "on_press": None})
        ui.button("dado:go", gx + PW - 24 - 72, ty + 18, 72, 30, "Rolar", center=True, active=True,
                  on_click=self.roll_typed)
        my = ty + 56
        entries = self.mod_entries()
        if self.mods_api() is not None:
            tag = ", ".join(sorted(self.picked)) if self.picked else "nenhum"
            ui.button("dado:mods", gx, my, PW - 24, 26, ui.fit_text("Bônus: " + tag, PW - 36), center=True,
                      active=self.show_mods, on_click=lambda: setattr(self, "show_mods", not self.show_mods))
            my += 30
            if self.show_mods:
                if not entries:
                    ui.text(gx, my + 2, ui.fit_text("Preencha seus bônus no mod Modificadores", PW - 24), c.DIM)
                    my += 22
                for e in entries[:8]:
                    on = e["name"] in self.picked
                    ui.button(f"dado:b:{e['name']}", gx, my, PW - 24, 22,
                              ui.fit_text(f"{e['name']}  {e['value']:+d}", PW - 36), active=on,
                              on_click=lambda n=e["name"]: self.picked.symmetric_difference_update({n}))
                    my += 24
        if not self.api.is_player():
            ui.button("dado:host", gx, my, PW - 24, 24, "Mostrar meus dados: " + ("sim" if self.show_host else "não"),
                      center=True, active=self.show_host, on_click=self.set_show_host)
            my += 28
        my += 4
        ui.text(gx, my, "HISTÓRICO" + ("" if self.api.room_open() else " (sem sala: só seus)"), c.DIM)
        my += 20
        hist = self.history()
        rows = int((y + h - my - 8) // (ui.line_h * 2 + 8))
        if rows < 1:
            return
        for who, text, hidden in reversed(hist[-rows:]):
            ui.text(gx, my, ui.fit_text(who + (" (escondido)" if hidden else ""), PW - 24),
                    (0.7, 0.7, 0.75, 1.0) if hidden else c.ACCENT)
            ui.text(gx, my + ui.line_h + 1, ui.fit_text(text.replace("rolou ", "", 1), PW - 24), c.TEXT)
            my += ui.line_h * 2 + 8


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Dados", p.toggle)
