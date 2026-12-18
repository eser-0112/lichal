"""Layout da interface (estilo Owlbear): ferramentas/tokens/personagens à esquerda, clima/hora/camadas à
direita, seletor de vista no topo do tabuleiro e a janela "Novo personagem". Recebe um objeto `app` com o
estado e as ações (App em main.py ou um dublê nos testes)."""
import os

from . import fx
from .fx import CONDITIONS, icon_path
from .environment import format_hour
from .images import TEXT_FONTS
from .scene import BUILD_ORDER, BUILD_PALETTE, KINDS, MAP_LAYERS, ROT_KINDS, TEX_KINDS
from .ui import ACCENT, BTN, BTN_HOVER, DIM, TEXT, TRACK

LEFT_W = 0            # sem painel esquerdo: as gavetas e o cartão flutuam sobre o tabuleiro
RIGHT_W = 64          # só a faixa estreita da barra de ferramentas
BAR_H = 34
DRAWER_W = 320
CARD_W = 250
PAD = 12
LIB_ROW = 40
TOOLS = [
    ("select", "Selecionar", "V"),
    ("token", "Token", "T"),
    ("box", "Construir", "B"),
    ("erase", "Apagar", "X"),
]
TOOLS_ROW = [("brush", "Pincel"), ("bucket", "Balde"), ("area", "Área")]     # P, G, K (só no modo Editar)
TOOL_ICONS = {"select": "select", "token": "token", "box": "box", "erase": "erase", "terrain": "terrain",
              "area": "area", "brush": "brush", "bucket": "bucket", "ruler": "ruler", "draw": "pencil"}
GROUP_SELECT = [("select", "Cursor"), ("token", "Token")]                # V, T
GROUP_FX = [("ruler", "Régua e ping"), ("draw", "Desenhar")]              # U, L (todos usam, jogadores também)
GROUP_BUILD = [("box", "Construir"), ("erase", "Apagar"), ("terrain", "Relevo"), ("area", "Área"),
               ("brush", "Pincel"), ("bucket", "Balde")]                      # B, X, N, K, P, G (só no modo Editar)
TERRAIN_COLORS = [(0.42, 0.38, 0.31), (0.30, 0.42, 0.24), (0.60, 0.52, 0.34), (0.70, 0.66, 0.58),
                  (0.82, 0.84, 0.88), (0.34, 0.30, 0.28), (0.55, 0.36, 0.24), (0.25, 0.32, 0.20)]
PAINT_TOOLS = ("brush", "bucket")
PAINT_COLORS = [(0.62, 0.25, 0.22), (0.85, 0.45, 0.15), (0.90, 0.78, 0.25), (0.35, 0.60, 0.28),
                (0.22, 0.45, 0.62), (0.45, 0.30, 0.65), (0.55, 0.38, 0.22), (0.50, 0.48, 0.45),
                (0.72, 0.68, 0.60), (0.88, 0.85, 0.78), (0.33, 0.33, 0.38), (0.10, 0.10, 0.12)]

PRESETS = [
    ("Guerreiro", (0.85, 0.25, 0.25)),
    ("Maga", (0.25, 0.55, 0.90)),
    ("Ladino", (0.30, 0.75, 0.35)),
    ("Clérigo", (0.90, 0.75, 0.20)),
    ("Bruxo", (0.70, 0.40, 0.85)),
    ("Goblin", (0.45, 0.70, 0.25)),
    ("Orc", (0.35, 0.50, 0.30)),
    ("Dragão", (0.95, 0.50, 0.20)),
    ("Monstro", (0.50, 0.50, 0.55)),
]

WEATHERS = [
    ("clear", "Limpo", "1"),
    ("rain", "Chuva", "2"),
    ("storm", "Trovoada", "3"),
    ("snow", "Neve", "4"),
    ("fog", "Neblina", "5"),
    ("sand", "Areia", "6"),
    ("ash", "Cinzas", "7"),
    ("fireflies", "Vagalumes", "8"),
    ("aurora", "Aurora", "9"),
    ("blood", "Lua de sangue", "0"),
]

PROP_COLORS = {
    "default": [(0.55, 0.38, 0.22), (0.50, 0.48, 0.45), (0.72, 0.68, 0.60), (0.33, 0.33, 0.38),
                (0.62, 0.25, 0.22), (0.25, 0.42, 0.62), (0.30, 0.50, 0.30), (0.88, 0.85, 0.78)],
    "plant": [(0.22, 0.55, 0.25), (0.35, 0.65, 0.22), (0.15, 0.40, 0.30), (0.60, 0.55, 0.20),
              (0.75, 0.35, 0.20), (0.80, 0.45, 0.60)],
    "light": [(1.0, 0.70, 0.35), (1.0, 0.95, 0.80), (0.60, 0.80, 1.0), (0.50, 1.0, 0.60),
              (1.0, 0.40, 0.40), (0.80, 0.50, 1.0)],
    "text": [(1.0, 1.0, 1.0), (1.0, 0.85, 0.35), (1.0, 0.45, 0.40), (0.50, 0.85, 1.0), (0.55, 1.0, 0.60)],
}

VIEWS = [("3d", "Mapa 3D"), ("split", "Dividido"), ("2d", "Tabuleiro 2D")]

SIDE_KINDS = ("box", "wall", "door", "floor", "plant", "light", "text")

SLOTS = [
    ("front", "Frente *", "Obrigatória. O personagem visto de frente."),
    ("back", "Costas", "Opcional. Sem ela, usa a frente."),
    ("mini", "Mini 2D", "Opcional. Visto de cima (tabuleiro 2D)."),
    ("down", "Caído", "Opcional. Token deitado no chão (3D). Sem ela, deita a frente."),
]


def hint_for(app):
    if app.status:
        return app.status
    if app.ghost is not None:
        return "Solte no tabuleiro pra colocar o token"
    t = app.tool
    editing = getattr(app, "editing", True)
    if getattr(app, "is_player", False):
        if getattr(app, "pending_spawn", None) is not None:
            return "Clique numa célula do tabuleiro pra colocar seu token  |  Esc cancela"
        if app.selected is not None:
            return "Clique numa célula pra mover  |  arraste o token ou R pra girar  |  Ctrl+clique abre o link  |  Q/E troca a forma  |  Esc solta"
        return "Clique num token pra selecioná-lo  |  Tab troca a vista"
    if getattr(app, "pasting", False):
        return "Clique pra colar (vermelho = não cabe)  |  Esc termina"
    if t == "select" and editing and not app.has_selection:
        return "Modo Editar: arraste um objeto pra mover, arraste no chão pra selecionar vários  |  Shift soma  |  Ctrl+clique abre o link  |  solte uma imagem na aba Mapa pra importar  |  M volta pro Jogar"
    if t == "select" and not editing and app.selected is None:
        return "Modo Jogar: clique num token pra selecionar, numa porta pra abrir/fechar  |  Ctrl+clique abre o link  |  M edita o mapa"
    if t == "select":
        if getattr(app, "sel_group", None):
            return "Arraste pra mover o grupo  |  R gira  |  Ctrl+C copia, Ctrl+V cola  |  Ctrl+D duplica  |  Delete apaga"
        if app.selected is not None:
            return "Clique numa célula pra mover (sobre escada/objeto: Alt+clique)  |  arraste o token pra girar  |  Shift+clique soma tokens  |  PgUp/PgDn tamanho"
        if app.sel_prop is not None:
            return "Arraste pra mover  |  R gira 90  |  Setas/PgUp/PgDn ou números mudam o tamanho  |  Ctrl+C/V  |  Esc desmarca"
        return "Clique num token ou objeto pra selecionar  |  Ctrl+Z desfaz  |  Tab troca a vista"
    if t == "token":
        return f"Clique no tabuleiro pra colocar {app.token_label()} (ou arraste do painel)  |  Esc cancela"
    if t == "box":
        label = BUILD_PALETTE[app.build_kind][1] if app.build_kind in BUILD_PALETTE else KINDS[app.build_kind]["label"]
        return f"Clique ou arraste pra pintar: {label}  |  mude o tipo na aba Mapa  |  Esc cancela"
    if t == "object":
        return "Clique no tabuleiro pra colocar o objeto 3D (clique de novo pra mais)  |  Esc cancela"
    if t == "terrain":
        return ("Arraste no tabuleiro pra modelar: Elevar/Baixar fazem morros e valas, Nivelar faz planaltos, "
                "Suavizar alisa  |  Shift+clique pega altura  |  Esc cancela")
    if t == "brush":
        return "Clique ou arraste sobre os objetos pra pintar com a cor escolhida  |  Esc cancela"
    if t == "bucket":
        return "Clique num objeto: pinta ele e os vizinhos da mesma cor e tipo  |  Esc cancela"
    if t == "area":
        label = BUILD_PALETTE[app.build_kind][1] if app.build_kind in BUILD_PALETTE else KINDS[app.build_kind]["label"]
        if getattr(app, "area", None) is None:
            return f"Arraste no tabuleiro pra marcar uma área, depois Enter constrói: {label}  |  linha fina = parede reta  |  mude o tipo na aba Mapa"
        return f"Enter constrói {label}  |  Delete apaga tudo na área  |  arraste de novo pra remarcar  |  Esc cancela"
    if t == "ruler":
        return "Arraste pra medir (Alt = medida livre)  |  clique sem arrastar = ping pra todos  |  Esc cancela"
    if t == "draw":
        return "Arraste pra desenhar (forma, cor e espessura no painel)  |  Esc cancela"
    return "Clique ou arraste sobre tokens e objetos pra apagar  |  Esc cancela"


def draw_clean_button(ui, app, W, H):
    """Visão limpa ligada: só sobra um botãozinho discreto no canto pra trazer os painéis de volta."""
    ui.button("ui:show", 8, 8, 112, 24, "Painéis (F1)", center=True, on_click=getattr(app, "toggle_ui", None))


def draw_video_progress(ui, app, W, H):
    """Barra de progresso da conversão de vídeo (aparece mesmo na visão limpa) com botão de cancelar."""
    job = getattr(app, "video_job", None)
    if job is None:
        return
    w, h = 340, 62
    x, y = (W - w) / 2, 14
    ui.rect(x, y, w, h, (0.06, 0.065, 0.09, 0.94))
    left = len(getattr(app, "video_queue", []))
    title = f"Convertendo {job.name}" + (f" (+{left} na fila)" if left else "")
    ui.text(x + 12, y + 8, ui.fit_text(title, w - 100), TEXT)
    bx, by, bw = x + 12, y + 36, w - 112
    ui.rect(bx, by, bw, 14, (0.14, 0.15, 0.2, 1.0))
    ui.rect(bx, by, bw * min(max(job.frac, 0.0), 1.0), 14, (0.3, 0.7, 0.45, 1.0))
    ui.text(bx + 6, by - 1, f"{int(job.frac * 100)}%  {job.msg}", (1, 1, 1, 0.9))
    ui.button("video:cancel", x + w - 88, y + 30, 76, 26, "Cancelar", center=True, on_click=app.cancel_video)


def draw_panels(ui, app, W, H):
    _toolbar(ui, app, W, H)
    _view_tabs(ui, app, W, H)
    _net_overlay(ui, app, W, H)
    _options(ui, app, W, H)
    _floating_card(ui, app, W, H)
    _bar_and_drawer(ui, app, W, H)

    # barra de dica embaixo, entre os painéis
    hint = hint_for(app)
    mid0, mid1 = LEFT_W, W - RIGHT_W
    bw = min(ui.text_width(hint) + 28, mid1 - mid0 - 20)
    bx = mid0 + (mid1 - mid0 - bw) / 2
    ui.rect(bx, 86, bw, 28, (0.06, 0.065, 0.09, 0.88))
    ui.text(bx + 14, 86 + (28 - ui.line_h) / 2, ui.fit_text(hint, bw - 28), TEXT)

    if app.tool == "area" and getattr(app, "editing", True) and not getattr(app, "is_player", False):
        _area_bar(ui, app, W, H)

    # "fantasma" do item arrastado do painel
    if app.ghost is not None:
        mx, my = ui.mouse
        if isinstance(app.ghost, str):
            ui.image(mx - 20, my - 20, 40, 40, app.ghost)
        else:
            ui.rect(mx - 11, my - 11, 22, 22, (0, 0, 0, 0.55))
            ui.rect(mx - 9, my - 9, 18, 18, (*app.ghost, 0.95))

    ui.draw_tip(W, H)
    if app.dialog is not None:
        draw_dialog(ui, app, W, H)
    mods = getattr(app, "mods", None)
    if mods is not None:
        mods.draw(ui, W, H)


def _area_bar(ui, app, W, H):
    """Barrinha flutuante da ferramenta Área: tamanho marcado e o botão que constrói."""
    area = getattr(app, "area", None)
    mid0, mid1 = LEFT_W, W - RIGHT_W
    label = BUILD_PALETTE[app.build_kind][1] if app.build_kind in BUILD_PALETTE else KINDS[app.build_kind]["label"]
    if getattr(app, "poly_on", False):
        n = len(getattr(app, "poly", ()))
        msg = (f"Contorno de {label}: {n} ponto(s). Clique nos cantos; Enter fecha e constrói, Backspace volta um."
               if n else f"Contorno de {label}: clique nos cantos da forma.")
        bw = min(max(ui.text_width(msg) + 28, 760), mid1 - mid0 - 20)
        bx = mid0 + (mid1 - mid0 - bw) / 2
        opn = getattr(app, "poly_open", False)
        if opn:
            msg = f"Caminho de chão na cor escolhida, {getattr(app, 'poly_w', 3)} casa(s) de largura: {n} ponto(s). Enter constrói."
        ui.rect(bx, 120, bw, 70, (0.06, 0.065, 0.09, 0.92))
        ui.text(bx + 14, 126, ui.fit_text(msg, bw - 28), TEXT)
        ui.button("poly:path", bx + 664, 154, 90, 26, "Caminho", center=True, active=opn,
                  on_click=getattr(app, "toggle_poly_open", None))
        if opn:
            ui.button("poly:w-", bx + 12, 154, 34, 26, "-", center=True, on_click=lambda: app.set_poly_w(-1))
            ui.text(bx + 54, 154 + (26 - ui.line_h) / 2, f"Largura {getattr(app, 'poly_w', 3)}", TEXT)
            ui.button("poly:w+", bx + 150, 154, 34, 26, "+", center=True, on_click=lambda: app.set_poly_w(1))
        else:
            ui.button("poly:floor", bx + 12, 154, 150, 26, "Piso dentro", center=True,
                      active=getattr(app, "poly_floor", True), on_click=getattr(app, "toggle_poly_floor", None))
            ui.button("poly:roof", bx + 170, 154, 150, 26, "Teto em cima", center=True,
                      active=getattr(app, "poly_roof", False), on_click=getattr(app, "toggle_poly_roof", None))
        ui.button("poly:build", bx + 328, 154, 170, 26, "Construir (Enter)", center=True, active=bool(n),
                  on_click=getattr(app, "build_poly", None))
        ui.button("poly:off", bx + 506, 154, 150, 26, "Sair do contorno", center=True,
                  on_click=getattr(app, "toggle_poly", None))
        return
    if area is None:
        msg = f"Tipo: {label}. Arraste no tabuleiro pra marcar a área."
        bw = min(ui.text_width(msg) + 28 + 110, mid1 - mid0 - 20)
        bx = mid0 + (mid1 - mid0 - bw) / 2
        ui.rect(bx, 122, bw, 30, (0.06, 0.065, 0.09, 0.9))
        ui.text(bx + 14, 122 + (30 - ui.line_h) / 2, ui.fit_text(msg, bw - 140), TEXT)
        ui.button("poly:on", bx + bw - 106, 124, 100, 26, "Contorno", center=True,
                  on_click=getattr(app, "toggle_poly", None))
        return
    wd, dp = area[2] - area[0] + 1, area[3] - area[1] + 1
    msg = f"{wd} x {dp} = {wd * dp} células de {label}"
    tw = ui.text_width(msg)
    bw = min(max(tw + 28 + 2 * 130 + 8 + 12, 770), mid1 - mid0 - 20)
    bx = mid0 + (mid1 - mid0 - bw) / 2
    ui.rect(bx, 120, bw, 36 + 34, (0.06, 0.065, 0.09, 0.92))
    ui.button("area:hollow", bx + 12, 160, 170, 26, "Só o contorno (sala)", center=True,
              active=getattr(app, "area_hollow", False), on_click=getattr(app, "toggle_area_hollow", None))
    ui.button("area:erase", bx + 190, 160, 150, 26, "Apagar área (Del)", center=True,
              on_click=getattr(app, "erase_area", None))
    ui.button("area:room", bx + 348, 160, 150, 26, "Sala completa", center=True,
              on_click=getattr(app, "build_room", None))
    ui.button("poly:on", bx + 664, 160, 90, 26, "Contorno", center=True, on_click=getattr(app, "toggle_poly", None))
    ui.button("area:line", bx + 506, 160, 150, 26, ("Forma: retângulo", "Forma: diagonal \\", "Forma: diagonal /")[
        getattr(app, "area_line", 0)], center=True, active=getattr(app, "area_line", 0) != 0,
        on_click=getattr(app, "cycle_area_line", None))
    ui.text(bx + 12, 120 + (36 - ui.line_h) / 2, ui.fit_text(msg, bw - 290), TEXT)
    ui.button("area:build", bx + bw - 2 * 130 - 12, 124, 130, 28, "Construir (Enter)", center=True, active=True,
              on_click=getattr(app, "build_area", None))
    ui.button("area:clear", bx + bw - 130 - 6, 124, 130, 28, "Limpar (Esc)", center=True,
              on_click=getattr(app, "cancel", None))


CHAT_W = 380
CHAT_SHOW_SECS = 9.0
HOST_COLOR = (1.0, 0.85, 0.4, 1.0)
PLAYER_COLOR = (0.7, 0.85, 1.0, 1.0)


def _wrap(ui, text, max_w):
    lines, cur = [], ""
    for word in text.split(" "):
        while ui.text_width(word) > max_w and len(word) > 1:      # palavra gigante quebra no meio
            k = len(word)
            while k > 1 and ui.text_width(word[:k]) > max_w:
                k -= 1
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:k])
            word = word[k:]
        trial = word if not cur else cur + " " + word
        if ui.text_width(trial) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return [ln for ln in lines if ln != ""] or [""]


def draw_chat(ui, app, W, H, now=None):
    """Chat no canto de baixo do tabuleiro: abre com Enter; some sozinho uns segundos depois da última mensagem."""
    import time as _t

    net = getattr(app, "net", None)
    if net is None or not hasattr(net, "chat"):
        return
    now = _t.time() if now is None else now
    left = 12 if getattr(app, "ui_hidden", False) else LEFT_W + 12
    bottom = H - 48
    opened = getattr(app, "chat_open", False)
    recent = now - getattr(app, "chat_t", 0.0) < CHAT_SHOW_SECS
    if not opened:
        if not getattr(app, "ui_hidden", False):
            n = getattr(net, "unread", 0)
            ui.button("chat:open", left, bottom - 24, 130, 24, f"Chat (Enter){f'  [{n}]' if n else ''}", center=True,
                      on_click=getattr(app, "toggle_chat", None))
        base = bottom - 30
    else:
        base = bottom - 36
    if not (opened or recent) or not net.chat:
        if opened:
            _chat_input(ui, app, left, bottom)
        return
    budget = 300 if opened else 170
    inner = CHAT_W - 16
    blocks, used = [], 0
    for m in reversed(net.chat):
        head = f"{m['from']}: "
        text = m["text"]
        lines = _wrap(ui, head + text, inner) if text else [m["from"] + ":"]
        h = len(lines) * (ui.line_h + 1) + 4 + (94 if m["img"] else 0)
        if used + h > budget and blocks:
            break
        blocks.append((m, lines, h))
        used += h
    blocks.reverse()
    top = base - used - 6
    ui.rect(left, top, CHAT_W, used + 8, (0.05, 0.055, 0.08, 0.9 if opened else 0.62))
    y = top + 4
    for m, lines, h in blocks:
        col = HOST_COLOR if m.get("host") else PLAYER_COLOR
        for i, ln in enumerate(lines):
            if i == 0 and m["text"]:
                nm = f"{m['from']}: "
                ui.text(left + 8, y, nm, col)
                ui.text(left + 8 + ui.text_width(nm), y, ln[len(nm):] if ln.startswith(nm) else ln, TEXT)
            else:
                ui.text(left + 8, y, ln, col if not m["text"] else TEXT)
            y += ui.line_h + 1
        if m["img"]:
            path = net.local_path(m["img"]) if hasattr(net, "local_path") else m["img"]
            ui.image(left + 8, y + 2, 160, 88, path)
            y += 94
        y += 4
    if opened:
        _chat_input(ui, app, left, bottom)


def _chat_input(ui, app, left, bottom):
    ui.rect(left, bottom - 34, CHAT_W, 34, (0.05, 0.055, 0.08, 0.95))
    ui.textfield(left + 4, bottom - 31, CHAT_W - 100, 28, getattr(app, "chat_text", ""),
                 "Mensagem (Enter envia, Esc fecha)")
    ui.button("chat:image", left + CHAT_W - 92, bottom - 31, 88, 28, "Imagem", center=True,
              on_click=getattr(app, "chat_pick_image", None))


def _view_tabs(ui, app, W, H):
    bw, gap = 128, 4
    total = len(VIEWS) * bw + (len(VIEWS) - 1) * gap
    x = LEFT_W + ((W - RIGHT_W - LEFT_W) - total) / 2
    ui.panel(LEFT_W + 8, 6, 232, 38)
    ui.button("room:menu", LEFT_W + 14, 12, 64, 26, "Menu", center=True, on_click=app.leave_room)
    room = getattr(app, "room", None)
    if room is not None:
        ui.text(LEFT_W + 84, 12 + (26 - ui.line_h) / 2, ui.fit_text(room.name, 150), DIM)
    editing = getattr(app, "editing", True)
    mw = 150
    mx0 = W - RIGHT_W - mw - 20
    if not getattr(app, "is_player", False):
        ui.panel(mx0 - 6, 6, mw + 12, 38)
        ui.button("mode:toggle", mx0, 12, mw, 26, "Editando" if editing else "Jogando", center=True,
                  active=editing, shortcut="M", on_click=getattr(app, "toggle_mode", None))
    ui.panel(mx0 - 6, 46, mw + 12, 32)
    ui.button("ui:clean", mx0, 50, mw, 24, "Limpar tela", center=True, shortcut="F1",
              on_click=getattr(app, "toggle_ui", None))
    ui.panel(x - 6, 6, total + 12, 38)
    for i, (key, label) in enumerate(VIEWS):
        ui.button(f"view:{key}", x + i * (bw + gap), 12, bw, 26, label, active=app.view_mode == key,
                  on_click=lambda k=key: app.set_view(k))
    # alinhar as duas vistas: leva uma pro lugar onde a outra está olhando
    aw = 150
    ax = x + (total - (2 * aw + gap)) / 2
    ui.panel(ax - 6, 46, 2 * aw + gap + 12, 32)
    ui.button("align:2d", ax, 50, aw, 24, "2D vai pro 3D", center=True,
              on_click=getattr(app, "align_2d_to_3d", None))
    ui.button("align:3d", ax + aw + gap, 50, aw, 24, "3D vai pro 2D", center=True,
              on_click=getattr(app, "align_3d_to_2d", None))


# ------------------------------------------------------------------ cartão do selecionado
ROW_BTN, ROW_SLIDER, ROW_SWATCH, ROW_NUM = 28, 44, 30, 30
ROW_COND = 100
_SCALE = [1.0]      # janelas baixas: as linhas do cartão encolhem pra ele caber


def _r(v):
    return max(int(v * _SCALE[0]), {28: 26, 44: 40, 30: 27, 100: 92}[v])

SWING_LABELS = ["Lado A", "Lado B", "Os dois"]
SIZE_FIELDS = {
    "box": [(0, "L"), (1, "A"), (2, "P")], "wall": [(0, "L"), (1, "A"), (2, "P")],
    "relief": [(0, "L"), (1, "A"), (2, "P")], "stairs": [(0, "L"), (1, "A"), (2, "P")],
    "ramp": [(0, "L"), (1, "A"), (2, "P")], "ceiling": [(0, "L"), (1, "E"), (2, "P")], "slab": [(0, "L"), (1, "E"), (2, "P")],
    "floor": [(0, "L"), (2, "P")], "image": [(0, "L"), (2, "P")], "door": [(0, "L"), (1, "A"), (2, "E")], "plant": [(0, "L"), (1, "A")], "text": [(0, "T")],
}


def _card_items(app):
    """Linhas do cartão "SELECIONADO": [("btn2"|"btn1"|"slider"|"swatches", ...)]."""
    items = []
    if getattr(app, "sel_group", None):
        if hasattr(app, "set_group_size"):
            items.append(("fields", [("gsize:0", "L"), ("gsize:1", "A"), ("gsize:2", "P")]))
            items.append(("fields", [("gelev", "Base"), ("gscale", "%")]))
        if hasattr(app, "merge_selected"):
            items.append(("btn1", ("sel:merge", "Unir em peça única", app.merge_selected)))
        if hasattr(app, "cycle_texture"):
            items.append(("btn2", ("sel:tex", "Textura", app.cycle_texture),
                          ("sel:texnew", "Importar textura...", app.import_texture_dialog)))
            items.append(("fields", [("gyaw", "Giro de cada peça")]))
        items.append(("btn2", ("sel:rotate", "Girar", app.rotate_selected), ("sel:dup", "Duplicar", app.duplicate_selected)))
        items.append(("btn2", ("sel:copy", "Copiar", app.copy_selected), ("sel:paste", "Colar", app.start_paste)))
        items.append(("btn1", ("sel:hide", "Ocultar/mostrar dos jogadores", app.toggle_hidden)))
        items.append(("swatches", PROP_COLORS["default"]))
        items.append(("btn1", ("sel:freecolor", "Cor livre...", getattr(app, "color_dialog_props", None))))
        items.append(("btn2", ("sel:deselect", "Soltar", app.deselect), ("sel:remove", "Apagar", app.remove_selected)))
        return items
    if getattr(app, "is_player", False):
        items.append(("btn2", ("sel:rotl", "Girar <", app.player_rotate_left),
                      ("sel:rotr", "Girar >", app.player_rotate_right)))
        if app.selected is not None and app.selected.link:
            items.append(("btn1", ("sel:openlink", "Abrir link", app.open_selected_link)))
        net = getattr(app, "net", None)
        if app.selected is not None and net is not None and hasattr(net, "owns") and net.owns(app.selected.uid):
            items.append(("btn1", ("sel:fall", "Levantar" if app.selected.fallen else "Deitar (caído)",
                                   getattr(app, "player_fall", None))))
            items.append(("conds", "Condições"))
            items.append(("btn1", ("sel:delmine", "Apagar meu token", getattr(app, "delete_my_token", None))))
        items.append(("btn1", ("sel:deselect", "Soltar", app.deselect)))
        return items
    if app.selected is not None:
        tok = app.selected
        items.append(("btn2", ("sel:rotate", "Girar", app.rotate_selected), ("sel:flip", "Virar", app.flip_selected)))
        items.append(("btn2", ("sel:dup", "Duplicar", app.duplicate_selected), ("sel:link", "Link", app.link_dialog)))
        items.append(("btn2", ("sel:mvl", "Mover: esq.", getattr(app, "nudge_left", None)),
                      ("sel:mvr", "Mover: direita", getattr(app, "nudge_right", None))))
        items.append(("btn2", ("sel:mvf", "Mover: frente", getattr(app, "nudge_fwd", None)),
                      ("sel:mvb", "Mover: trás", getattr(app, "nudge_back", None))))
        items.append(("btn1", ("sel:exportchar", "Exportar personagem",
                               getattr(app, "export_character_dialog", None))))
        if tok.link:
            items.append(("btn1", ("sel:openlink", "Abrir link", app.open_selected_link)))
        items += [("slider", "tw", "Largura 3D", 0.3, 20.0), ("slider", "th", "Altura 3D", 0.3, 30.0),
                  ("slider", "tall", "Tamanho 3D (proporcional)", 0.3, 30.0),
                  ("slider", "t2", "Tamanho no 2D", 0.3, 4.0),
                  ("slider", "walk", "Tempo pra andar (0 = normal)", 0.0, 10.0),
                  ("fields", [("tok:w", "L"), ("tok:h", "A")]), ("fields", [("tok:s2", "2D"), ("tok:walk", "Seg")]),
                  ("btn2", ("sel:sizereset", "Normal", app.reset_token_scale),
                   ("sel:hide", "Mostrar" if tok.hidden else "Ocultar", app.toggle_hidden)),
                  ("btn1", ("sel:fall", "Levantar" if tok.fallen else "Deitar (caído)", app.toggle_fallen)),
                  ("slider", "aura", "Aura (raio em casas)", 0.0, 12.0),
                  ("btn1", ("sel:aura", "Cor da aura", getattr(app, "cycle_aura_color", None))),
                  ("conds", "Condições")]
        if tok.attach:
            sitting = len(tok.seat) == 3
            items.append(("btn1", ("sel:detach", "Descer" if sitting else "Soltar (desanexar)", getattr(app, "detach_selected", None))))
            items.append(("btn1", ("sel:selveh", "Selecionar veículo",
                                   (lambda u=tok.attach: app.select_uid(u)) if hasattr(app, "select_uid") else None)))
        else:
            items.append(("btn2", ("sel:attach", "Anexar (encolhe)", getattr(app, "begin_attach", None)),
                          ("sel:sit", "Montar em...", getattr(app, "begin_sit", None))))
        kids = app.scene.attached_to(tok)
        if len(kids) > 1:
            items.append(("btn1", ("sel:detachall", "Descer/soltar todos", getattr(app, "detach_all", None))))
        for c in kids[:6]:
            items.append(("btn2", (f"sel:detach:{c.uid}", f"Soltar {c.name[:12]}",
                                   (lambda u=c.uid: app.detach_uid(u)) if hasattr(app, "detach_uid") else None),
                          (f"sel:pick:{c.uid}", "Selecionar",
                           (lambda u=c.uid: app.select_uid(u)) if hasattr(app, "select_uid") else None)))
    else:
        p = app.sel_prop
        k = p.kind
        if k in ("box", "wall"):
            items += [("slider", 0, "Largura", 0.25, 20.0), ("slider", 1, "Altura", 0.1, 40.0),
                      ("slider", 2, "Profundidade", 0.25, 20.0)]
        elif k == "floor":
            items += [("slider", 0, "Largura", 0.25, 20.0), ("slider", 2, "Profundidade", 0.25, 20.0)]
        elif k == "door":
            items += [("slider", 0, "Largura", 0.5, 6.0), ("slider", 1, "Altura", 0.5, 8.0),
                      ("slider", 2, "Espessura", 0.05, 1.0)]
        elif k in ("relief", "stairs", "ramp"):
            items += [("slider", 0, "Largura", 0.25, 20.0), ("slider", 1, "Altura (sobe)", 0.1, 40.0),
                      ("slider", 2, "Comprimento", 0.25, 20.0)]
        elif k == "ceiling":
            items += [("slider", 0, "Largura", 0.25, 20.0), ("slider", 2, "Profundidade", 0.25, 20.0),
                      ("slider", 1, "Espessura", 0.05, 1.0)]
        elif k == "slab":
            items += [("slider", 0, "Largura", 0.25, 20.0), ("slider", 2, "Profundidade", 0.25, 20.0),
                      ("slider", 1, "Espessura", 0.05, 1.0)]
        elif k == "image":
            items += [("slider", "ppc", "Px/célula", 8.0, 400.0)]
        elif k == "model":
            items += [("slider", "mscale", "Tamanho", 0.25, 20.0), ("slider", "mw", "Largura", 0.2, 4.0),
                      ("slider", "mh", "Altura", 0.2, 4.0), ("slider", "md", "Profundidade", 0.2, 4.0),
                      ("slider", "yaw", "Giro", 0.0, 360.0)]
            items.append(("btn1", ("sel:solid", "Colisão: ligada" if p.solid else "Colisão: desligada (clique pra ligar)",
                                   getattr(app, "toggle_model_solid", None))))
            items.append(("btn1", ("sel:floors", "Andares/escadas: ligado" if p.floors else "Andares/escadas: desligado (clique pra ligar)",
                                   getattr(app, "toggle_model_floors", None))))
        elif k == "plant":
            items += [("slider", 0, "Largura", 0.3, 4.0), ("slider", 1, "Altura", 0.3, 30.0)]
        elif k == "light":
            items += [("slider", "radius", "Alcance", 2.0, 12.0)]
            items.append(("btn1", ("sel:bare", "Mostrar tocha: não (só luz)" if p.bare else "Mostrar tocha: sim",
                                   getattr(app, "toggle_light_bare", None))))
        elif k == "text":
            items += [("slider", 0, "Tamanho", 0.5, 4.0)]
        if k not in ("image",):
            items.append(("btn2", ("sel:mvl", "Mover: esq.", getattr(app, "nudge_left", None)),
                          ("sel:mvr", "Mover: direita", getattr(app, "nudge_right", None))))
            items.append(("btn2", ("sel:mvf", "Mover: frente", getattr(app, "nudge_fwd", None)),
                          ("sel:mvb", "Mover: trás", getattr(app, "nudge_back", None))))
            items.append(("btn2", ("sel:mvu", "Subir", getattr(app, "nudge_up", None)),
                          ("sel:mvd", "Descer", getattr(app, "nudge_down", None))))
        if k in ("box", "wall", "floor", "slab", "ceiling", "relief"):
            items.append(("btn2", ("sel:top", "Topo na cor escolhida", getattr(app, "set_top_color", None)),
                          ("sel:notop", "Tirar cor do topo", getattr(app, "clear_top_color", None))))
        if k not in ("floor", "ceiling", "image", "slab"):
            items.append(("btn2", ("sel:target", "Gatilho: ligado" if p.target else "Ligar a...",
                                   getattr(app, "begin_target", None)),
                          ("sel:untarget", "Soltar ligação", getattr(app, "clear_target", None))))
        if k in ("ceiling", "slab"):
            items.append(("slider", "elev", "Altura do teto" if k == "ceiling" else "Altura do andar", 0.5, 60.0))
        elif k not in ("image", "text"):
            items.append(("slider", "elev", "Altura da base", 0.0, 60.0))
        if k in ROT_KINDS:
            items.append(("slider", "yaw", "Giro (0-360)", 0.0, 360.0))
        if k in SIZE_FIELDS:
            items.append(("nums", SIZE_FIELDS[k]))
        if k == "model":
            items.append(("fields", [("mscale", "Tam"), ("yaw", "Giro")]))
            items.append(("fields", [("mw", "Larg"), ("mh", "Alt")]))
        elif k in ROT_KINDS:
            items.append(("fields", [("yaw", "Giro")]))
        elif k == "light":
            items.append(("fields", [("radius", "Alcance")]))
        if k not in ("image", "text", "model", "light"):
            items.append(("fields", [("elev", "Base")]))
        if k in TEX_KINDS and hasattr(app, "cycle_texture"):
            items.append(("btn2", ("sel:tex", "Textura: " + app.texture_label(p.tex), app.cycle_texture),
                          ("sel:texnew", "Importar textura...", app.import_texture_dialog)))
        if k not in ("image", "text", "light") and hasattr(app, "set_prop_glow"):
            items.append(("slider", "glow", "Emite luz", 0.0, 12.0))
            if p.glow > 0:
                items.append(("btn2", ("sel:glowcolor", "Cor da luz", app.cycle_glow_color),
                              ("sel:glowflick", "Tremular: sim" if p.flicker else "Tremular: não", app.toggle_glow_flicker)))
                items.append(("btn1", ("sel:state", "Acender" if not p.on else "Apagar", app.toggle_prop_state)))
        if k == "image":
            items.append(("nums", [("ppc", "px/céla")]))
        items.append(("pos",))
        items.append(("swatches", PROP_COLORS.get(k, PROP_COLORS["default"])))
        items.append(("btn1", ("sel:freecolor", "Cor livre...", getattr(app, "color_dialog_props", None))))
        if k == "door":
            items.append(("btn2", ("sel:state", "Abre/fecha", app.toggle_prop_state),
                          ("sel:rotate", "Girar", app.rotate_selected)))
            items.append(("btn2", ("sel:double", "Simples" if p.double else "Dupla", app.toggle_door_double),
                          ("sel:swing", SWING_LABELS[p.swing % 3], app.cycle_swing)))
        elif k == "model":
            items.append(("btn2", ("sel:rotate", "Girar 90", app.rotate_selected),
                          ("sel:flip", "Deitar/Em pé", app.flip_model)))
            items.append(("btn1", ("sel:copy", "Copiar", app.copy_selected)))
        elif k in ("box", "wall", "floor", "relief", "slab", "stairs", "ramp", "ceiling"):
            items.append(("btn2", ("sel:rotate", "Girar 90", app.rotate_selected),
                          ("sel:copy", "Copiar", app.copy_selected)))
        elif k == "light":
            items.append(("btn1", ("sel:state", "Ligar/Desligar", app.toggle_prop_state)))
        elif k == "text":
            items.append(("btn2", ("sel:edittext", "Editar texto", app.edit_text_dialog),
                          ("sel:font", "Fonte: " + TEXT_FONTS[p.font][0], app.cycle_text_font)))
        items.append(("btn2", ("sel:dup", "Duplicar", app.duplicate_selected), ("sel:link", "Link", app.link_dialog)))
        items.append(("btn1", ("sel:hide", "Mostrar aos jogadores" if p.hidden else "Ocultar dos jogadores",
                               app.toggle_hidden)))
        if p.link:
            items.append(("btn1", ("sel:openlink", "Abrir link", app.open_selected_link)))
    items.append(("btn2", ("sel:deselect", "Soltar", app.deselect), ("sel:remove", "Apagar", app.remove_selected)))
    return items


def _card_height(app):
    if not app.has_selection:
        return 0
    h = 8 + 20 + 24 + 6
    for it in _card_items(app):
        h += {"btn2": _r(ROW_BTN), "btn1": _r(ROW_BTN), "slider": _r(ROW_SLIDER), "swatches": _r(ROW_SWATCH),
              "nums": _r(ROW_NUM), "pos": _r(ROW_NUM), "fields": _r(ROW_NUM),
              "conds": _r(ROW_COND)}[it[0]]
    return h


def _slider_value(p, axis):
    if axis == "aura":
        return p.aura
    if axis == "walk":
        return p.walk
    if axis in ("tw", "th", "tall", "t2"):  # p é o token
        return {"tw": p.sx, "th": p.sy, "tall": (p.sx * p.sy) ** 0.5, "t2": p.s2}[axis]
    if axis == "radius":
        return p.radius
    if axis == "glow":
        return p.glow
    if axis == "ppc":
        return p.ppc
    if axis in ("mscale", "yaw"):
        return getattr(p, axis)
    if axis in ("mw", "mh", "md"):
        return p.stretch[("mw", "mh", "md").index(axis)]
    if axis == "elev":
        return p.elev
    return p.size[axis]


def _draw_card(ui, app, x, w, top):
    h = _card_height(app)
    ui.rect(x, top, w, h, (0.11, 0.12, 0.17, 1.0))
    ui.text(x + 8, top + 8, "SELECIONADO", DIM)
    if getattr(app, "sel_group", None):
        name = f"{len(app.sel_group)} objetos"
    elif app.selected is not None:
        name = app.selected.name
    else:
        name = app.sel_prop.label if app.sel_prop.kind == "text" else KINDS[app.sel_prop.kind]["label"]
    ui.text(x + 8, top + 28, ui.fit_text(name, w - 16), TEXT)
    y = top + 8 + 20 + 24
    bw = (w - 12 - 4) / 2
    for it in _card_items(app):
        kind = it[0]
        if kind == "btn2":
            for j, (wid, label, fn) in enumerate(it[1:]):
                ui.button(wid, x + 6 + j * (bw + 4), y, bw, 24, label, center=True, on_click=fn)
            y += _r(ROW_BTN)
        elif kind == "btn1":
            wid, label, fn = it[1]
            ui.button(wid, x + 6, y, w - 12, 24, label, center=True, on_click=fn)
            y += _r(ROW_BTN)
        elif kind == "slider":
            _, axis, label, lo, hi = it
            p = app.selected if axis in ("tw", "th", "tall", "t2", "walk", "aura") else app.sel_prop
            v = _slider_value(p, axis)
            unit = " s" if axis == "walk" else " casas" if axis == "aura" else " céls" if axis in ("radius", "glow") else ("x" if axis in ("tw", "th", "tall", "t2") else
                                                     (" px" if axis == "ppc" else (" céls" if axis == "mscale" else ("°" if axis == "yaw" else ("x" if axis in ("mw", "mh", "md") else "")))))
            if axis == "radius":
                fn = app.set_prop_radius
            elif axis == "glow":
                fn = app.set_prop_glow
            elif axis == "ppc":
                fn = app.set_image_ppc
            elif axis in ("mscale", "yaw", "mw", "mh", "md"):
                fn = lambda val, a=axis: app.set_model_field(a, val)
            elif axis == "elev":
                fn = app.set_prop_elev
            elif axis == "walk":
                fn = app.set_token_walk
            elif axis == "aura":
                fn = app.set_token_aura
            elif axis in ("tw", "th", "tall", "t2"):
                fn = lambda val, w={"tw": "w", "th": "h", "tall": "all", "t2": "s2"}[axis]: app.set_token_scale(w, val)
            else:
                fn = lambda val, a=axis: app.set_prop_size(a, val)
            ui.slider(f"sel:size:{axis}", x + 8, y, w - 16, v, lo, hi, f"{label}  {v:.2f}{unit}", fn)
            y += _r(ROW_SLIDER)
        elif kind in ("nums", "pos", "fields"):
            p = app.sel_prop
            if kind == "fields":
                getv = getattr(app, "num_value", None)
                fields = []
                for fid, lab in it[1]:
                    v = getv(fid) if getv is not None else None
                    fields.append((fid, lab, "" if v is None else f"{v:.4g}"))
            elif kind == "nums":
                fields = [(("ppc:v", lab, f"{p.ppc:.4g}") if a == "ppc" else (f"size:{a}", lab, f"{p.size[a]:.4g}"))
                          for a, lab in it[1]]
            else:
                fields = [("pos:x", "X", f"{p.cell[0]}"), ("pos:z", "Z", f"{p.cell[1]}")]
            n = len(fields)
            fw = (w - 16 - n * 12) / n
            for j, (fid, lab, val) in enumerate(fields):
                fx = x + 8 + j * (fw + 12)
                _num_field(ui, app, f"num:{fid}", fid, fx, y + 2, fw, lab, val)
            y += _r(ROW_NUM)
        elif kind == "conds":
            ui.text(x + 8, y, it[1], DIM)
            tok = app.selected
            per = 6
            cw = (w - 12 - (per - 1) * 4) / per
            player = getattr(app, "is_player", False)
            for i, (cid, label, _ab, _col) in enumerate(CONDITIONS):
                cx = x + 6 + (i % per) * (cw + 4)
                cy = y + 20 + (i // per) * 30
                on = tok is not None and cid in tok.conds
                fn = (lambda c=cid: app.player_cond(c)) if player else (lambda c=cid: app.toggle_cond(c))
                ui.button(f"sel:cond:{cid}", cx, cy, cw, 26, "", active=on, thumb=icon_path(cid) or None,
                          on_click=fn, center=True)
                if ui.hotspot(f"sel:condtip:{cid}", cx, cy, cw, 26, on_click=fn):
                    ui.text(x + 8, y + 82, label + (" (ligado)" if on else ""), TEXT)
            y += _r(ROW_COND)
        elif kind == "swatches":
            colors = it[1]
            cur = (tuple(round(c, 2) for c in app.sel_prop.color) if app.sel_prop is not None else None)
            sw = 16
            gap = (w - 16 - sw * len(colors)) / max(len(colors) - 1, 1) if len(colors) > 1 else 0
            gap = min(gap, 8)
            for i, col in enumerate(colors):
                active = tuple(round(c, 2) for c in col) == cur
                ui.swatch(f"sel:color:{i}", x + 8 + i * (sw + gap), y + 4, sw, col, active,
                          on_click=lambda i=i: app.set_prop_color(i))
            y += _r(ROW_SWATCH)


def _num_field(ui, app, wid, fid, x, y, w, label, value):
    """Caixinha de número: clica, digita, Enter aplica."""
    nf = getattr(app, "numfield", None)
    focused = nf is not None and nf["id"] == fid
    ui.text(x - 0, y + 3, label, DIM)
    bx = x + ui.text_width(label) + 4
    bw = w - (bx - x) + 10
    hover = ui.hotspot(wid, bx, y, bw, 22, lambda f=fid: app.focus_num(f))
    ui.rect(bx, y, bw, 22, ACCENT if focused else (BTN_HOVER if hover else BTN))
    ui.rect(bx + 1, y + 1, bw - 2, 20, TRACK)
    txt = nf["text"] if focused else value
    tw = ui.text(bx + 5, y + 3, ui.fit_text(txt, bw - 8), TEXT)
    if focused:
        import time as _t
        if int(_t.time() * 2) % 2 == 0:
            ui.rect(bx + 6 + (tw or 0), y + 3, 2, ui.line_h, TEXT)


TERRAIN_LABELS = [("up", "Elevar"), ("down", "Baixar"), ("level", "Nivelar"), ("smooth", "Suavizar")]


def _terrain_panel(ui, app, x, y, w, bottom):
    t = app.terr
    tw = (w - 4) / 2
    ui.text(x, y, "MODELAR TERRENO", DIM)
    y += 22
    for i, (key, label) in enumerate(TERRAIN_LABELS):
        ui.button(f"terr:{key}", x + (i % 2) * (tw + 4), y + (i // 2) * 30, tw, 26, label, center=True,
                  active=t["mode"] == key, on_click=lambda k=key: app.set_terrain_mode(k))
    y += 64
    ui.slider("terr:radius", x, y, w, t["radius"], 1.0, 16.0, f"Tamanho do pincel  {t['radius']:.2g}",
              lambda v: app.set_terrain_param("radius", v))
    y += 46
    if t["mode"] in ("up", "down"):
        ui.slider("terr:strength", x, y, w, t["strength"], 0.2, 4.0, f"Força  {t['strength']:.2g}",
                  lambda v: app.set_terrain_param("strength", v))
        y += 46
    elif t["mode"] == "level":
        ui.slider("terr:target", x, y, w, t["target"], -8.0, 16.0, f"Altura alvo  {t['target']:.2f}",
                  lambda v: app.set_terrain_param("target", v))
        y += 46
        ui.text(x, y - 4, "Shift+clique pega a altura", DIM)
        y += 22
    ui.text(x, y, "COR DO TERRENO", DIM)
    y += 22
    per = 4
    sw = (w - 3 * 6) / per
    for i, col in enumerate(TERRAIN_COLORS):
        ui.swatch(f"terr:col{i}", x + (i % per) * (sw + 6), y + (i // per) * (sw + 6), sw, col,
                  active=tuple(round(c, 2) for c in app.scene.terrain_color) == tuple(round(c, 2) for c in col),
                  on_click=lambda c=col: app.set_terrain_color(c))
    y += 2 * (sw + 6) + 6
    ui.button("terr:clear", x, y, w, 26, "Zerar terreno", center=True, enabled=bool(app.scene.terrain),
              on_click=app.clear_terrain)
    return y + 34


def _prefabs_body(ui, app, x, y, w, bottom):
    half = (w - 4) / 2
    have = bool(app.props_selected())
    ui.button("pf:save", x, y, w, 26, "Salvar seleção como prefab", center=True, enabled=have,
              on_click=getattr(app, "prefab_save_dialog", None))
    y += 34
    ui.text(x, y, "REPETIR A SELEÇÃO", DIM)
    y += 22
    ui.text(x, y + 4, f"Cópias: {app.rep_n}", TEXT)
    ui.button("pf:n-", x + w - 108, y, 24, 22, "-", center=True, on_click=lambda: app.set_rep("n", -1))
    ui.button("pf:n+", x + w - 78, y, 24, 22, "+", center=True, on_click=lambda: app.set_rep("n", 1))
    ui.button("pf:n+5", x + w - 48, y, 48, 22, "+5", center=True, on_click=lambda: app.set_rep("n", 5))
    y += 26
    ui.text(x, y + 4, f"Distância/raio: {app.rep_step}", TEXT)
    ui.button("pf:s-", x + w - 108, y, 24, 22, "-", center=True, on_click=lambda: app.set_rep("s", -1))
    ui.button("pf:s+", x + w - 78, y, 24, 22, "+", center=True, on_click=lambda: app.set_rep("s", 1))
    ui.button("pf:s+5", x + w - 48, y, 48, 22, "+5", center=True, on_click=lambda: app.set_rep("s", 5))
    y += 28
    third = (w - 8) / 3
    for i, (mode, label) in enumerate((("x", "Linha X"), ("z", "Linha Z"), ("ring", "Círculo"))):
        ui.button(f"pf:rep:{mode}", x + i * (third + 4), y, third, 26, label, center=True, enabled=have,
                  on_click=lambda m=mode: app.repeat_selected(m))
    y += 36
    ui.text(x, y, "PREFABS (R gira ao colocar)", DIM)
    y += 22
    items = app.prefabs.items
    if not items:
        ui.text(x, y, "Nenhum ainda.", DIM)
        return y + 24
    rows = max(int((bottom - y - 8) // 30), 1)
    for i, it in enumerate(items[:rows]):
        ui.button(f"pf:use:{i}", x, y, w - 30, 26, f"{it['name']} ({len(it['props'])})",
                  on_click=lambda i=i: app.prefab_use(i))
        ui.button(f"pf:del:{i}", x + w - 26, y, 26, 26, "x", center=True, on_click=lambda i=i: app.prefab_delete(i))
        y += 30
    return y


def _lib_list(ui, app, kind, x, y, w, bottom):
    """Biblioteca com pastas: barra de pastas + itens da pasta escolhida. kind: "char" (personagens) | "obj" (objetos 3D)."""
    lib = app.characters if kind == "char" else app.objects
    cur = getattr(app, f"{kind}_folder", None)
    half = (w - 4) / 2
    ui.button(f"{kind}:newfolder", x, y, half, 24, "+ Pasta", center=True,
              on_click=lambda: app.folder_new_dialog(kind))
    named = cur is not None and cur != ""
    ui.button(f"{kind}:renfolder", x + half + 4, y, half / 2 - 2, 24, "Nome", center=True, enabled=named,
              on_click=lambda: app.folder_rename_dialog(kind))
    ui.button(f"{kind}:delfolder", x + half + 4 + half / 2 + 2, y, half / 2 - 2, 24, "Apagar", center=True,
              enabled=named, on_click=lambda: app.folder_delete(kind))
    y += 28
    chips = [(None, "Todas")] + ([("", "Sem pasta")] + [(f, f) for f in lib.folders] if lib.folders else [])
    for i, (val, label) in enumerate(chips):
        cx = x + (i % 2) * (half + 4)
        ui.button(f"{kind}:folder:{i}", cx, y, half, 22, label, center=True, active=(cur == val),
                  on_click=lambda v=val: app.set_view_folder(kind, v))
        if i % 2 == 1 or i == len(chips) - 1:
            y += 26
    y += 2
    rows_all = lib.in_folder(cur)
    if not rows_all:
        app.lib_scroll = 0
        ui.text(x, y, "Nada aqui ainda." if lib.items else "Nenhum ainda.", DIM)
        if kind == "char" and not lib.items:
            ui.text(x, y + 20, "Crie um acima ou", DIM)
            ui.text(x, y + 40, "solte imagens aqui.", DIM)
        return
    rows = max(int((bottom - y - 20) // LIB_ROW), 1)
    app.lib_scroll = max(0, min(app.lib_scroll, max(len(rows_all) - rows, 0)))
    for pos in range(app.lib_scroll, min(len(rows_all), app.lib_scroll + rows)):
        k, it = rows_all[pos]
        if kind == "char":
            armed = app.tool == "token" and app.token_source == ("char", k)
            ui.button(f"char:{k}", x, y, w - 56, LIB_ROW - 4, it.name, active=armed, thumb=it.preview,
                      on_press=lambda k=k: app.set_char(k))
        else:
            armed = app.tool == "object" and getattr(app, "object_source", -1) == k
            ui.button(f"obj:{k}", x, y, w - 56, LIB_ROW - 4, it.name, active=armed,
                      on_press=lambda k=k: app.set_object(k))
        ui.button(f"{kind}move:{k}", x + w - 52, y, 24, LIB_ROW - 4, ">",
                  on_click=lambda k=k: app.cycle_item_folder(kind, k))
        ui.button(f"{kind}del:{k}", x + w - 24, y, 24, LIB_ROW - 4, "x",
                  on_click=lambda k=k: app.delete_item(kind, k))
        y += LIB_ROW
    if len(rows_all) > rows:
        ui.text(x, bottom - 18, f"{app.lib_scroll + 1}-{min(len(rows_all), app.lib_scroll + rows)} de {len(rows_all)}", DIM)


TOOLBAR_TIPS = {"select": "Cursor (V)", "token": "Token (T)", "box": "Construir (B)", "erase": "Apagar (X)",
                "terrain": "Relevo (N)", "area": "Área (K)", "brush": "Pincel (P)", "bucket": "Balde (G)",
                "ruler": "Régua e ping (U)", "draw": "Desenhar (L)"}


def _toolbar(ui, app, W, H):
    """Barra de ferramentas estreita no canto direito: só ícones (o nome aparece ao passar o mouse)."""
    rx = W - RIGHT_W
    ui.panel(rx, 0, RIGHT_W, H)
    editing = getattr(app, "editing", True)
    player = getattr(app, "is_player", False)
    s = 44
    x = rx + (RIGHT_W - s) / 2
    y = PAD + 4
    keys = ([k for k, _ in GROUP_SELECT] if not player else ["select"]) + [k for k, _ in GROUP_FX]
    groups = [keys]
    if editing and not player:
        groups.append([k for k, _ in GROUP_BUILD])
    for gi, grp in enumerate(groups):
        for key in grp:
            ui.icon_button(f"tool:{key}", x, y, s, TOOL_ICONS[key], TOOLBAR_TIPS.get(key, key),
                           active=app.tool == key, on_click=lambda k=key: app.set_tool(k))
            y += s + 6
        y += 8
        ui.rect(rx + 14, y - 8, RIGHT_W - 28, 1, (1, 1, 1, 0.12))
    if not player:
        ui.icon_button("history:undo", x, y, s, "undo", "Desfazer (Ctrl+Z)", enabled=bool(app.history), on_click=app.undo)
        y += s + 6
        ui.icon_button("history:redo", x, y, s, "redo", "Refazer (Ctrl+Y)", enabled=bool(app.redo_stack), on_click=app.redo)


def _options(ui, app, W, H):
    """Opções da ferramenta ativa (pincel/balde/relevo): cartão pequeno ao lado da barra de ferramentas."""
    if app.tool in ("ruler", "draw"):
        _fx_options(ui, app, W, H)
        return
    editing = getattr(app, "editing", True)
    if not editing or getattr(app, "is_player", False):
        return
    terrain = app.tool == "terrain"
    paint = app.tool in PAINT_TOOLS
    if not (terrain or paint):
        return
    w = 232
    h = min(430 if terrain else 360, H - 190)
    x = W - RIGHT_W - 8 - w
    y = 92
    ui.panel(x, y, w, h)
    ui.clip_y = (y, y + h - 6)
    if terrain:
        _terrain_panel(ui, app, x + PAD, y + PAD, w - 2 * PAD, y + h)
    else:
        ui.text(x + PAD, y + PAD, "COR DO PINCEL" if app.tool == "brush" else "COR DO BALDE", DIM)
        draw_color_picker(ui, app, app.paint, x + PAD, y + PAD + 22, w - 2 * PAD, focused=getattr(app, "hex_focus", False),
                          on_wheel=lambda hsv: app.color_wheel_changed(app.paint, hsv),
                          on_swatch=lambda rgb: app.color_pick_swatch(app.paint, rgb), wid="paint",
                          on_focus=app.focus_hex)
    ui.clip_y = None


def _fx_options(ui, app, W, H):
    """Opções da régua (regra da diagonal) e do desenho (forma, cor, espessura, apagar)."""
    w = 232
    x = W - RIGHT_W - 8 - w
    y = 92
    if app.tool == "ruler":
        h = 150
        ui.panel(x, y, w, h)
        ui.text(x + PAD, y + PAD, "RÉGUA E PING", DIM)
        for i, (rid, label) in enumerate(fx.RULES):
            ui.button(f"ruler:{rid}", x + PAD, y + PAD + 22 + i * 30, w - 2 * PAD, 26, label, center=True,
                      active=app.ruler_rule == rid, on_click=lambda r=rid: app.set_ruler_rule(r))
        ui.text(x + PAD, y + PAD + 86, "Arraste: mede (Alt = livre)", DIM)
        ui.text(x + PAD, y + PAD + 106, "Clique: ping pra todos", DIM)
        return
    h = 292
    ui.panel(x, y, w, h)
    ui.text(x + PAD, y + PAD, "DESENHAR", DIM)
    kinds = (("pen", "Caneta"), ("line", "Linha"), ("arrow", "Seta"), ("rect", "Retângulo"), ("circle", "Círculo"))
    bw = (w - 2 * PAD - 6) / 2
    for i, (k, label) in enumerate(kinds):
        ui.button(f"draw:k:{k}", x + PAD + (i % 2) * (bw + 6), y + PAD + 22 + (i // 2) * 30, bw, 26, label, center=True,
                  active=app.draw_kind == k, on_click=lambda k=k: app.set_draw_kind(k))
    cy = y + PAD + 22 + 3 * 30 + 6
    sw = 18
    for i, col in enumerate(fx.DRAW_COLORS):
        ui.swatch(f"draw:c:{i}", x + PAD + 4 + i * (sw + 6), cy, sw, col, app.draw_color == i,
                  on_click=lambda i=i: app.set_draw_color(i))
    wy = cy + 30
    for i, label in enumerate(("Fina", "Média", "Grossa")):
        ui.button(f"draw:w:{i}", x + PAD + i * ((w - 2 * PAD) / 3), wy, (w - 2 * PAD) / 3 - 4, 26, label, center=True,
                  active=app.draw_width == i, on_click=lambda i=i: app.set_draw_width(i))
    ui.button("draw:undo", x + PAD, wy + 36, w - 2 * PAD, 26, "Apagar meu último", center=True, on_click=app.undo_my_drawing)
    if not getattr(app, "is_player", False):
        ui.button("draw:clear", x + PAD, wy + 66, w - 2 * PAD, 26, "Limpar todos os desenhos", center=True,
                  on_click=app.clear_drawings)


def _floating_card(ui, app, W, H):
    """Cartão do objeto/token selecionado: flutua no canto esquerdo."""
    _SCALE[0] = 1.0
    card_h = _card_height(app)
    if not card_h:
        return
    room = H - 60 - 200
    if card_h > room:
        _SCALE[0] = max(0.66, room / card_h)
        card_h = _card_height(app)
    x, top = PAD + 6, 58
    ui.panel(x - 6, top - 6, CARD_W + 12, card_h + 12)
    _draw_card(ui, app, x, CARD_W, top)


def _bar_items(app):
    mods = getattr(app, "mods", None)
    extra = (mods.bar_items() + [("mods", "Mods")]) if mods is not None else []
    if getattr(app, "is_player", False):
        return [("player", "Jogador"), ("env", "Clima")] + extra
    if getattr(app, "editing", True):
        return [("tokens", "Peões"), ("chars", "Meus"), ("map", "Mapa"), ("objs", "3D"), ("prefabs", "Prefabs"), ("layers", "Camadas"),
                ("env", "Ambiente")] + extra
    return [("tokens", "Peões"), ("chars", "Meus"), ("env", "Ambiente")] + extra


def _drawer_height(app, kind):
    if kind == "mods":
        return 100 + 140 * max(len(app.mods.mods), 1)
    if kind == "tokens":
        return 62 + 30 * len(PRESETS)
    if kind == "env":
        return 670
    if kind == "layers":
        n = len(MAP_LAYERS)
        h = 70 + 25 * n
        levels = app.scene.levels()
        if levels:
            h += 40 + 27 * (len(levels) + 1)
        if app.selected is not None:
            h += 90 + 28 * max(len(app.selected.layers), 1)
        return h
    if kind == "player":
        n = len(app.scene.levels())
        mine = sum(1 for t in app.scene.tokens if app.net.owns(t.uid))
        return 330 + 30 * (3 + (len(PRESETS) + 2) // 3) + 30 * mine + (40 + 27 * (n + 1) if n else 0)
    if kind == "map":
        return 350
    if kind == "prefabs":
        return 320 + 30 * min(len(getattr(app, "prefabs").items), 10)
    return 600


def _bar_and_drawer(ui, app, W, H):
    """Barra inferior (Peões, Meus, Mapa, 3D, Camadas, Ambiente) e a gaveta do botão aberto, subindo da barra."""
    items = _bar_items(app)
    bw, gap = 88, 4
    total = len(items) * bw + (len(items) - 1) * gap
    bx = (W - RIGHT_W - total) / 2
    by = H - BAR_H - 14
    ui.panel(bx - 8, by - 6, total + 16, BAR_H + 12)
    cur = getattr(app, "drawer", None)
    setter = getattr(app, "set_drawer", None)
    for i, (key, label) in enumerate(items):
        ui.button(f"bar:{key}", bx + i * (bw + gap), by, bw, BAR_H, label, center=True, active=cur == key,
                  on_click=(lambda k=key: setter(k)) if setter else None)
    if cur is None or cur not in [k for k, _ in items]:
        app.drawer_rect = None
        return
    dh = min(_drawer_height(app, cur), H - 170)
    dx = min(max(bx, 8), W - RIGHT_W - DRAWER_W - 8)
    dy = by - 12 - dh
    app.drawer_rect = (dx, dy, DRAWER_W, dh)
    ui.panel(dx, dy, DRAWER_W, dh)
    scroll = int(getattr(app, "left_scroll", 0))
    x, w, y = dx + PAD, DRAWER_W - 2 * PAD, dy + PAD - scroll
    bottom = dy + dh - PAD
    ui.clip_y = (dy + 4, dy + dh - 4)
    title = dict(items).get(cur, "")
    ui.text(x, y, title.upper(), DIM)
    y += 24
    end_y = y
    half = (w - 4) / 2
    editing = getattr(app, "editing", True)
    if cur == "tokens":
        for i, (name, color) in enumerate(PRESETS):
            ui.button(f"preset:{i}", x, y, w, 26, name,
                      active=(app.tool == "token" and app.token_source == ("preset", i)),
                      swatch=color, on_press=lambda i=i: app.set_preset(i))
            y += 30
        end_y = y
    elif cur == "objs":
        end_y = bottom - 8
        ui.button("obj:import", x, y, half, 26, "Cenário...", center=True,
                  on_click=getattr(app, "import_object_dialog", None))
        ui.button("obj:import_alive", x + half + 4, y, half, 26, "Ser vivo...", center=True,
                  on_click=lambda: app.import_object_dialog(alive=True))
        y += 30
        p = app.sel_prop
        ui.button("obj:save", x, y, w, 24, "Guardar o selecionado", center=True,
                  enabled=p is not None and p.kind == "model", on_click=getattr(app, "save_object_from_selected", None))
        y += 30
        ui.button("obj:scatter", x, y, w, 24, "Espalhar arrastando: " + ("SIM" if app.scatter_on else "não"), center=True,
                  active=app.scatter_on, on_click=getattr(app, "toggle_scatter", None))
        y += 28
        if app.scatter_on:
            ui.text(x, y + 4, f"Raio {app.scatter_r}", DIM)
            ui.button("obj:sr-", x + 70, y, 24, 22, "-", center=True, on_click=lambda: app.set_scatter("r", -1))
            ui.button("obj:sr+", x + 98, y, 24, 22, "+", center=True, on_click=lambda: app.set_scatter("r", 1))
            ui.text(x + 140, y + 4, f"Qtd {app.scatter_k}", DIM)
            ui.button("obj:sk-", x + 200, y, 24, 22, "-", center=True, on_click=lambda: app.set_scatter("k", -1))
            ui.button("obj:sk+", x + 228, y, 24, 22, "+", center=True, on_click=lambda: app.set_scatter("k", 1))
            y += 28
        _lib_list(ui, app, "obj", x, y, w, bottom)
    elif cur == "map":
        ui.button("map:import", x, y, w, 26, "Importar mapa (imagem)", center=True, on_click=app.import_map_dialog)
        y += 30
        ui.button("map:dd2vtt", x, y, w, 24, "Importar .dd2vtt (Dungeondraft)", center=True,
                  on_click=app.import_dd2vtt_dialog)
        y += 28
        ui.button("map:model", x, y, half, 24, "Modelo: cenário", center=True,
                  on_click=app.import_model_dialog)
        ui.button("map:model_alive", x + half + 4, y, half, 24, "Modelo: ser vivo", center=True,
                  on_click=lambda: app.import_model_dialog(alive=True))
        y += 28
        ui.button("scene:import", x, y, half, 24, "Abrir .json", center=True, on_click=app.import_scene_dialog)
        ui.button("scene:export", x + half + 4, y, half, 24, "Salvar .json", center=True,
                  on_click=app.export_scene_dialog)
        y += 32
        ui.text(x, y, "PEÇAS DE CONSTRUÇÃO", DIM)
        y += 22
        for kind in BUILD_ORDER:                        # duas colunas compactas
            pass
        col_w = half
        for i, kind in enumerate(BUILD_ORDER):
            tk, label, _extra = BUILD_PALETTE[kind]
            ui.button(f"kind:{kind}", x + (i % 2) * (col_w + 4), y, col_w, 24, label,
                      active=(app.tool == "box" and app.build_kind == kind),
                      swatch=KINDS[tk]["color"], on_press=lambda k=kind: app.set_build_kind(k))
            if i % 2 == 1 or i == len(BUILD_ORDER) - 1:
                y += 27
        end_y = y
    elif cur == "chars":
        end_y = bottom - 8
        ui.button("char:new", x, y, w, 28, "+ Personagem", on_click=app.new_character_dialog)
        y += 32
        ui.button("char:import", x, y, half, 24, "Importar", center=True,
                  on_click=getattr(app, "import_character_dialog", None))
        ui.button("char:export", x + half + 4, y, half, 24, "Exportar", center=True,
                  enabled=getattr(app, "_export_source", lambda: None)() is not None,
                  on_click=getattr(app, "export_character_dialog", None))
        y += 28
        ui.button("char:exportall", x, y, w, 24, "Exportar todos (.json)", center=True,
                  on_click=getattr(app, "export_all_characters", None))
        y += 32
        _lib_list(ui, app, "char", x, y, w, bottom)
    elif cur == "prefabs":
        end_y = _prefabs_body(ui, app, x, y, w, bottom)
    elif cur == "layers":
        end_y = _layers_body(ui, app, x, y, w)
    elif cur == "env":
        end_y = _env_body(ui, app, x, y, w)
    elif cur == "player":
        end_y = _player_body(ui, app, x, y, w)
    elif cur == "mods":
        end_y = _mods_body(ui, app, x, y, w)
    try:
        app.left_max_scroll = max(0, int(end_y + scroll - bottom + 8))
        app.left_scroll = min(scroll, app.left_max_scroll)
    except AttributeError:
        pass
    ui.clip_y = None


def _mods_body(ui, app, x, y, w):
    """Lista dos mods (pasta mods/): liga/desliga e dá a permissão da 1ª vez pra mods com código."""
    mm = app.mods

    def _again():
        added, gone = mm.rescan()
        app.say(f"{len(added)} mod(s) novo(s), {len(gone)} removido(s)" if (added or gone) else "Nenhuma mudança na pasta mods/", 3.0)

    ui.button("mod:rescan", x, y - 6, w, 24, "Procurar mods de novo", center=True, on_click=_again)
    y += 30
    if not mm.mods:
        ui.text(x, y, ui.fit_text("Nenhum mod na pasta mods/", w), DIM)
        return y + 24
    for m in mm.mods:
        on = mm.enabled(m.id)
        ui.text(x, y, ui.fit_text(f"{m.name}  v{m.version}", w - 92), TEXT)
        if m.ok:
            ui.button(f"mod:on:{m.id}", x + w - 84, y - 4, 84, 24, "Ligado" if on else "Desligado", center=True,
                      active=on, on_click=lambda i=m.id: mm.toggle(i))
        info = m.description if m.ok else "Erro: " + m.error
        color = DIM if m.ok else (1.0, 0.55, 0.45, 1.0)
        if m.ok and m.state == "error":
            info, color = "Desligado por erro: " + m.runtime_error, (1.0, 0.55, 0.45, 1.0)
        ly = y + 24
        for ln in _wrap_lines(ui, ("por " + m.author + ". " if m.author else "") + info, w)[:3]:
            ui.text(x, ly, ln, color)
            ly += 18
        if m.ok and on and m.state == "pending":
            ui.text(x, ly, ui.fit_text("Tem código: só permita se confia.", w), (1.0, 0.8, 0.4, 1.0))
            ui.button(f"mod:ok:{m.id}", x, ly + 22, w, 24, "Permitir e carregar", center=True, active=True,
                      on_click=lambda i=m.id: mm.approve(i))
        y += 140
    return y


def _wrap_lines(ui, text, w):
    out, cur = [], ""
    for word in (text or "").split():
        cand = word if not cur else cur + " " + word
        if ui.text_width(cand) <= w:
            cur = cand
        else:
            out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out


def _player_body(ui, app, x, y, w):
    ui.text(x, y, "Você é jogador", TEXT)
    ui.button("player:token", x, y + 26, w, 28, "+ Meu token", center=True,
              on_click=getattr(app, "player_token_dialog", None))
    ui.button("player:import", x, y + 58, w, 28, "Importar (.json)", center=True,
              on_click=getattr(app, "import_character_dialog", None))
    ty = y + 94
    if getattr(app, "last_character_path", lambda: "")():
        ui.button("player:last", x, y + 90, w, 28, "Usar o último", center=True,
                  on_click=getattr(app, "import_last_character", None))
        ty = y + 126
    ui.text(x, ty, "TOKENS SIMPLES (sem imagem)", DIM)
    ty += 22
    cw = (w - 8) / 3
    for i, (name, color) in enumerate(PRESETS):
        ui.button(f"player:preset:{i}", x + (i % 3) * (cw + 4), ty + (i // 3) * 30, cw, 26, name,
                  swatch=color, on_click=(lambda i=i: app.player_preset(i)) if hasattr(app, "player_preset") else None)
    ty += 30 * ((len(PRESETS) + 2) // 3) + 6
    ui.text(x, ty, "Clique num token e depois numa célula", DIM)
    ui.text(x, ty + 20, "pra mover. Arraste o token pra girar.", DIM)
    end_y = ty + 48
    mine = [t for t in app.scene.tokens if app.net.owns(t.uid)]
    if mine:
        ui.text(x, end_y, "MEUS TOKENS", DIM)
        end_y += 22
        for t in mine:
            ui.button(f"ptok:{t.uid}", x, end_y, w, 26, t.name, active=t is app.selected,
                      on_click=lambda u=t.uid: app.player_select_token(u))
            end_y += 30
    sel = app.selected
    if sel is not None and app.net.owns(sel.uid) and len(sel.layers) > 1:
        ui.text(x, end_y + 4, "FORMAS (Q/E troca)", DIM)
        end_y += 26
        for i, layer in enumerate(sel.layers):
            ui.button(f"player:layer:{i}", x, end_y, w, 26, layer.name, active=layer.visible,
                      on_click=lambda i=i: app.player_layer(i))
            end_y += 30
    return _levels_body(ui, app, x, end_y + 8, w) + 8


def draw_color_picker(ui, app, st, x, y, w, focused, on_wheel, on_swatch, wid, on_focus=None):
    """Roda cromática (anel + triângulo), campo hex e cores prontas. `st` = {"hsv", "name"}. Devolve o y de baixo."""
    from . import colorpick
    R = min(w / 2.0, 92.0)
    cx, cy = x + w / 2.0, y + R
    ui.color_wheel(f"{wid}:wheel", cx, cy, R, st["hsv"], on_wheel)
    y = cy + R + 10
    chip = 34
    fw = w - chip - 6
    if on_focus is not None:
        ui.hotspot("hex:field", x, y, fw, 28, on_click=on_focus)
    ui.textfield(x, y, fw, 28, st["name"], "#RRGGBB", focused=focused)
    rgb = colorpick.parse_hex(st["name"]) or colorpick.hsv_to_rgb(st["hsv"])
    ui.rect(x + w - chip - 1, y - 1, chip + 2, 30, (0.0, 0.0, 0.0, 0.6))
    ui.rect(x + w - chip, y, chip, 28, (*rgb, 1.0))
    y += 38
    per = 6
    sw = (w - 4 - (per - 1) * 8) / per
    cur = colorpick.to_hex(rgb)
    for i, col in enumerate(PAINT_COLORS):
        sx = x + 2 + (i % per) * (sw + 8)
        sy = y + 2 + (i // per) * (sw + 8)
        ui.swatch(f"{wid}:sw:{i}", sx, sy, sw, col, colorpick.to_hex(col) == cur,
                  on_click=lambda c=col: on_swatch(c))
    return y + 2 + ((len(PAINT_COLORS) + per - 1) // per) * (sw + 8)


def _draw_color_dialog(ui, app, W, H):
    d = app.dialog
    bw = 300
    inner = bw - 40
    R = min(inner / 2.0, 92.0)
    bh = int(40 + 2 * R + 10 + 38 + 2 * ((inner - 4 - 40) / 6 + 8) + 20 + 52)
    x0, y0 = (W - bw) / 2, (H - bh) / 2
    ui.panel(x0, y0, bw, bh)
    ui.rect(x0, y0, bw, 3, ACCENT)
    ui.text(x0 + 20, y0 + 14, "COR LIVRE", TEXT)
    bottom = draw_color_picker(ui, app, d, x0 + 20, y0 + 40, inner, focused=True,
                               on_wheel=app.color_dialog_wheel,
                               on_swatch=lambda rgb: app.color_pick_swatch(d, rgb), wid="dlgcolor")
    by = y0 + bh - 46
    ok = app.dialog_ready()
    ui.button("dlg:cancel", x0 + bw - 20 - 120 - 8 - 110, by, 110, 30, "Cancelar", center=True,
              on_click=app.dialog_cancel)
    ui.button("dlg:ok", x0 + bw - 20 - 120, by, 120, 30, "Aplicar", center=True, active=ok, enabled=ok,
              on_click=app.dialog_confirm)


def _env_body(ui, app, x, y, w):
    """Clima, hora do dia e opções de exibição."""
    if getattr(app, "is_player", False):  # jogador só vê o clima e a hora que o mestre escolheu
        ui.text(x, y, "CLIMA", DIM)
        label = next((l for k, l, _ in WEATHERS if k == app.weather), app.weather)
        ui.text(x, y + 24, label, TEXT)
        ui.text(x, y + 56, "HORA DO DIA", DIM)
        ui.text(x, y + 80, format_hour(app.hour), TEXT)
        if getattr(app, "net", None) is not None and app.net.my_lock:
            ui.text(x, y + 120, "Movimento travado pelo mestre", (1.0, 0.6, 0.4, 1.0))
        return y + 160
    ui.text(x, y, "CLIMA", DIM)
    y += 24
    third = (w - 8) / 3
    for i, (key, label, _sc) in enumerate(WEATHERS):
        col = i % 3
        ui.button(f"weather:{key}", x + col * (third + 4), y, third, 26, label, center=True,
                  active=app.weather == key, on_click=lambda k=key: app.set_weather(k))
        if col == 2 or i == len(WEATHERS) - 1:
            y += 30
    y += 6
    ui.slider("intensity", x, y, w, app.intensity, 0.1, 1.0,
              f"Intensidade  {int(round(app.intensity * 100))}%", app.set_intensity)
    y += 50
    ui.text(x, y, "HORA DO DIA", DIM)
    y += 22
    ui.slider("hour", x, y, w, app.hour, 0.0, 24.0, f"Hora  {format_hour(app.hour)}", app.set_hour)
    y += 50
    half = (w - 4) / 2
    ui.button("auto_time", x, y, half, 28, "Tempo auto", active=app.auto_time,
              on_click=app.toggle_auto, center=True)
    ui.button("show_fps", x + half + 4, y, half, 28, "FPS", active=getattr(app, "show_fps", False),
              on_click=getattr(app, "toggle_fps", lambda: None), center=True)
    y += 34
    ui.button("terrain2d", x, y, w, 28, "Relevo no 2D", active=getattr(app, "show_terrain_2d", True),
              on_click=getattr(app, "toggle_terrain_2d", lambda: None), center=True)
    y += 34
    ui.button("render_scale", x, y, w, 28, f"Resolução do 3D: {int(getattr(app, 'render_scale', 1.0) * 100)}% (clique pra trocar)",
              on_click=getattr(app, "cycle_render_scale", lambda: None), center=True,
              active=getattr(app, "render_scale", 1.0) < 1.0)
    y += 34
    lq = getattr(app, "light_quality", 0)
    ui.button("light_quality", x, y, w, 28, "Qualidade das luzes: " + ("alta", "média", "baixa")[lq],
              on_click=getattr(app, "cycle_light_quality", lambda: None), center=True, active=lq > 0)
    y += 34
    dd = getattr(app, "draw_distance", 0)
    ui.button("draw_distance", x, y, w, 28, "Distância de desenho: " + ("sem limite", "longe", "média", "curta")[dd],
              on_click=getattr(app, "cycle_draw_distance", lambda: None), center=True, active=dd > 0)
    y += 34
    ui.button("dedupe", x, y, w, 28, "Remover peças repetidas", on_click=getattr(app, "dedupe_props", None), center=True,
              enabled=bool(getattr(app, "editing", False)))
    y += 34
    ui.button("lights_night", x, y, w, 28, "Luzes só à noite (18h–6h)", active=getattr(app.scene, "lights_night", False),
              on_click=getattr(app, "toggle_lights_night", lambda: None), center=True)
    y += 34
    ui.button("show_msgs", x, y, w, 28, "Avisos das ações na tela (F4)", active=getattr(app, "show_msgs", True),
              on_click=getattr(app, "toggle_msgs", lambda: None), center=True)
    return y + 40


def _levels_body(ui, app, x, y, w):
    """Botões de andares (ver até): cada jogador escolhe só pra ele; não muda o que os outros veem."""
    levels = app.scene.levels()
    if not levels:
        return y
    ui.text(x, y, "ANDARES (ver até)", DIM)
    y += 22
    cuts = [None] + [lv for lv in levels]       # None = tudo; senão corta a partir da laje
    names = ["Todos"]
    up = 0
    for lv in levels:                           # laje abaixo do chão (tampa de porão): botão "Porão" mostra só o que está embaixo
        if lv < -0.01:
            names.append("Porão")
        else:
            names.append("Térreo" if up == 0 else f"Andar {up}")
            up += 1
    cur = app.scene.cut
    for cut, name in zip(cuts, names):
        active = (cut is None and cur == float("inf")) or (cut is not None and abs(cur - cut) < 1e-6)
        ui.button(f"level:{name}", x, y, w, 24, name, center=True, active=active,
                  on_click=lambda c=cut: app.set_level_cut(c))
        y += 27
    return y + 8


def _layers_body(ui, app, x, y, w):
    """Camadas do mapa (mostrar/travar por tipo), andares e camadas do token selecionado."""
    for key, label in MAP_LAYERS:
        if key == MAP_LAYERS[0][0]:
            ui.text(x, y, "MAPA", DIM)
            ui.text(x + w - ui.text_width("trava"), y, "trava", DIM)
            y += 22
        on = app.scene.layers_visible.get(key, True)
        ui.checkbox(f"map:vis:{key}", x, y + 2, 20, on, on_click=lambda k=key: app.toggle_map_layer(k))
        ui.text(x + 28, y + (24 - ui.line_h) / 2 + 1, label, TEXT if on else DIM)
        locked = app.scene.layers_locked.get(key, False)
        ui.checkbox(f"map:lock:{key}", x + w - 20, y + 2, 20, locked, on_click=lambda k=key: app.toggle_map_lock(k))
        y += 25
    y += 10
    y = _levels_body(ui, app, x, y, w)

    # ---------------- camadas do token selecionado
    sel = app.selected
    if sel is None:
        return y
    ui.text(x, y, "CAMADAS DO TOKEN", DIM)
    y += 22
    ui.button("layer:add", x, y, w, 26, "+ Nova camada", center=True, on_click=app.new_layer_dialog)
    y += 32
    n = len(sel.layers)
    if n == 0:
        ui.text(x, y, "Sem camadas (peão).", DIM)
        return y + 24
    bw = w - 24 - 20 - 20 - 22 - 12
    for i in reversed(range(n)):  # de cima pra baixo, como num editor de imagem
        layer = sel.layers[i]
        ui.checkbox(f"layer:vis:{i}", x, y + 2, 20, layer.visible, on_click=lambda i=i: app.layer_toggle(i))
        ui.button(f"layer:solo:{i}", x + 24, y, bw, 24, layer.name, active=layer.visible,
                  on_click=lambda i=i: app.layer_solo(i))
        bx = x + 24 + bw + 4
        ui.button(f"layer:up:{i}", bx, y, 20, 24, "^", enabled=i < n - 1, on_click=lambda i=i: app.layer_move(i, +1))
        ui.button(f"layer:down:{i}", bx + 22, y, 20, 24, "v", enabled=i > 0, on_click=lambda i=i: app.layer_move(i, -1))
        ui.button(f"layer:del:{i}", x + w - 22, y, 22, 24, "x", on_click=lambda i=i: app.layer_remove(i))
        y += 28
    return y


def _net_overlay(ui, app, W, H):
    """Caixa no canto do tabuleiro: o mestre vê código/IP e a lista de jogadores (travar/remover); o jogador vê onde está."""
    net = getattr(app, "net", None)
    if net is None:
        return
    x1 = W - RIGHT_W - 12
    if net.role == "client":
        txt = f"Online: {net.name}"
        w = ui.text_width(txt) + 24
        ui.rect(x1 - w, 52, w, 26, (0.06, 0.065, 0.09, 0.88))
        ui.text(x1 - w + 12, 52 + (26 - ui.line_h) / 2, txt, TEXT)
        return
    players = net.players()
    ips = getattr(app, "net_ips", None) or []
    ip = ips[0][0] if ips else "?"
    w = 244
    h = 8 + 20 + 20 + 30 + max(len(players), 1) * 26 + 8
    x, y = x1 - w, 52
    ui.rect(x, y, w, h, (0.06, 0.065, 0.09, 0.9))
    ui.text(x + 10, y + 8, ui.fit_text(f"SALA ONLINE   código {net.code}", w - 20), TEXT)
    ui.text(x + 10, y + 28, ui.fit_text(f"IP {ip}:{net.port}", w - 20), DIM)
    ui.button("net:lockall", x + 8, y + 50, w - 16, 24, "Todos travados" if net.lock_all else "Travar todos",
              center=True, active=net.lock_all, on_click=net.toggle_lock_all)
    ry = y + 82
    if not players:
        ui.text(x + 10, ry + 2, "Ninguém entrou ainda.", DIM)
    for p in players:
        ui.text(x + 10, ry + 3, ui.fit_text(p.name, 96), TEXT)
        ui.button(f"net:lock:{p.pid}", x + 112, ry, 84, 22, "Travado" if p.locked else "Livre", center=True,
                  active=p.locked, on_click=lambda p=p: net.toggle_lock(p))
        ui.button(f"net:kick:{p.pid}", x + 202, ry, 32, 22, "x", center=True, on_click=lambda p=p: net.kick(p))
        ry += 26


def draw_dialog(ui, app, W, H):
    d = app.dialog
    ui.disable_widgets()  # nada embaixo recebe clique enquanto a janela está aberta
    ui.rect(0, 0, W, H, (0, 0, 0, 0.58))
    if d["mode"] in ("text", "link", "folder"):
        _draw_simple_dialog(ui, app, W, H)
        return
    if d["mode"] == "color":
        _draw_color_dialog(ui, app, W, H)
        return
    bw, bh = 520, 560
    x0, y0 = (W - bw) / 2, (H - bh) / 2
    ui.panel(x0, y0, bw, bh)
    ui.rect(x0, y0, bw, 3, ACCENT)

    layer_mode = d["mode"] == "layer"
    rider = d.get("rider") is not None
    ui.text(x0 + 20, y0 + 16, "NOVA CAMADA" if layer_mode else ("TOKEN DO SER VIVO" if rider else "NOVO PERSONAGEM"), TEXT)
    if rider:
        sub = "Esse modelo é um ser vivo: escolha o nome e as imagens do token dele."
    elif layer_mode and app.selected is not None:
        sub = f"Uma forma nova pra {app.selected.name} (ex.: transformado, de armadura...)"
    else:
        sub = "Dê um nome e escolha as imagens PNG do personagem."
    ui.text(x0 + 20, y0 + 38, ui.fit_text(sub, bw - 40), DIM)

    ui.text(x0 + 20, y0 + 68, "Nome da camada" if layer_mode else "Nome", DIM)
    ui.textfield(x0 + 20, y0 + 90, bw - 40, 34, d["name"], "Digite o nome...")

    sy = y0 + 140
    for key, label, desc in SLOTS:
        path = d.get(key, "")
        ui.rect(x0 + 20, sy, 76, 76, (0.05, 0.055, 0.08, 1.0))
        if path:
            ui.image(x0 + 22, sy + 2, 72, 72, path)
        else:
            ui.text(x0 + 20 + (76 - ui.text_width("vazio")) / 2, sy + 30, "vazio", DIM)
        tx = x0 + 110
        tw = bw - 130
        ui.text(tx, sy, label, TEXT)
        ui.text(tx, sy + 20, ui.fit_text(desc, tw), DIM)
        name = os.path.basename(path) if path else "(nenhuma imagem)"
        ui.text(tx, sy + 40, ui.fit_text(name, tw), TEXT if path else DIM)
        ui.button(f"dlg:pick:{key}", tx, sy + 60, 112, 24, "Escolher...", on_click=lambda k=key: app.dialog_pick(k))
        if path and key != "front":
            ui.button(f"dlg:clear:{key}", tx + 118, sy + 60, 72, 24, "Limpar",
                      on_click=lambda k=key: app.dialog_clear(k))
        sy += 90

    by = y0 + bh - 46
    ui.text(x0 + 20, by + 5, ui.fit_text("Ou solte imagens aqui", 190), DIM)
    ok = app.dialog_ready() if hasattr(app, "dialog_ready") else bool(d["name"].strip() and d["front"])
    ui.button("dlg:cancel", x0 + bw - 20 - 120 - 8 - 150, by, 120, 30, "Cancelar", shortcut="Esc",
              on_click=app.dialog_cancel)
    ui.button("dlg:ok", x0 + bw - 20 - 150, by, 150, 30, "Adicionar" if layer_mode else "Criar",
              active=ok, enabled=ok, shortcut="Enter", on_click=app.dialog_confirm)


def _draw_simple_dialog(ui, app, W, H):
    """Janelinha de uma linha: texto do mapa ou link de um objeto."""
    d = app.dialog
    link = d["mode"] == "link"
    folder = d["mode"] == "folder"
    bw, bh = 560, (190 if (link or folder) else 262)
    x0, y0 = (W - bw) / 2, (H - bh) / 2
    ui.panel(x0, y0, bw, bh)
    ui.rect(x0, y0, bw, 3, ACCENT)
    pref = folder and d.get("kind") == "prefab"
    ui.text(x0 + 20, y0 + 16, "LINK" if link else (("PREFAB" if pref else "PASTA") if folder else "TEXTO NO MAPA"), TEXT)
    if folder:
        sub = "Dê um nome pro prefab (até 28 letras)." if pref else "Dê um nome pra pasta (até 24 letras)."
    elif link:
        who = d.get("title") or ""
        sub = f"Ctrl+clique em {who} abre. Aceita http(s), arquivo ou pasta. Vazio remove."
    else:
        sub = "O texto aparece flutuando no mapa 3D e no tabuleiro 2D."
    ui.text(x0 + 20, y0 + 38, ui.fit_text(sub, bw - 40), DIM)
    ui.textfield(x0 + 20, y0 + 70, bw - 40, 34, d["name"],
                 "https://..." if link else ("Nome da pasta..." if folder else "Digite o texto..."))
    if link:
        ui.text(x0 + 20, y0 + 110, ui.fit_text("Ctrl+V cola. Dá pra soltar um arquivo aqui.", bw - 40), DIM)
    elif not folder:
        ui.text(x0 + 20, y0 + 114, "Fonte", DIM)
        fw = (bw - 40 - 3 * 6) / 4
        for i, (key, (label, _f)) in enumerate(TEXT_FONTS.items()):
            ui.button(f"dlg:font:{key or 'padrao'}", x0 + 20 + (i % 4) * (fw + 6), y0 + 136 + (i // 4) * 32, fw, 26,
                      label, center=True, active=d.get("font", "") == key,
                      on_click=lambda k=key: app.dialog_font(k))
    by = y0 + bh - 46
    ok = app.dialog_ready() if hasattr(app, "dialog_ready") else bool(d["name"].strip() or link)
    ui.button("dlg:cancel", x0 + bw - 20 - 120 - 8 - 150, by, 120, 30, "Cancelar", shortcut="Esc",
              on_click=app.dialog_cancel)
    ui.button("dlg:ok", x0 + bw - 20 - 150, by, 150, 30, "Salvar" if link or d.get("target") else ("Criar" if folder else "Colocar"),
              active=ok, enabled=ok, shortcut="Enter", on_click=app.dialog_confirm)
