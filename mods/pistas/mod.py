"""Mod Pistas (handouts).

- Biblioteca pessoal de pistas: título, texto curto e uma imagem opcional (fica salva em mods_data/pistas).
- "Ver" abre a pista em tela grande (útil pra mostrar na chamada de vídeo / tela compartilhada).
- "Mandar pro chat" envia título + texto (e a imagem) pro chat da sala; os jogadores veem mesmo sem o mod.
"""
import glfw

PW, PH = 340, 520
TEXT_MAX, TITLE_MAX = 280, 40


class Panel:
    modal = False

    def __init__(self, api):
        self.api = api
        self.open = False
        d = api.load_data({}) or {}
        self.items = [i for i in d.get("items", []) if isinstance(i, dict)][:200]
        self.sel = 0 if self.items else -1
        self.top = 0
        self.focus = None          # "title" | "text" | None
        self.viewing = False

    # ------------------------------------------------------------ estado
    def save(self):
        self.api.save_data({"items": self.items})

    def toggle(self):
        self.open = not self.open
        self.focus = None
        self.viewing = False
        self.modal = False

    def wants_keys(self):
        return self.open and self.focus is not None

    def cur(self):
        return self.items[self.sel] if 0 <= self.sel < len(self.items) else None

    def new(self):
        self.items.append({"title": f"Pista {len(self.items) + 1}", "text": "", "img": ""})
        self.sel = len(self.items) - 1
        self.focus = "title"
        self.save()

    def delete(self):
        if self.cur() is None:
            return
        del self.items[self.sel]
        self.sel = min(self.sel, len(self.items) - 1)
        self.focus = None
        self.save()

    def pick_image(self):
        if self.cur() is not None:
            self.api.pick_file("Imagem da pista", "image", self.set_image)

    def set_image(self, path):
        it = self.cur()
        if it is not None and path:
            it["img"] = str(path)
            self.save()

    def clear_image(self):
        it = self.cur()
        if it is not None:
            it["img"] = ""
            self.save()

    def send_chat(self):
        it = self.cur()
        if it is None:
            return
        if not self.api.room_open():
            self.api.say("Abra uma sala pra mandar pro chat (ou use \"Ver\" e compartilhe a tela)", 4.0)
            return
        msg = f"[Pista] {it['title']}" + (f": {it['text']}" if it["text"] else "")
        try:
            ok = self.api.chat_post(msg, it["img"]) if it["img"] else self.api.chat_post(msg)
        except TypeError:                      # Lichal antigo: o chat do mod ainda não leva imagem
            ok = self.api.chat_post(msg)
            self.api.say("Atualize o Lichal pra mandar imagem; mandei só o texto", 4.0)
            return
        if not ok and it["img"]:
            ok = self.api.chat_post(msg)
            self.api.say("A imagem não pôde ir (muito pesada?). Mandei só o texto", 4.0)
        elif not ok:
            self.api.say("Calma: espere um instante pra mandar de novo", 2.0)

    def view(self):
        if self.cur() is not None:
            self.viewing = True
            self.modal = True

    def close_view(self):
        self.viewing = False
        self.modal = False

    # ------------------------------------------------------------ entrada
    def on_char(self, ch):
        it = self.cur()
        if it is None or self.focus is None or not ch.isprintable():
            return
        lim = TITLE_MAX if self.focus == "title" else TEXT_MAX
        if len(it[self.focus]) < lim:
            it[self.focus] += ch

    def on_key(self, key, mods, win):
        it = self.cur()
        if self.viewing:
            if key == glfw.KEY_ESCAPE:
                self.close_view()
            return
        if it is None or self.focus is None:
            return
        if key == glfw.KEY_ESCAPE or key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            self.focus = None
            self.save()
        elif key == glfw.KEY_TAB:
            self.focus = "text" if self.focus == "title" else "title"
        elif key == glfw.KEY_BACKSPACE:
            it[self.focus] = it[self.focus][:-1]
        elif key == glfw.KEY_V and mods & glfw.MOD_CONTROL:
            try:
                clip = glfw.get_clipboard_string(win) or b""
                clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
            except Exception:
                clip = ""
            lim = TITLE_MAX if self.focus == "title" else TEXT_MAX
            it[self.focus] = (it[self.focus] + "".join(c for c in clip if c.isprintable()))[:lim]

    def on_drop(self, paths):
        if paths and self.cur() is not None and not self.viewing:
            self.set_image(paths[0])

    # ------------------------------------------------------------ desenho
    def wrap(self, ui, text, width):
        lines, cur = [], ""
        for word in text.split(" "):
            t = (cur + " " + word).strip()
            if ui.text_width(t) <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines

    def draw_view(self, ui, W, H):
        c = self.api.colors
        it = self.cur()
        if it is None:
            self.close_view()
            return
        pw, ph = min(W - 80, 980), min(H - 80, 760)
        x, y = (W - pw) / 2, (H - ph) / 2
        ui.panel(x, y, pw, ph)
        ui.rect(x, y, pw, 3, c.ACCENT)
        ui.text(x + 16, y + 12, ui.fit_text(it["title"], pw - 140), c.TEXT)
        ui.button("pista:vclose", x + pw - 90, y + 8, 76, 26, "Fechar", center=True, on_click=self.close_view)
        ty = y + 46
        lines = self.wrap(ui, it["text"], pw - 32) if it["text"] else []
        th = len(lines) * (ui.line_h + 4) + 8
        if it["img"]:
            ui.image_view(x + 16, ty, pw - 32, ph - 60 - th, it["img"], 1.0, 0.5, 0.5)
            ty += ph - 60 - th + 8
        for ln in lines:
            ui.text(x + 16, ty, ln, c.TEXT)
            ty += ui.line_h + 4

    def draw(self, ui, W, H):
        if self.viewing:
            return self.draw_view(ui, W, H)
        c = self.api.colors
        x = W - 64 - PW - 12
        h = min(PH, H - 170)
        y = H - 48 - 14 - h
        ui.panel(x, y, PW, h)
        ui.rect(x, y, PW, 3, c.ACCENT)
        ui.text(x + 12, y + 10, "PISTAS", c.TEXT)
        ui.button("pista:close", x + PW - 70, y + 6, 60, 24, "Fechar", center=True, on_click=self.toggle)
        gx, gy, iw = x + 12, y + 40, PW - 24
        rows = 5
        self.top = max(0, min(self.top, max(0, len(self.items) - rows)))
        for r in range(rows):
            i = self.top + r
            if i >= len(self.items):
                break
            ui.button(f"pista:i{i}", gx, gy + r * 28, iw - 30, 26, self.items[i]["title"] or "(sem título)",
                      active=i == self.sel, on_click=lambda i=i: (setattr(self, "sel", i), setattr(self, "focus", None)))
        ui.button("pista:up", gx + iw - 26, gy, 26, 26, "^", center=True,
                  on_click=lambda: setattr(self, "top", max(0, self.top - 1)))
        ui.button("pista:dn", gx + iw - 26, gy + 28 * (rows - 1), 26, 26, "v", center=True,
                  on_click=lambda: setattr(self, "top", min(max(0, len(self.items) - rows), self.top + 1)))
        by = gy + rows * 28 + 4
        ui.button("pista:new", gx, by, iw // 2 - 3, 28, "Nova pista", center=True, active=True, on_click=self.new)
        ui.button("pista:del", gx + iw // 2 + 3, by, iw // 2 - 3, 28, "Apagar", center=True, on_click=self.delete)
        it = self.cur()
        fy = by + 40
        if it is None:
            ui.text(gx, fy, ui.fit_text("Crie uma pista pra começar", iw), c.DIM)
            return
        ui.text(gx, fy, "TÍTULO", c.DIM)
        ui.textfield(gx, fy + 18, iw, 28, it["title"], "Título", self.focus == "title")
        ui.hotspot("pista:ftitle", gx, fy + 18, iw, 28, lambda: setattr(self, "focus", "title"))
        ui.text(gx, fy + 54, "TEXTO (aparece no chat)", c.DIM)
        ui.textfield(gx, fy + 72, iw, 28, it["text"], "Texto da pista", self.focus == "text")
        ui.hotspot("pista:ftext", gx, fy + 72, iw, 28, lambda: setattr(self, "focus", "text"))
        ui.text(gx, fy + 108, ui.fit_text(f"{len(it['text'])}/{TEXT_MAX} letras", iw), c.DIM)
        iy = fy + 130
        ui.button("pista:img", gx, iy, iw - 70, 28, "Imagem..." if not it["img"] else "Trocar imagem", center=True,
                  on_click=self.pick_image)
        ui.button("pista:noimg", gx + iw - 66, iy, 66, 28, "Tirar", center=True, enabled=bool(it["img"]),
                  on_click=self.clear_image)
        if it["img"]:
            ui.image(gx, iy + 34, iw, 110, it["img"])
            iy += 118
        ui.text(gx, iy + 36, ui.fit_text("Dica: arraste uma imagem pra cá", iw), c.DIM)
        ay = iy + 62
        ui.button("pista:view", gx, ay, iw // 2 - 3, 32, "Ver em tela grande", center=True, on_click=self.view)
        ui.button("pista:send", gx + iw // 2 + 3, ay, iw // 2 - 3, 32, "Mandar pro chat", center=True, active=True,
                  on_click=self.send_chat)


def register(api):
    p = Panel(api)
    api.set_overlay(p)
    api.add_bar_button("Pistas", p.toggle)
