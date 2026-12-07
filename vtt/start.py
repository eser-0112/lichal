"""Tela inicial: sala nova, abrir sala salva (com a opção de abrir pra jogadores) ou entrar na sala de outro mestre
(IP + código de 4 caracteres)."""
from .rooms import TEMPLATES
from .ui import ACCENT, BTN, BTN_ACTIVE, BTN_HOVER, DIM, PANEL_BG, TEXT, TRACK

NAME_MAX = 40
IP_CHARS = set("0123456789.:abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-")
from .net import CODE_ALPHABET, PORT, local_addresses, make_code  # noqa: E402
CARD_W = 640
ROW_H = 54
VISIBLE_ROWS = 5


def clean_code(text):
    """Código da sala: até 4 caracteres, em maiúsculas, só do alfabeto sem letras/números confusos (sem 0, O, 1, I)."""
    out = [c for c in text.upper() if c in CODE_ALPHABET]
    return "".join(out)[:4]


class StartScreen:
    def __init__(self, store):
        self.store = store
        self.page = "menu"        # menu | new | open | join
        self.name = ""
        self.template = "tavern"
        self.rooms = []
        self.sel = None           # sala escolhida na lista
        self.scroll = 0
        self.lan = False          # abrir a sala pros jogadores entrarem
        self.lan_code = ""
        self.lan_ips = None       # [(ip, descrição)], descobertos na hora de ligar
        self.ip = ""
        self.code = ""
        self.pname = "Jogador"    # nome de quem entra na sala de outro mestre
        self.status = ""          # "Conectando..."
        self.field = None         # campo de texto com foco: "name" | "ip" | "code" | "pname"
        self.confirm_delete = False
        self.error = ""
        self.refresh()

    # ------------------------------------------------------------ estado
    def refresh(self):
        self.rooms = self.store.list()
        if self.sel is not None and self.sel >= len(self.rooms):
            self.sel = None
        self.scroll = max(0, min(self.scroll, max(len(self.rooms) - VISIBLE_ROWS, 0)))

    def go(self, page):
        self.page = page
        self.error = ""
        self.confirm_delete = False
        self.field = {"new": "name", "join": "ip"}.get(page)
        if page == "open":
            self.refresh()
            if self.sel is None and self.rooms:
                self.sel = 0

    def back(self):
        if self.page != "menu":
            self.go("menu")

    @property
    def chosen(self):
        if self.sel is not None and 0 <= self.sel < len(self.rooms):
            return self.rooms[self.sel]
        return None

    # ------------------------------------------------------------ teclado
    def on_char(self, ch):
        if not ch.isprintable():
            return
        if self.field == "name" and len(self.name) < NAME_MAX:
            self.name += ch
        elif self.field == "ip" and ch in IP_CHARS and len(self.ip) < 40:
            self.ip += ch
        elif self.field == "code":
            self.code = clean_code(self.code + ch)
        elif self.field == "pname" and len(self.pname) < 20:
            self.pname += ch

    def backspace(self):
        if self.field == "name":
            self.name = self.name[:-1]
        elif self.field == "ip":
            self.ip = self.ip[:-1]
        elif self.field == "code":
            self.code = self.code[:-1]
        elif self.field == "pname":
            self.pname = self.pname[:-1]

    def paste(self, text):
        for ch in text.replace("\n", " ").strip():
            self.on_char(ch)

    def tab(self):
        if self.page == "join":
            order = ["ip", "code", "pname"]
            self.field = order[(order.index(self.field) + 1) % 3] if self.field in order else "ip"

    def scroll_by(self, d):
        self.scroll = max(0, min(self.scroll + d, max(len(self.rooms) - VISIBLE_ROWS, 0)))

    def move_sel(self, d):
        if self.page == "open" and self.rooms:
            self.sel = 0 if self.sel is None else max(0, min(self.sel + d, len(self.rooms) - 1))
            self.scroll = max(min(self.scroll, self.sel), self.sel - VISIBLE_ROWS + 1)
            self.confirm_delete = False

    # ------------------------------------------------------------ ações
    def confirm(self, app):
        """Enter: faz a ação principal da página."""
        if self.page == "new":
            self.create(app)
        elif self.page == "open":
            self.open_chosen(app)
        elif self.page == "join":
            self.join(app)

    def toggle_lan(self):
        self.lan = not self.lan
        if self.lan:
            if not self.lan_code:
                self.lan_code = make_code()
            if self.lan_ips is None:
                self.lan_ips = local_addresses()

    def new_code(self):
        self.lan_code = make_code()

    @property
    def can_join(self):
        return bool(self.ip.strip()) and len(self.code) == 4 and not self.status

    def join(self, app):
        if not self.can_join:
            self.error = "Digite o IP e o código de 4 caracteres"
            return
        self.error = ""
        app.join_room(self.ip.strip(), self.code, self.pname)

    def create(self, app):
        if not self.name.strip():
            self.error = "Dê um nome pra sala"
            return
        try:
            room = self.store.create(self.name, self.template)
        except (OSError, ValueError) as e:
            self.error = f"Não consegui criar: {e}"
            return
        self.name = ""
        app.open_room(room)

    def open_chosen(self, app):
        room = self.chosen
        if room is None:
            return
        try:
            app.open_room(room)
        except (OSError, ValueError, KeyError) as e:
            self.error = f"Não consegui abrir: {e}"
            return
        if self.lan:
            app.start_hosting(self.lan_code)

    def delete_chosen(self):
        room = self.chosen
        if room is None:
            return
        if not self.confirm_delete:
            self.confirm_delete = True
            return
        try:
            self.store.delete(room)
        except (OSError, ValueError) as e:
            self.error = f"Não consegui apagar: {e}"
        self.confirm_delete = False
        self.sel = None
        self.refresh()
        if self.rooms:
            self.sel = 0

    # ------------------------------------------------------------ desenho
    def _card(self, ui, wid, x, y, w, h, title, desc, on_click, active=False, enabled=True):
        hover = ui.hotspot(wid, x, y, w, h, on_click) if enabled else False
        col = BTN_ACTIVE if active else (BTN_HOVER if hover else BTN)
        ui.rect(x, y, w, h, col)
        tcol = TEXT if enabled else DIM
        ui.text(x + 16, y + 9, ui.fit_text(title, w - 32), tcol)
        if desc:
            ui.text(x + 16, y + 9 + ui.line_h + 3, ui.fit_text(desc, w - 32), DIM if not active else TEXT)

    def _field(self, ui, wid, x, y, w, label, value, placeholder, name, enabled=True):
        ui.text(x, y, label, DIM)
        focused = enabled and self.field == name
        ui.textfield(x, y + 22, w, 34, value, placeholder, focused=focused)
        if enabled:
            ui.hotspot(wid, x, y + 22, w, 34, lambda n=name: setattr(self, "field", n))

    def draw(self, ui, app, W, H):
        ui.rect(0, 0, W, H, (0.025, 0.03, 0.045, 0.55))
        cw = CARD_W
        heights = {"menu": 372, "new": 500, "open": 120 + VISIBLE_ROWS * ROW_H + 120, "join": 380}
        ch = heights[self.page]
        x0, y0 = (W - cw) / 2, max((H - ch) / 2, 16)
        ui.text(W / 2 - ui.text_width("Lichal") / 2, max(y0 - 54, 6), "Lichal", TEXT)
        ui.panel(x0, y0, cw, ch)
        ui.rect(x0, y0, cw, 3, ACCENT)
        x, w = x0 + 28, cw - 56
        getattr(self, f"_draw_{self.page}")(ui, app, x, y0, w, ch)

    def _buttons(self, ui, x, y, w, items):
        """Linha de botões alinhada à direita: [(id, label, fn, enabled, active)]."""
        bw = 150
        px = x + w - bw
        for wid, label, fn, enabled, active in reversed(items):
            ui.button(wid, px, y, bw, 32, label, center=True, enabled=enabled, active=active, on_click=fn)
            px -= bw + 8

    def _draw_menu(self, ui, app, x, y0, w, ch):
        ui.text(x, y0 + 22, "Mesa virtual 2.5D", TEXT)
        ui.text(x, y0 + 22 + ui.line_h + 4, "O que você quer fazer?", DIM)
        y = y0 + 84
        n = len(self.rooms)
        self._card(ui, "start:new", x, y, w, 70, "Criar uma sala nova",
                   "Escolha um nome e um modelo (vazia, taverna ou mapa de testes).", lambda: self.go("new"))
        y += 80
        self._card(ui, "start:open", x, y, w, 70, "Abrir uma sala existente",
                   f"{n} sala(s) salva(s). Dá pra abrir pra LAN com um código de 4 letras." if n else
                   "Nenhuma sala salva ainda.", lambda: self.go("open"))
        y += 80
        self._card(ui, "start:join", x, y, w, 70, "Entrar na sala de outro mestre",
                   "IP do mestre + código de 4 caracteres (LAN ou VPN).", lambda: self.go("join"))
        ui.text(x, y0 + ch - 30, "Esc volta  |  as salas ficam na pasta rooms/", DIM)

    def _draw_new(self, ui, app, x, y0, w, ch):
        ui.text(x, y0 + 20, "SALA NOVA", TEXT)
        self._field(ui, "start:name", x, y0 + 50, w, "Nome da sala", self.name, "Ex.: Campanha das Cinzas", "name")
        ui.text(x, y0 + 126, "Modelo", DIM)
        y = y0 + 150
        for key, title, desc, _fn in TEMPLATES:
            self._card(ui, f"start:tpl:{key}", x, y, w, 58, title, desc,
                       lambda k=key: setattr(self, "template", k), active=self.template == key)
            y += 64
        if self.error:
            ui.text(x, y0 + ch - 82, ui.fit_text(self.error, w), (1.0, 0.5, 0.45, 1.0))
        by = y0 + ch - 52
        self._buttons(ui, x, by, w, [
            ("start:back", "Voltar", self.back, True, False),
            ("start:create", "Criar e abrir", lambda: self.create(app), bool(self.name.strip()), True),
        ])

    def _draw_open(self, ui, app, x, y0, w, ch):
        ui.text(x, y0 + 20, "SALAS SALVAS", TEXT)
        y = y0 + 50
        if not self.rooms:
            ui.text(x, y + 10, "Nenhuma sala salva ainda. Crie uma na tela anterior.", DIM)
        for i in range(self.scroll, min(len(self.rooms), self.scroll + VISIBLE_ROWS)):
            r = self.rooms[i]
            self._card(ui, f"start:room:{i}", x, y, w, ROW_H - 4, r.name, r.describe(),
                       lambda i=i: self._pick_row(i), active=self.sel == i)
            y += ROW_H
        if len(self.rooms) > VISIBLE_ROWS:
            ui.text(x + w - 150, y0 + 20, f"{self.scroll + 1}-{min(len(self.rooms), self.scroll + VISIBLE_ROWS)} de "
                                           f"{len(self.rooms)} (role)", DIM)
        ly = y0 + 50 + VISIBLE_ROWS * ROW_H + 8
        ui.checkbox("start:lan", x, ly + 2, 22, self.lan, on_click=self.toggle_lan)
        ui.text(x + 32, ly + 4, ui.fit_text("Abrir pra jogadores (IP + código de 4 caracteres)", w - 160),
                TEXT if self.lan else DIM)
        if self.lan:
            ips = self.lan_ips or []
            more = f"  (+{len(ips) - 1} outros)" if len(ips) > 1 else ""
            where = f"{ips[0][0]}:{PORT}{more}" if ips else "IP não encontrado"
            ui.text(x + 32, ly + 4 + ui.line_h + 2, ui.fit_text(f"Código  {self.lan_code}    IP  {where}", w - 40), TEXT)
            ui.button("start:newcode", x + w - 120, ly, 120, 24, "Outro código", center=True, on_click=self.new_code)
        else:
            ui.text(x + 32, ly + 4 + ui.line_h + 2, "VPN (Tailscale, ZeroTier, Radmin) funciona pra jogar à distância.", DIM)
        if self.error:
            ui.text(x, y0 + ch - 82, ui.fit_text(self.error, w), (1.0, 0.5, 0.45, 1.0))
        by = y0 + ch - 52
        room = self.chosen
        self._buttons(ui, x, by, w, [
            ("start:back", "Voltar", self.back, True, False),
            ("start:delete", "Apagar?" if self.confirm_delete else "Apagar sala", self.delete_chosen,
             room is not None, self.confirm_delete),
            ("start:open_room", "Abrir", lambda: self.open_chosen(app), room is not None, True),
        ])

    def _pick_row(self, i):
        self.sel = i
        self.confirm_delete = False

    def _draw_join(self, ui, app, x, y0, w, ch):
        ui.text(x, y0 + 20, "ENTRAR NA SALA DE OUTRO MESTRE", TEXT)
        self._field(ui, "start:ip", x, y0 + 50, w, "IP do mestre (da LAN ou da VPN)", self.ip, "Ex.: 100.64.0.12",
                    "ip")
        self._field(ui, "start:code", x, y0 + 130, 200, "Código (4 caracteres)", self.code, "ABCD", "code")
        self._field(ui, "start:pname", x + 216, y0 + 130, w - 216, "Seu nome", self.pname, "Jogador", "pname")
        ui.text(x, y0 + 214, ui.fit_text("O mestre passa o IP e o código. Jogando à distância, use uma VPN (Tailscale, ZeroTier).", w), DIM)
        if self.status:
            ui.text(x, y0 + 244, self.status, TEXT)
        if self.error:
            ui.text(x, y0 + ch - 82, ui.fit_text(self.error, w), (1.0, 0.5, 0.45, 1.0))
        by = y0 + ch - 52
        self._buttons(ui, x, by, w, [
            ("start:back", "Voltar", self.back, True, False),
            ("start:join_go", "Entrar", lambda: self.join(app), self.can_join, True),
        ])
