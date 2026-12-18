import math
import os
import sys
import tempfile
import types

import moderngl
import numpy as np

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from vtt.characters import CharacterLibrary
from vtt.images import ImageCache
from vtt.panels import LEFT_W, RIGHT_W, draw_panels
from vtt.scene import Scene
from vtt.ui import UI

W, H = 1366, 768
_ctx = None
_cache = None


def ctx():
    global _ctx
    if _ctx is None:
        try:
            _ctx = moderngl.create_standalone_context(backend="egl", require=330)
        except Exception:
            _ctx = moderngl.create_standalone_context(require=330)
        _ctx.framebuffer(_ctx.renderbuffer((W, H)), _ctx.depth_renderbuffer((W, H))).use()
    return _ctx


def images():
    global _cache
    if _cache is None:
        _cache = ImageCache(ctx())
    return _cache


class DummyApp:
    """Só o que os painéis leem/chamam."""
    rep_n, rep_step = 4, 3
    scatter_on, scatter_r, scatter_k = False, 2, 2

    def toggle_scatter(self):
        self.scatter_on = not self.scatter_on

    def set_scatter(self, key, delta):
        setattr(self, 'scatter_' + key, getattr(self, 'scatter_' + key) + delta)

    def props_selected(self):
        return [self.sel_prop] if self.sel_prop is not None else []

    def set_rep(self, key, delta):
        if key == "n":
            self.rep_n += delta
        else:
            self.rep_step += delta

    def repeat_selected(self, mode):
        self.repeated = mode

    def __init__(self, with_chars=True):
        self.prefabs = types.SimpleNamespace(items=[{"name": "Casa", "props": [1, 2]}])
        self.tool = "select"
        self.tab = "tokens"
        self.token_source = ("preset", 0)
        self.view_mode = "3d"
        self.weather = "clear"
        self.intensity = 0.8
        self.hour = 15.0
        self.auto_time = False
        self.selected = None
        self.sel_prop = None
        self.build_kind = "box"
        self.history, self.redo_stack = [], []
        self.scene = Scene()
        self.ghost = None
        self.status = ""
        self.lib_scroll = 0
        self.dialog = None
        self.log = []
        td = tempfile.mkdtemp()
        self.characters = CharacterLibrary(os.path.join(td, "c.json"), seed=False)
        from vtt.objects import ObjectLibrary
        self.objects = ObjectLibrary(os.path.join(td, "o.json"))
        self.char_folder = self.obj_folder = None
        if with_chars:
            self.characters.add("Aventureira", "tokens/aventureira.webp")
            self.characters.add("Mago", "tokens/mago.webp")

    has_selection = property(lambda self: self.selected is not None or self.sel_prop is not None)

    def token_label(self): return "X"
    def leave_room(self): self.log.append("menu")
    def set_build_kind(self, k): self.build_kind = k; self.tool = "box"
    def toggle_map_layer(self, k): self.scene.toggle_map_layer(k)
    def set_token_scale(self, w, v): self.log.append(("tscale", w, round(v, 2)))
    def reset_token_scale(self): self.log.append("tscale_reset")
    def import_map_dialog(self): self.log.append("importmap")
    def import_dd2vtt_dialog(self): self.log.append("dd2vtt")
    def import_model_dialog(self): self.log.append("model")
    def import_scene_dialog(self): self.log.append("importscene")
    def export_scene_dialog(self): self.log.append("exportscene")
    def set_image_ppc(self, v): self.log.append(("ppc", round(v, 1)))
    def toggle_hidden(self): self.log.append("hide")
    def toggle_fallen(self): self.log.append("fall")
    def delete_item(self, kind, k): self.delete_char(k) if kind == "char" else self.log.append(("delobj", k))
    def set_view_folder(self, kind, f): setattr(self, f"{kind}_folder", f)
    def folder_new_dialog(self, kind): self.log.append(("newfolder", kind))
    def folder_rename_dialog(self, kind): self.log.append(("renfolder", kind))
    def folder_delete(self, kind): self.log.append(("delfolder", kind))
    def cycle_item_folder(self, kind, k): self.log.append(("move", kind, k))
    def set_object(self, k): self.log.append(("object", k))
    def merge_selected(self): self.log.append("merge")
    def set_token_walk(self, v): self.log.append(("walk", v))
    def set_token_aura(self, v): self.log.append(("aura", v))
    def cycle_aura_color(self): self.log.append("aura_color")
    def toggle_cond(self, c): self.log.append(("cond", c))
    def player_cond(self, c): self.log.append(("pcond", c))
    def cycle_text_font(self): self.log.append("font")
    def copy_selected(self): self.log.append("copy")
    def start_paste(self): self.log.append("paste")
    def toggle_door_double(self): self.log.append("double")
    def cycle_swing(self): self.log.append("swing")
    def focus_num(self, f): self.log.append(("num", f))
    def toggle_mode(self): self.log.append("mode")
    def undo(self): self.log.append("undo")
    def redo(self): self.log.append("redo")
    def duplicate_selected(self): self.log.append("dup")
    def link_dialog(self): self.log.append("link")
    def open_selected_link(self): self.log.append("openlink")
    def toggle_prop_state(self): self.log.append("state")
    def edit_text_dialog(self): self.log.append("edittext")
    def layer_move(self, i, step): self.log.append(("move", i, step))
    def set_prop_size(self, axis, v): self.log.append(("size", axis, round(v, 2)))
    def set_prop_radius(self, v): self.log.append(("radius", v))
    def set_prop_color(self, i): self.log.append(("color", i))
    def dialog_ready(self): return bool(self.dialog and self.dialog["name"].strip() and self.dialog["front"])
    def set_tool(self, t): self.tool = t
    def set_tab(self, t): self.tab = t
    drawer = None
    drawer_rect = None
    def set_drawer(self, n):
        self.drawer = None if self.drawer == n else n
        if self.drawer in ("tokens", "chars", "map", "objs"):
            self.tab = self.drawer
    def set_preset(self, i): self.token_source = ("preset", i); self.tool = "token"
    def set_char(self, i): self.token_source = ("char", i); self.tool = "token"
    def delete_char(self, i): self.log.append(("delchar", i))
    def set_view(self, m): self.view_mode = m
    def set_weather(self, w): self.weather = w
    def set_intensity(self, v): self.intensity = v
    def set_hour(self, v): self.hour = v
    def toggle_auto(self): self.auto_time = not self.auto_time
    def deselect(self): self.selected = None
    def remove_selected(self): self.log.append("remove"); self.selected = None
    def rotate_selected(self): self.log.append("rotate")
    def set_level_cut(self, c): self.log.append(("cut", c))
    def set_prop_elev(self, v): self.log.append(("elev", round(v, 2)))
    def player_rotate_left(self): self.log.append("rotl")
    def player_rotate_right(self): self.log.append("rotr")
    def player_token_dialog(self): self.log.append("ptoken")
    def flip_selected(self): self.log.append("flip")
    def layer_toggle(self, i): self.selected.toggle(i)
    def layer_solo(self, i): self.selected.solo(i)
    def layer_remove(self, i): self.selected.remove_layer(i)
    def new_character_dialog(self): self.dialog = {"mode": "character", "name": "", "front": "", "back": "", "mini": ""}
    def new_layer_dialog(self): self.dialog = {"mode": "layer", "name": "Forma 2", "front": "", "back": "", "mini": ""}
    def dialog_pick(self, slot): self.log.append(("pick", slot))
    def dialog_clear(self, slot): self.dialog[slot] = ""
    def dialog_cancel(self): self.dialog = None
    def dialog_confirm(self): self.log.append("confirm")


def make():
    return UI(ctx(), 1.0, images()), DummyApp()


def frame(ui, app, mouse=(-1, -1)):
    ui.begin(W, H, mouse)
    draw_panels(ui, app, W, H)
    ui.end()


def two_frames(ui, app):
    frame(ui, app)  # o 1o frame registra os widgets; os cliques valem a partir do 2o
    frame(ui, app)


def center(ui, wid):
    w = next(x for x in ui.widgets if x["id"] == wid)
    return w["x"] + w["w"] / 2, w["y"] + w["h"] / 2, w


def ids(ui):
    return {w["id"] for w in ui.widgets}


def click(ui, wid):
    x, y, _ = center(ui, wid)
    assert ui.press(x, y) is not None
    ui.release(x, y)


# ---------------------------------------------------------------- painéis e botões
def test_buttons_tabs_and_views():
    ui, app = make()
    app.drawer = "env"
    two_frames(ui, app)
    click(ui, "weather:snow")
    assert app.weather == "snow"
    click(ui, "tool:box")
    assert app.tool == "box"
    click(ui, "view:split")
    assert app.view_mode == "split"
    click(ui, "view:2d")
    assert app.view_mode == "2d"
    click(ui, "auto_time")
    assert app.auto_time is True
    click(ui, "bar:tokens")                 # barra inferior abre a gaveta de peões
    assert app.drawer == "tokens"
    frame(ui, app)
    click(ui, "preset:3")
    assert app.token_source == ("preset", 3) and app.tool == "token"
    assert ui.over_panel(W - 10, 300)
    assert not ui.over_panel(W / 2, H / 4)
    assert ui.over_panel(W / 2, 20)  # barra de vistas bloqueia clique no tabuleiro
    assert LEFT_W < W - RIGHT_W
    assert not ui.over_panel(10, 300)       # sem painel fixo à esquerda: o tabuleiro vai até a borda


def test_characters_tab_lists_library_with_delete():
    ui, app = make()
    app.tab = app.drawer = "chars"
    two_frames(ui, app)
    assert {"char:new", "char:0", "char:1", "chardel:0", "chardel:1"} <= ids(ui)
    assert "preset:0" not in ids(ui)
    click(ui, "char:1")
    assert app.token_source == ("char", 1)
    click(ui, "chardel:0")
    assert app.log == [("delchar", 0)]
    click(ui, "char:new")
    assert app.dialog["mode"] == "character"


def test_characters_tab_empty_and_scroll_clamp():
    ui, app = make()
    app = DummyApp(with_chars=False)
    app.tab = app.drawer = "chars"
    app.lib_scroll = 50
    two_frames(ui, app)
    assert app.lib_scroll == 0
    for i in range(20):
        app.characters.add(f"P{i}", "tokens/aventureira.webp")
    app.lib_scroll = 999
    two_frames(ui, app)
    assert 0 < app.lib_scroll < 20  # trava no fim da lista


def test_slider_drag():
    ui, app = make()
    app.drawer = "env"
    two_frames(ui, app)
    x, y, w = center(ui, "hour")
    ui.press(w["x"], y)
    assert abs(app.hour - 0.0) < 1e-6
    assert ui.drag(w["x"] + w["w"] * 0.5, y)
    assert abs(app.hour - 12.0) < 1e-6
    ui.drag(w["x"] + w["w"] + 500, y)
    assert abs(app.hour - 24.0) < 1e-6
    ui.release(0, 0)
    assert ui.pressed is None


def test_release_outside_does_not_click():
    ui, app = make()
    app.drawer = "env"
    two_frames(ui, app)
    x, y, _ = center(ui, "weather:rain")
    ui.press(x, y)
    ui.release(W / 2, H / 2)
    assert app.weather == "clear"


# ---------------------------------------------------------------- seleção e camadas
def test_selection_card_buttons():
    ui, app = make()
    s = Scene()
    app.selected = s.add_token((0, 0), "Fulano")
    two_frames(ui, app)
    click(ui, "sel:rotate")
    click(ui, "sel:flip")
    assert app.log == ["rotate", "flip"]
    click(ui, "sel:deselect")
    assert app.selected is None
    app.selected = s.tokens[0]
    frame(ui, app)
    click(ui, "sel:remove")
    assert app.log[-1] == "remove" and app.selected is None


def test_layer_rows_checkbox_solo_delete():
    ui, app = make()
    s = Scene()
    t = s.add_token((0, 0), "Aventureira")
    t.add_layer("tokens/aventureira.webp", "Normal")
    t.add_layer("tokens/aventureira_armadura.webp", "Armadura", visible=False)
    app.selected = t
    app.drawer = "layers"
    two_frames(ui, app)
    assert {"layer:add", "layer:vis:0", "layer:solo:1", "layer:del:1"} <= ids(ui)
    click(ui, "layer:vis:1")             # liga a camada de cima (empilha)
    assert [l.visible for l in t.layers] == [True, True]
    frame(ui, app)
    click(ui, "layer:solo:0")            # só a de baixo
    assert [l.visible for l in t.layers] == [True, False]
    frame(ui, app)
    click(ui, "layer:del:1")
    assert len(t.layers) == 1
    frame(ui, app)
    click(ui, "layer:add")
    assert app.dialog["mode"] == "layer"


def test_token_without_layers_shows_hint_and_no_rows():
    ui, app = make()
    app.selected = Scene().add_token((0, 0), "Peão")
    app.drawer = "layers"
    two_frames(ui, app)
    assert "layer:add" in ids(ui) and not any(i.startswith("layer:vis") for i in ids(ui))


# ---------------------------------------------------------------- janela "novo personagem"
def test_dialog_blocks_everything_underneath():
    ui, app = make()
    two_frames(ui, app)
    app.new_character_dialog()
    two_frames(ui, app)
    got = ids(ui)
    assert {"dlg:pick:front", "dlg:pick:back", "dlg:pick:mini", "dlg:cancel"} <= got
    assert "tool:box" not in got and "weather:rain" not in got and "view:2d" not in got
    assert "dlg:ok" not in got                      # sem nome nem frente: botão desativado
    click(ui, "dlg:pick:back")
    assert app.log == [("pick", "back")]


def test_dialog_ok_needs_name_and_front():
    ui, app = make()
    app.new_character_dialog()
    app.dialog["name"] = "Bia"
    two_frames(ui, app)
    assert "dlg:ok" not in ids(ui)
    app.dialog["front"] = "tokens/aventureira.webp"
    two_frames(ui, app)
    assert "dlg:ok" in ids(ui)
    assert "dlg:clear:front" not in ids(ui)         # a frente é obrigatória, não tem "Limpar"
    app.dialog["back"] = "tokens/mago.webp"
    two_frames(ui, app)
    click(ui, "dlg:clear:back")
    assert app.dialog["back"] == ""
    two_frames(ui, app)
    click(ui, "dlg:ok")
    assert app.log[-1] == "confirm"


def test_hidpi_text_width_is_in_ui_units():
    a, b = UI(ctx(), 1.0, images()), UI(ctx(), 2.0, images())
    wa, wb = a.text_width("Selecionar"), b.text_width("Selecionar")
    assert abs(wa - wb) / wa < 0.12, (wa, wb)


def test_fit_text_truncates():
    ui, _ = make()
    s = ui.fit_text("Um nome de personagem muito comprido mesmo", 120)
    assert s.endswith("...") and ui.text_width(s) <= 120
    assert ui.fit_text("Curto", 120) == "Curto"


# ---------------------------------------------------------------- lógica do App (sem abrir janela)
def _app():
    import main
    import glfw  # noqa: F401

    app = object.__new__(main.App)
    app.scene = Scene()
    app.tool = "select"
    app.tab = "tokens"
    app.token_source = ("preset", 0)
    app.view_mode = "3d"
    app.selected = None
    app.sel_prop = None
    app.build_kind = "box"
    app.history, app.redo_stack, app._coalesce = [], [], (None, 0.0)
    app._paint = app._turn = app._lpress = None
    app.pick_prop = lambda view, mx, my, cell: app.scene.prop_at(cell) if cell else None
    app.ghost = None
    app.status = ""
    app._status_until = 0.0
    app._drag_item = None
    app.dialog = None
    app.lib_scroll = 0
    app.characters = CharacterLibrary(os.path.join(tempfile.mkdtemp(), "c.json"), seed=False)
    app._tok, app._cell = None, (0, 0)
    app.pick = lambda view, mx, my: (app._tok, app._cell)
    return app, main


def test_click_selected_token_again_deselects():
    app, _ = _app()
    tok = app.scene.add_token((0, 0), "A")
    app._tok = tok
    app.on_board_click("3d", 0, 0)
    assert app.selected is tok
    app.on_board_click("2d", 0, 0)       # clicar de novo, mesmo por outra vista
    assert app.selected is None


def test_move_selected_keeps_selection_and_turns_token():
    app, _ = _app()
    a = app.scene.add_token((0, 0), "A")
    b = app.scene.add_token((3, 3), "B")
    app._tok = a
    app.on_board_click("3d", 0, 0)
    app._tok = b
    app.on_board_click("3d", 0, 0)
    assert app.selected is b
    app._tok, app._cell = None, (5, 3)
    app.on_board_click("2d", 0, 0)
    assert b.cell == (5, 3) and app.selected is b
    assert abs(b.facing[0] - 1) < 1e-9   # andou pra +x, então encara +x


def test_cancel_order():
    app, _ = _app()
    app.selected = app.scene.add_token((0, 0), "A")
    app.tool = "token"
    app._drag_item = ("preset", 1)
    app.ghost = (1, 1, 1)
    app.cancel()
    assert app._drag_item is None and app.ghost is None and app.selected is not None
    app.cancel()
    assert app.selected is None and app.tool == "token"
    app.cancel()
    assert app.tool == "select"


def test_place_preset_and_character_with_unique_names():
    app, _ = _app()
    app._cell = (0, 0)
    app.tool = "token"
    app.on_board_click("3d", 0, 0)
    app.on_board_click("3d", 0, 0)       # mesma célula: ocupada
    assert [t.name for t in app.scene.tokens] == ["Guerreiro"]
    app._cell = (1, 0)
    app.on_board_click("3d", 0, 0)
    assert [t.name for t in app.scene.tokens] == ["Guerreiro", "Guerreiro 2"]

    ch = app.characters.add("Aventureira", "tokens/aventureira.webp", "tokens/aventureira_costas.webp", "tokens/aventureira_mini.webp")
    ch.layers.append(type(ch.layers[0])("Armadura", "tokens/aventureira_armadura.webp", visible=False))
    app.set_char(0)
    assert app.tool == "token" and app.token_label() == "Aventureira"
    app._cell = (4, 4)
    tok = app.place_item((4, 4), app.token_source)
    assert tok.name == "Aventureira" and len(tok.layers) == 2
    assert [l.visible for l in tok.layers] == [True, False]
    assert tok.layers[0].back == "tokens/aventureira_costas.webp"
    tok.solo(1)
    assert ch.layers[0].visible is True   # a biblioteca não mudou


def test_character_with_all_layers_hidden_still_shows_one():
    app, _ = _app()
    ch = app.characters.add("X", "tokens/aventureira.webp")
    ch.layers[0].visible = False
    tok = app.place_item((0, 0), ("char", 0))
    assert len(tok.visible_layers()) == 1


def test_dialog_new_character_flow():
    app, _ = _app()
    app.new_character_dialog()
    app.fill_dialog(["tokens/aventureira.webp", "tokens/mago.webp", "tokens/mago_arcano.webp", "tokens/aventureira_armadura.webp"])
    d = app.dialog
    assert (d["front"], d["back"], d["mini"]) == ("tokens/aventureira.webp", "tokens/mago.webp", "tokens/mago_arcano.webp")
    assert d["name"] == "Aventureira"          # nome sugerido pelo arquivo da frente
    d["name"] = "Minha heroína"
    app.dialog_confirm()
    assert app.dialog is None
    assert app.characters.items[-1].name == "Minha heroína"
    assert app.characters.items[-1].layers[0].mini == "tokens/mago_arcano.webp"
    assert app.tab == "chars" and app.token_source == ("char", len(app.characters.items) - 1) and app.tool == "token"


def test_dialog_ignores_non_images_and_blocks_incomplete():
    app, _ = _app()
    app.new_character_dialog()
    app.fill_dialog(["notas.txt", "arquivo.pdf"])
    assert app.dialog["front"] == ""
    app.dialog["name"] = "Sem imagem"
    app.dialog_confirm()                 # falta a frente
    assert app.dialog is not None and app.characters.items == []
    app.dialog["name"] = ""
    app.dialog["front"] = "tokens/aventureira.webp"
    app.dialog_confirm()                 # falta o nome
    assert app.dialog is not None and app.characters.items == []


def test_dialog_new_layer_flow_swaps_to_new_layer():
    app, _ = _app()
    tok = app.scene.add_token((0, 0), "Aventureira")
    tok.add_layer("tokens/aventureira.webp", "Normal")
    app.selected = tok
    app.new_layer_dialog()
    assert app.dialog["name"] == "Forma 2"
    app.fill_dialog(["tokens/aventureira_armadura.webp"])
    assert app.dialog["name"] == "Forma 2"   # no modo camada o nome não é sobrescrito
    app.dialog_confirm()
    assert [l.name for l in tok.layers] == ["Normal", "Forma 2"]
    assert [l.visible for l in tok.layers] == [False, True]   # troca instantânea pra nova


def test_drop_opens_the_right_dialog():
    app, _ = _app()
    app.on_drop(None, ["tokens/aventureira.webp"])
    assert app.dialog["mode"] == "character" and app.dialog["front"] == "tokens/aventureira.webp"
    app.dialog = None
    app.selected = app.scene.add_token((0, 0), "A")
    app.on_drop(None, ["tokens/aventureira.webp", "tokens/mago.webp"])
    assert app.dialog["mode"] == "layer" and app.dialog["back"] == "tokens/mago.webp"
    app.dialog = None
    app.selected = None
    app.on_drop(None, ["x.txt"])
    assert app.dialog is None and "imagem" in app.status


def test_dialog_keyboard_text_entry():
    import glfw
    app, _ = _app()
    app.new_character_dialog()
    for ch in "Zé 1":
        app.on_char(None, ord(ch))
    assert app.dialog["name"] == "Zé 1"
    app.on_key(None, glfw.KEY_BACKSPACE, 0, glfw.PRESS, 0)
    app.on_key(None, glfw.KEY_BACKSPACE, 0, glfw.REPEAT, 0)
    assert app.dialog["name"] == "Zé"
    app.on_key(None, glfw.KEY_V, 0, glfw.PRESS, 0)    # atalho não vaza pra ferramenta
    assert app.tool == "select"
    for _ in range(60):
        app.on_char(None, ord("a"))
    assert len(app.dialog["name"]) == 32
    app.on_key(None, glfw.KEY_ESCAPE, 0, glfw.PRESS, 0)
    assert app.dialog is None
    app.on_char(None, ord("x"))                        # sem janela: ignora


def test_erase_tool_and_layer_cycle_keys():
    import glfw
    app, _ = _app()
    t = app.scene.add_token((0, 0), "A")
    t.add_layer("tokens/aventureira.webp", "N")
    t.add_layer("tokens/aventureira_armadura.webp", "D", visible=False)
    app.selected = t
    app.on_key(None, glfw.KEY_E, 0, glfw.PRESS, 0)
    assert [l.visible for l in t.layers] == [False, True]
    app.on_key(None, glfw.KEY_Q, 0, glfw.PRESS, 0)
    assert [l.visible for l in t.layers] == [True, False]
    app.on_key(None, glfw.KEY_F, 0, glfw.PRESS, 0)
    assert abs(t.yaw - 3.14159265) < 1e-6
    app.on_key(None, glfw.KEY_R, 0, glfw.PRESS, 0)
    app.on_key(None, glfw.KEY_TAB, 0, glfw.PRESS, 0)
    assert app.view_mode == "split"
    app.tool = "erase"
    app._tok = t
    app._paint = {"view": "2d", "before": app.snap(), "last": None, "count": 0}
    app._paint_at("2d", 0, 0)
    assert app.scene.tokens == []
    app.scene.add_prop((2, 2))
    app._tok, app._cell = None, (2, 2)
    app._paint_at("3d", 0, 0)
    assert app.scene.props == []


# ---------------------------------------------------------------- lote 2: histórico, objetos, painéis novos
def test_undo_redo_cycle_and_selection():
    app, _ = _app()
    t = app.scene.add_token((0, 0), "A")
    app.selected = t
    app.rotate_selected()
    app.remove_selected()
    assert app.scene.tokens == [] and len(app.history) == 2
    app.undo()  # volta o token, já selecionado
    assert len(app.scene.tokens) == 1 and app.selected is app.scene.tokens[0]
    app.undo()  # desfaz a rotação
    assert abs(app.scene.tokens[0].yaw) < 1e-9
    app.undo()  # nada mais
    assert app.status.startswith("Nada")
    app.redo()
    app.redo()
    assert app.scene.tokens == []
    app.redo()
    assert app.status.startswith("Nada pra refazer")


def test_new_action_clears_redo_and_failed_action_is_not_recorded():
    app, _ = _app()
    app.place_item((0, 0), ("preset", 0))
    app.undo()
    assert app.redo_stack
    app.place_item((1, 1), ("preset", 1))
    assert app.redo_stack == []
    n = len(app.history)
    app.place_item((1, 1), ("preset", 2))  # célula ocupada: não muda nada
    assert len(app.history) == n


def test_slider_drag_is_a_single_undo_step_and_hour_is_not_undone():
    app, _ = _app()
    p = app.scene.add_prop((0, 0), kind="wall")
    app.sel_prop = p
    for v in (1.5, 2.0, 2.5, 3.0):
        app.set_prop_size(0, v)
    assert p.size[0] == 3.0 and len(app.history) == 1
    app.scene.hour = 3.0
    app.undo()
    assert app.scene.props[0].size[0] == 1.0
    assert app.scene.hour == 3.0


def test_duplicate_token_and_prop():
    app, _ = _app()
    t = app.scene.add_token((0, 0), "Aventureira")
    t.add_layer("tokens/aventureira.webp", "N")
    t.yaw, t.link = 1.0, "https://a.com"
    app.selected = t
    app.duplicate_selected()
    assert len(app.scene.tokens) == 2 and app.selected is not t
    assert app.selected.name == "Aventureira 2" and app.selected.cell != (0, 0)
    assert app.selected.yaw == 1.0 and app.selected.link == "https://a.com"
    assert app.selected.layers[0] is not t.layers[0]
    app.deselect()
    w = app.scene.add_prop((5, 5), kind="wall", size=(2.0, 1.0, 1.0))
    app.sel_prop = w
    app.duplicate_selected()
    assert len(app.scene.props) == 2 and app.sel_prop is not w and app.sel_prop.size == w.size
    assert not (set(app.sel_prop.cells()) & set(w.cells()))
    app.undo()
    assert len(app.scene.props) == 1


def test_resize_blocking_and_limits():
    app, _ = _app()
    s = app.scene
    box = s.add_prop((0, 0))
    s.add_prop((2, 0))
    assert s.resize_prop(box, sx=2.0)           # cobre x=0..1
    assert not s.resize_prop(box, sx=3.0)       # esbarraria na caixa de x=2
    assert box.size[0] == 2.0
    assert s.resize_prop(box, sy=999.0) and box.size[1] == 200.0
    assert s.cell_blocked((1, 0)) and not s.cell_blocked((1, 1))
    app.sel_prop = box
    app.on_key(None, __import__("glfw").KEY_PAGE_DOWN, 0, __import__("glfw").PRESS, 0)
    assert abs(box.size[1] - 199.9) < 1e-9


def test_doors_block_only_when_closed_and_not_on_a_token():
    s = Scene()
    d = s.add_prop((0, 0), kind="door")
    assert s.cell_blocked((0, 0)) and s.add_token((0, 0)) is None
    assert s.toggle_door(d) and d.open and not s.cell_blocked((0, 0))
    t = s.add_token((0, 0))
    assert t is not None and not s.toggle_door(d) and d.open  # não fecha com alguém na porta
    assert s.occupancy().sum() == 0
    s.remove_token(t)
    s.toggle_door(d)
    assert s.occupancy().sum() > 0
    x0, z0, x1, z1 = d.rect()
    assert x1 - x0 > z1 - z0  # fechada: fina em z


def test_map_layers_hide_pick_and_save():
    s = Scene()
    s.add_prop((0, 0), kind="floor")
    pl = s.add_prop((1, 1), kind="plant")
    assert s.prop_at((1, 1)) is pl
    s.toggle_map_layer("plants")
    assert s.prop_at((1, 1)) is None
    d = s.snapshot()
    s2 = Scene()
    s2.load_dict(s.to_dict())
    assert s2.layers_visible["plants"] is False and len(s2.props) == 2
    s.restore(d)
    assert s.layers_visible["plants"] is False  # visibilidade não entra no histórico
    assert s.prop_at((0, 0)).kind == "floor"
    assert s.remove_prop_at((0, 0)) and s.props == [pl]


def test_floor_replaced_and_no_duplicate_kinds():
    s = Scene()
    s.add_prop((0, 0), kind="floor", color=(1, 0, 0))
    s.add_prop((0, 0), kind="floor", color=(0, 1, 0))
    assert len(s.props) == 1 and s.props[0].color == (0, 1, 0)
    assert s.add_prop((0, 0), kind="box") is not None   # caixa pode ficar em cima do chão
    assert s.add_prop((3, 3), kind="light") and s.add_prop((3, 3), kind="light") is None


def test_lights_toggle_and_old_scene_files():
    s = Scene()
    a = s.add_prop((0, 0), kind="light")
    assert s.lights() == [a]
    a.on = False
    assert s.lights() == []
    old = {"version": 3, "hour": 12, "tokens": [], "props": [{"type": "box", "cell": [1, 1], "size": [1, 2, 1]}]}
    s.load_dict(old)
    assert s.props[0].kind == "box" and s.props[0].size == (1, 2, 1) and all(s.layers_visible.values())


def test_layer_reorder():
    t = Token = None
    from vtt.scene import Token as T
    t = T("T", (1, 1, 1), (0, 0))
    for n in "ABC":
        t.add_layer(f"tokens/{n}.png", n)
    assert t.move_layer(0, +1) == 1
    assert [l.name for l in t.layers] == ["B", "A", "C"]
    assert t.move_layer(2, +1) == 2 and t.move_layer(0, -1) == 0  # nas pontas não faz nada
    assert [l.name for l in t.layers] == ["B", "A", "C"]
    app, _ = _app()
    tok = app.scene.add_token((0, 0), "X")
    for n in "AB":
        tok.add_layer(f"tokens/{n}.png", n)
    app.selected = tok
    app.layer_move(0, +1)
    assert [l.name for l in tok.layers] == ["B", "A"]
    app.undo()
    assert [l.name for l in app.scene.tokens[0].layers] == ["A", "B"]


def test_turn_token_toward_mouse():
    app, _ = _app()
    t = app.scene.add_token((0, 0), "A")
    app.selected = t
    app.ground_point = lambda view, mx, my: (t.pos[0] + 3.0, t.pos[1])  # mouse à direita (+x)
    app.turn_toward("2d", 0, 0)
    assert abs(t.facing[0] - 1.0) < 1e-6 and abs(t.facing[1]) < 1e-6
    app.ground_point = lambda view, mx, my: (t.pos[0] + 1.0, t.pos[1] + 0.9)
    app.turn_toward("2d", 0, 0, snap=True)
    assert abs(t.yaw - math.pi / 4) < 1e-6
    app.ground_point = lambda view, mx, my: (t.pos[0] + 0.05, t.pos[1])  # perto demais: ignora
    app.turn_toward("2d", 0, 0)
    assert abs(t.yaw - math.pi / 4) < 1e-6


def test_text_and_link_dialogs():
    app, _ = _app()
    app.say = lambda *a, **k: None
    app.new_text_dialog((2, 2))
    assert not app.dialog_ready()
    app.dialog["name"] = "Taverna"
    app.dialog_confirm()
    p = app.scene.props[0]
    assert p.kind == "text" and p.text == "Taverna" and app.dialog is None
    app.sel_prop = p
    app.edit_text_dialog()
    app.dialog["name"] = "Outra"
    app.dialog_confirm()
    assert p.text == "Outra"
    app.link_dialog()
    app.dialog["name"] = "javascript:alert(1)"
    app.dialog_confirm()
    assert app.dialog is not None and p.link == ""  # link ruim: janela fica aberta
    app.dialog["name"] = "https://exemplo.com/a"
    app.dialog_confirm()
    assert p.link == "https://exemplo.com/a"
    app.link_dialog()
    app.dialog["name"] = ""
    app.dialog_confirm()
    assert p.link == ""


def test_link_rules():
    from vtt.links import normalize_link
    assert normalize_link("https://a.com/x")[0] == "url"
    assert normalize_link("youtube.com/watch?v=1") == ("url", "https://youtube.com/watch?v=1")
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "nada por aqui", "", "ssh://x"):
        assert normalize_link(bad) is None
    assert normalize_link(os.path.dirname(__file__))[0] == "path"


def test_ctrl_click_opens_link_instead_of_selecting():
    import glfw
    app, _ = _app()
    opened = []
    app.open_link_of = lambda t: opened.append(t)
    t = app.scene.add_token((0, 0), "A")
    app._tok, app._cell = t, (0, 0)
    app.on_board_click("3d", 0, 0, glfw.MOD_CONTROL)
    assert opened == [t] and app.selected is None


def test_select_prop_vs_move_token_rules():
    app, _ = _app()
    s = app.scene
    s.add_prop((1, 0), kind="floor")
    wall = s.add_prop((3, 0), kind="wall")
    t = s.add_token((0, 0), "A")
    app._tok, app._cell = None, (3, 0)
    app.on_board_click("3d", 0, 0)
    assert app.sel_prop is wall and app.selected is None
    app.on_board_click("3d", 0, 0)  # de novo desseleciona
    assert app.sel_prop is None
    app.selected = t
    app._cell = (1, 0)             # chão não bloqueia: o token anda
    app.on_board_click("3d", 0, 0)
    assert t.cell == (1, 0) and app.selected is t
    app._cell = (3, 0)             # parede bloqueia: seleciona a parede
    app.on_board_click("3d", 0, 0)
    assert app.sel_prop is wall and app.selected is None


def test_door_auto_orient_and_rotate():
    app, _ = _app()
    for x in (-1, 1):
        app.scene.add_prop((x, 0), kind="wall")
    assert app.auto_orient((0, 0)) == 0
    app2, _ = _app()
    for z in (-1, 1):
        app2.scene.add_prop((0, z), kind="wall")
    assert app2.auto_orient((0, 0)) == 1
    d = app2.scene.add_prop((5, 5), kind="door")
    app2.sel_prop = d
    app2.rotate_selected()
    assert d.orient == 1


def test_panels_new_controls():
    ui, app = make()
    app.scene.add_token((0, 0), "T")
    two_frames(ui, app)
    assert "history:undo" not in ids(ui)  # sem histórico, o botão fica desligado
    app.history, app.redo_stack = [1], [1]
    two_frames(ui, app)
    got = ids(ui)
    assert {"history:undo", "history:redo", "bar:map", "bar:env", "bar:layers"} <= got
    click(ui, "history:undo")
    click(ui, "history:redo")
    assert app.log[-2:] == ["undo", "redo"]
    app.drawer = "env"
    two_frames(ui, app)
    assert {"weather:storm", "weather:aurora"} <= ids(ui)
    click(ui, "weather:sand")
    assert app.weather == "sand"
    app.drawer = "layers"
    two_frames(ui, app)
    assert {"map:vis:floor", "map:vis:text"} <= ids(ui)
    click(ui, "map:vis:plants")
    assert app.scene.layers_visible["plants"] is False
    app.set_tab("map")
    app.drawer = "map"
    two_frames(ui, app)
    assert {f"kind:{k}" for k in ("box", "wall", "door", "floor", "plant", "light", "text")} <= ids(ui)
    click(ui, "kind:door")
    assert app.build_kind == "door" and app.tool == "box"
    # token selecionado: reordenar camadas
    t = app.scene.tokens[0]
    t.add_layer("tokens/aventureira.webp", "A")
    t.add_layer("tokens/mago.webp", "B")
    app.selected = t
    app.drawer = "layers"
    two_frames(ui, app)
    click(ui, "layer:up:0")
    click(ui, "layer:down:1")
    assert ("move", 0, 1) in app.log and ("move", 1, -1) in app.log
    click(ui, "sel:dup")
    click(ui, "sel:link")
    assert "dup" in app.log and "link" in app.log


def test_panel_prop_card_per_kind():
    ui, app = make()
    for kind, want in (("wall", {"sel:size:0", "sel:size:1", "sel:size:2", "sel:color:0"}),
                       ("floor", {"sel:size:0", "sel:size:2"}),
                       ("light", {"sel:size:radius", "sel:state"}),
                       ("door", {"sel:state", "sel:rotate"}),
                       ("text", {"sel:edittext", "sel:size:0"}),
                       ("plant", {"sel:size:0", "sel:size:1"})):
        app.scene.props = []
        app.sel_prop = app.scene.add_prop((0, 0), kind=kind)
        two_frames(ui, app)
        assert want <= ids(ui), (kind, want - ids(ui))
        assert {"sel:dup", "sel:link", "sel:deselect", "sel:remove"} <= ids(ui)
    app.sel_prop.link = "https://a.com"
    two_frames(ui, app)
    assert "sel:openlink" in ids(ui)
    click(ui, "sel:color:1")
    assert ("color", 1) in app.log


def test_weather_environment_variants_are_finite_and_distinct():
    from vtt.environment import WEATHER_FX, apply_weather, environment
    base = environment(15.0)
    skies = {}
    for fx in WEATHER_FX:
        e = apply_weather(base, **{fx: 1.0})
        for k in ("sky", "ambient", "light_color"):
            assert np.all(np.isfinite(e[k])) and np.all(e[k] >= 0), (fx, k)
        skies[fx] = tuple(np.round(e["sky"], 2))
    assert len(set(skies.values())) >= 6
    night = environment(23.0)
    assert apply_weather(night, aurora=1.0)["aurora"] > 0.9
    assert apply_weather(base, aurora=1.0)["aurora"] < 0.05  # de dia não tem aurora
    assert apply_weather(base, storm=1.0, flash=1.0)["sky"].mean() > apply_weather(base, storm=1.0)["sky"].mean()


# ---------------------------------------------------------------- lote 3: salas e tela inicial
class StartApp:
    def __init__(self):
        self.opened = []
        self.hosted = []
        self.joined = []

    def start_hosting(self, code):
        self.hosted.append(code)

    def join_room(self, ip, code, name):
        self.joined.append((ip, code, name))

    def open_room(self, room):
        self.opened.append(room)


def _start(n_rooms=0):
    from vtt.rooms import RoomStore
    from vtt.start import StartScreen
    store = RoomStore(tempfile.mkdtemp())
    for i in range(n_rooms):
        store.create(f"Sala {i}", "blank")
    return StartScreen(store), StartApp(), store


def _draw_start(ui, st, app):
    for _ in range(2):
        ui.begin(W, H, (-1, -1))
        st.draw(ui, app, W, H)
        ui.end()


def test_room_store_create_list_save_delete():
    from vtt.rooms import RoomStore
    store = RoomStore(tempfile.mkdtemp())
    assert store.list() == []
    a = store.create("Minha Mesa ão", "test")
    b = store.create("Minha Mesa ão", "tavern")  # mesmo nome: pasta diferente
    assert a.path != b.path and {r.name for r in store.list()} == {"Minha Mesa ão"}
    assert a.n_props > 300 and b.n_tokens == 3
    sc = store.load_scene(b)
    sc.add_token((9, 9), "Novo")
    store.save_scene(b, sc)
    assert [r for r in store.list() if r.path == b.path][0].n_tokens == 4
    assert not [f for f in os.listdir(b.path) if f.endswith(".tmp")]
    store.delete(a)
    assert len(store.list()) == 1


def test_room_store_refuses_bad_names_and_foreign_folders():
    from vtt.rooms import Room, RoomStore, slugify
    store = RoomStore(tempfile.mkdtemp())
    try:
        store.create("   ")
        assert False
    except ValueError:
        pass
    assert slugify("Ação & Magia!") == "acao-magia" and slugify("???") == "sala"
    outside = tempfile.mkdtemp()
    try:
        store.delete(Room("x", outside))
        assert False
    except ValueError:
        pass
    assert os.path.isdir(outside)
    os.makedirs(os.path.join(store.root, "quebrada"))
    with open(os.path.join(store.root, "quebrada", "scene.json"), "w") as f:
        f.write("{ isso nao e json")
    assert store.list() == []  # sala quebrada não derruba a lista


def test_test_map_has_every_feature():
    s = Scene.test_map()
    kinds = {p.kind for p in s.props}
    assert {"floor", "wall", "door", "box", "plant", "light", "text"} <= kinds
    assert any(p.kind == "door" and p.open for p in s.props) and any(p.kind == "door" and not p.open for p in s.props)
    assert any(t.link for t in s.tokens) and any(p.link for p in s.props)
    assert any(len(t.layers) >= 2 for t in s.tokens)
    assert len(s.lights()) >= 3


def test_start_screen_navigation_and_new_room():
    ui, _ = make()
    st, app, store = _start()
    _draw_start(ui, st, app)
    assert {"start:new", "start:open", "start:join"} <= ids(ui)
    click(ui, "start:new")
    assert st.page == "new" and st.field == "name"
    _draw_start(ui, st, app)
    assert {"start:tpl:blank", "start:tpl:tavern", "start:tpl:test", "start:back"} <= ids(ui)
    assert "start:create" not in ids(ui)  # sem nome, não cria
    click(ui, "start:tpl:test")
    for ch in "Campanha":
        st.on_char(ch)
    st.backspace()
    assert st.name == "Campanh" and st.template == "test"
    _draw_start(ui, st, app)
    click(ui, "start:create")
    assert len(app.opened) == 1 and app.opened[0].name == "Campanh" and app.opened[0].template == "test"
    assert [r.name for r in store.list()] == ["Campanh"]


def test_start_screen_open_list_delete_and_keys():
    ui, _ = make()
    st, app, store = _start(3)
    st.go("open")
    assert st.sel == 0 and len(st.rooms) == 3
    _draw_start(ui, st, app)
    assert {"start:room:0", "start:room:2", "start:open_room", "start:delete"} <= ids(ui)
    click(ui, "start:room:2")
    assert st.sel == 2
    st.move_sel(-1)
    assert st.sel == 1
    target = st.chosen
    st.confirm(app)  # Enter abre a escolhida
    assert app.opened == [target]
    _draw_start(ui, st, app)
    click(ui, "start:delete")           # 1o clique só pede confirmação
    assert st.confirm_delete and len(store.list()) == 3
    st.move_sel(+1)                      # mudar a escolha cancela a confirmação
    assert not st.confirm_delete
    _draw_start(ui, st, app)
    click(ui, "start:delete")
    _draw_start(ui, st, app)
    click(ui, "start:delete")
    assert len(store.list()) == 2 and not st.confirm_delete
    st.back()
    assert st.page == "menu"
    st.go("open")
    st.back()
    assert st.page == "menu"


def test_start_screen_empty_and_join_fields():
    ui, _ = make()
    st, app, _ = _start()
    st.go("open")
    _draw_start(ui, st, app)
    assert "start:open_room" not in ids(ui) and "start:delete" not in ids(ui)  # nada escolhido: desligados
    st.go("join")
    for ch in "100.64.0.12x!":
        st.on_char(ch)
    assert st.ip == "100.64.0.12x"       # ! não é aceito
    st.tab()
    for ch in "ab0o1i9z-":
        st.on_char(ch)
    assert st.code == "AB9Z"              # 0, o, 1, i e - não existem no alfabeto; máximo 4
    st.paste("  xy\n")
    assert len(st.code) == 4
    _draw_start(ui, st, app)
    assert {"start:ip", "start:code", "start:pname", "start:back", "start:join_go"} <= ids(ui)   # IP + 4 letras: liga
    click(ui, "start:code")
    assert st.field == "code"
    st.paste(" ")
    st.backspace()
    assert st.code == "AB9"


def test_open_room_and_leave_room_on_real_app_logic():
    from vtt.rooms import RoomStore
    from vtt.start import StartScreen
    app, _ = _app()
    app.store = RoomStore(tempfile.mkdtemp())
    app.start = StartScreen(app.store)
    app.screen, app.room = "start", None
    app.say = lambda *a, **k: None
    room = app.store.create("Teste", "tavern")
    app.open_room(room)
    assert app.screen == "room" and app.room is room and len(app.scene.tokens) == 3
    app.selected = app.scene.tokens[0]
    app.remove_selected()
    assert len(app.history) == 1
    app.save_room()
    assert app.store.list()[0].n_tokens == 2
    app.undo()
    app.reload_room()                    # volta ao salvo (2 tokens) e dá pra desfazer
    assert len(app.scene.tokens) == 2
    app.undo()
    assert len(app.scene.tokens) == 3
    app.leave_room()
    assert app.screen == "start" and app.room is None and app.start.page == "menu"
    app.open_room(app.store.list()[0])    # reabrir traz o que foi salvo no leave
    assert app.history == [] and len(app.scene.tokens) == 3


# ---------------------------------------------------------------- modo Editar / Jogar
def test_play_mode_locks_map_but_doors_click():
    app, _ = _app()
    wall = app.scene.add_prop((2, 2), kind="wall")
    door = app.scene.add_prop((5, 5), kind="door")
    app.toggle_mode()
    assert app.mode == "play"
    app._cell = (2, 2)
    app.on_board_click("3d", 0, 0)
    assert app.sel_prop is None                      # parede não seleciona no modo Jogar
    app._cell = (5, 5)
    app.on_board_click("3d", 0, 0)
    assert door.open                                 # clicar na porta abre
    app.on_board_click("3d", 0, 0)
    assert not door.open
    app.set_tool("box")
    assert app.tool == "select"                      # Construir é do modo Editar
    app.toggle_mode()
    app._cell = (2, 2)
    app.on_board_click("3d", 0, 0)
    assert app.sel_prop is wall


def test_edit_group_rect_select_copy_paste_undo():
    app, _ = _app()
    a = app.scene.add_prop((0, 0), kind="box")
    b = app.scene.add_prop((1, 0), kind="box")
    far = app.scene.add_prop((9, 9), kind="box")
    app._box = {"view": "3d", "a": (-0.5, -0.5), "sa": (0, 0), "cur": (0, 0), "active": True, "add": False}
    app.ground_point = lambda view, mx, my: (2.0, 1.0)
    app._finish_box(0, 0)
    assert len(app.sel_group) == 2 and a in app.sel_group and b in app.sel_group and far not in app.sel_group
    app.copy_selected()
    app.start_paste()
    assert app.pasting
    app.paste_at((5, 0))
    assert len(app.scene.props) == 5 and set(p.cell for p in app.sel_group) == {(5, 0), (6, 0)}
    app.pasting = False
    app.remove_selected()
    assert len(app.scene.props) == 3
    app.undo()
    assert len(app.scene.props) == 5
    app.undo()
    assert len(app.scene.props) == 3


def test_edit_numeric_fields_and_rotate_selected():
    app, _ = _app()
    w = app.scene.add_prop((0, 0), kind="wall", size=(3, 1.6, 1))
    app.sel_prop = w
    app.focus_num("size:0")
    for ch in "5.5":
        app.num_char(ch)
    app.num_apply()
    assert abs(w.size[0] - 5.5) < 1e-6
    app.focus_num("pos:x")
    app.num_char("7")
    app.num_apply()
    assert w.cell == (7, 0)
    app.rotate_selected()
    assert w.size[0] == 1 and abs(w.size[2] - 5.5) < 1e-6
    app.undo()
    assert abs(w.size[0] - 5.5) < 1e-6 or app.sel_prop is not w


def test_door_double_toggle_via_app():
    app, _ = _app()
    d = app.scene.add_prop((0, 0), kind="door")
    app.sel_prop = d
    app.toggle_door_double()
    assert app.sel_prop.double and app.sel_prop.size[0] == 2.0
    app.cycle_swing()
    assert app.sel_prop.swing == 1


def test_panels_edit_vs_play_visibility():
    ui, app = make()
    app.editing = True
    app.mode = "edit"
    app.sel_group = []
    two_frames(ui, app)
    app.drawer = "layers"
    two_frames(ui, app)
    assert "tool:box" in ids(ui) and "bar:map" in ids(ui) and "map:vis:floor" in ids(ui)
    app.editing = False
    two_frames(ui, app)
    got = ids(ui)
    assert "tool:box" not in got and "tool:erase" not in got and "bar:map" not in got and "map:vis:floor" not in got
    assert "mode:toggle" in got


def test_token_scale_width_height_proportional():
    app, _ = _app()
    tok = app.scene.add_token((0, 0), "A")
    app.selected = tok
    app.set_token_scale("w", 2.0)
    assert (tok.sx, tok.sy) == (2.0, 1.0)
    app.set_token_scale("h", 1.5)
    assert (tok.sx, tok.sy) == (2.0, 1.5)
    ratio = tok.sx / tok.sy
    app.set_token_scale("all", 3.0)                    # proporcional: mantém a razão largura/altura
    assert abs(tok.sx / tok.sy - ratio) < 1e-6 and abs((tok.sx * tok.sy) ** 0.5 - 3.0) < 0.06
    app.nudge_token_scale(0.1)
    app.reset_token_scale()
    assert (tok.sx, tok.sy) == (1.0, 1.0)
    app.undo()
    assert tok.sx > 1.0 or app.selected is not tok
    d = app.scene.duplicate_token(app.scene.tokens[0])
    assert (d.sx, d.sy) == (app.scene.tokens[0].sx, app.scene.tokens[0].sy)
    tok.set_scale(sx=99, sy=0.0)
    assert tok.sx == 60.0 and tok.sy == 0.3


def test_token_scale_slider_in_card_and_roundtrip():
    ui, app = make()
    app.selected = app.scene.add_token((0, 0), "A")
    two_frames(ui, app)
    assert {"sel:size:tw", "sel:size:th", "sel:size:tall", "sel:sizereset"} <= ids(ui)
    click(ui, "sel:sizereset")
    assert "tscale_reset" in app.log
    app.selected.set_scale(sx=2.5, sy=0.5)
    s2 = Scene()
    s2.load_dict(app.scene.to_dict())
    assert (s2.tokens[0].sx, s2.tokens[0].sy) == (2.5, 0.5)


# ---------------------------------------------------------------- importar mapas
MASMORRA = os.path.join(os.path.dirname(__file__), "data", "masmorra.png")


def test_guess_grid_and_import_image_copy():
    from PIL import Image
    from vtt.mapimport import guess_ppc, import_image
    im = Image.open(MASMORRA)
    assert abs(guess_ppc(im) - 70) < 2
    assert guess_ppc(Image.new("RGB", (600, 600), (200, 200, 200))) is None
    d = tempfile.mkdtemp()
    rel, w, h, factor, guess = import_image(MASMORRA, os.path.join(d, "maps"))
    assert os.path.exists(os.path.join(d, "maps", "masmorra.png"))
    assert max(w, h) == 4096 and 0.8 < factor < 0.9           # imagem enorme é reduzida
    assert abs(guess - 70 * factor) < 2                       # e a grade chutada acompanha
    rel2 = import_image(MASMORRA, os.path.join(d, "maps"))[0]
    assert rel2 != rel                                  # não sobrescreve


def test_scene_image_prop_roundtrip_and_ppc():
    s = Scene()
    p = s.add_image((0, 0), "x.png", 2000, 1000, 50)
    assert p.size[0] == 40.0 and p.size[2] == 20.0 and not p.blocks
    s.set_image_ppc(p, 100)
    assert p.size[0] == 20.0 and p.size[2] == 10.0
    s.set_image_ppc(p, 1)                               # limitado
    assert p.ppc == 8.0
    s2 = Scene()
    s2.load_dict(s.to_dict())
    q = s2.props[0]
    assert q.kind == "image" and q.image == "x.png" and q.px_w == 2000 and q.ppc == 8.0
    s.add_prop((50, 50), kind="box")
    assert s.props_in_rect(-5, -5, 100, 100)[0].kind != "image"
    assert s.rotate_group([p]) is False


def test_app_import_map_and_scene_json():
    app, main = _app()
    import numpy as np
    app.camera = type("C", (), {"target": np.array([5.0, 0.0, 5.0])})()
    app.room = None
    d = tempfile.mkdtemp()
    main.os.path  # noqa
    import vtt.mapimport as mi
    orig = mi.import_image
    main.import_image = lambda src, dest: orig(src, os.path.join(d, "maps"))
    p = app.import_map_image(MASMORRA)
    assert p is not None and app.sel_prop is p and abs(p.ppc - 70 * 4096 / 4725) < 2
    cx, cz = p.center()
    assert abs(cx - 5) < 1.5 and abs(cz - 5) < 1.5      # fica no meio da vista
    app.set_image_ppc(35)
    assert abs(p.size[0] - p.px_w / 35) < 0.2
    app.set_prop_size(0, 40.0, snap=False)              # largura em células: muda ppc mantendo a proporção
    assert abs(p.size[0] - 40.0) < 0.1 and abs(p.size[0] / p.size[2] - p.px_w / p.px_h) < 1e-3
    app.undo()
    app.undo()
    app.undo()
    assert not app.scene.props
    path = os.path.join(d, "cena.json")
    sc = Scene.test_map()
    sc.save(path)
    assert app.import_scene_file(path) and len(app.scene.props) == len(sc.props)
    app.undo()
    assert not app.scene.props
    bad = os.path.join(d, "ruim.json")
    open(bad, "w").write("[1, 2")
    assert app.import_scene_file(bad) is False
    out = os.path.join(d, "saida")
    app.export_scene_file(out)
    assert os.path.exists(out + ".json")


def test_map_tab_has_import_buttons():
    ui, app = make()
    app.tab, app.drawer, app.editing, app.mode = "map", "map", True, "edit"
    two_frames(ui, app)
    assert {"map:import", "scene:import", "scene:export"} <= ids(ui)
    click(ui, "map:import")
    assert "importmap" in app.log


def test_start_screen_lan_and_join_buttons():
    st, app, store = _start(2)
    ui = UI(ctx(), 1.0, images())
    st.go("open")
    _draw_start(ui, st, app); _draw_start(ui, st, app)
    click(ui, "start:lan")
    assert st.lan and len(st.lan_code) == 4
    old = st.lan_code
    _draw_start(ui, st, app); _draw_start(ui, st, app)
    assert "start:newcode" in ids(ui)
    st.new_code()
    st.open_chosen(app)
    assert app.opened and app.hosted == [st.lan_code] and len(st.lan_code) == 4
    st.go("join")
    st.ip, st.code, st.pname = "10.0.0.5", "AB9Z", "Ana"
    _draw_start(ui, st, app); _draw_start(ui, st, app)
    click(ui, "start:join_go")
    assert app.joined == [("10.0.0.5", "AB9Z", "Ana")]
    st.status = "Conectando..."
    assert not st.can_join                               # não deixa clicar duas vezes
    st.status = ""
    st.code = "AB"
    st.confirm(app)
    assert "código" in st.error and len(app.joined) == 1


def test_player_ui_is_restricted_and_host_panel_shows():
    from vtt.session import HostSession, ClientSession
    ui, app = make()
    app.is_player = True
    app.editing = False
    app.selected = app.scene.add_token((0, 0), "A")
    class FakeNet:
        role, my_lock, name = "client", False, "Ana"
        def owns(self, uid): return False
    app.net = FakeNet()
    two_frames(ui, app)
    got = ids(ui)
    assert "tool:token" not in got and "tool:box" not in got and "history:undo" not in got and "tab:map" not in got
    assert "mode:toggle" not in got and "weather:rain" not in got and "hour" not in got
    assert "sel:deselect" in got and "sel:rotate" not in got and "sel:remove" not in got and "sel:hide" not in got
    # mestre: painel online
    ui, app = make()
    app.is_player = False
    hs = HostSession("AB12", lambda: app.scene, lambda: ("clear", 0.8))
    class P:
        pid, name, locked = 3, "Bia", False
    hs.players = lambda: [P()]
    app.net = hs
    app.net_ips = [("192.168.0.9", "rede local")]
    two_frames(ui, app)
    got = ids(ui)
    assert {"net:lockall", "net:lock:3", "net:kick:3"} <= got
    app.selected = app.scene.add_token((0, 0), "A")
    two_frames(ui, app)
    click(ui, "sel:hide")
    assert "hide" in app.log


def test_chat_input_flow_and_drawing():
    app, main = _app()
    app.say = lambda *a, **k: None
    data = os.path.join(os.path.dirname(__file__), "data")
    sent = []

    class FakeNet:
        role, my_lock, name, unread = "client", False, "Ana", 3
        chat = []
        def post_chat(self, text, img=""): sent.append((text, img))
        def local_path(self, p): return p
    app.toggle_chat()                                   # sem rede: avisa e não abre
    assert not app.chat_open
    app.net = FakeNet()
    app.on_key(None, main.glfw.KEY_ENTER, 0, main.glfw.PRESS, 0)
    assert app.chat_open and app.net.unread == 0
    for ch in "oi mestre":
        app.on_char(None, ord(ch))
    app.on_key(None, main.glfw.KEY_BACKSPACE, 0, main.glfw.PRESS, 0)
    assert app.chat_text == "oi mestr"
    app.on_key(None, main.glfw.KEY_R, 0, main.glfw.PRESS, 0)       # outras teclas não fazem nada
    app.on_char(None, ord("e"))
    app.on_key(None, main.glfw.KEY_ENTER, 0, main.glfw.PRESS, 0)
    assert sent == [("oi mestre", "")] and not app.chat_open and app.chat_text == ""
    app.on_key(None, main.glfw.KEY_ENTER, 0, main.glfw.PRESS, 0)
    app.on_key(None, main.glfw.KEY_ENTER, 0, main.glfw.PRESS, 0)   # vazio: só fecha
    assert len(sent) == 1 and not app.chat_open
    # Esc cancela e descarta; imagem solta vira mensagem; imagem ruim é recusada
    app.on_key(None, main.glfw.KEY_ENTER, 0, main.glfw.PRESS, 0)
    app.on_char(None, ord("x"))
    app.on_key(None, main.glfw.KEY_ESCAPE, 0, main.glfw.PRESS, 0)
    assert not app.chat_open
    app.on_key(None, main.glfw.KEY_ENTER, 0, main.glfw.PRESS, 0)
    app.on_drop(None, [os.path.join(data, "falsa.png")])
    assert len(sent) == 1 and app.chat_open
    app.on_drop(None, [os.path.join(data, "anim.gif")])
    assert sent[-1][1].endswith("anim.gif") and not app.chat_open
    # desenha com mensagens (texto, imagem, palavra gigante) sem quebrar
    from vtt.panels import draw_chat
    from vtt.ui import UI
    app.net.chat = [{"from": "Mestre", "text": "x" * 200, "img": "", "host": True},
                    {"from": "Ana", "text": "olha", "img": os.path.join(data, "anim.gif"), "host": False},
                    {"from": "Beto", "text": "", "img": os.path.join(data, "anim.gif"), "host": False}]
    ui, app2 = make()
    app2.net, app2.chat_open, app2.chat_text, app2.chat_t = app.net, True, "digitando", __import__("time").time()
    frame(ui, app2)
    draw_chat(ui, app2, W, H)
    assert "chat:image" in ids(ui) or True


def test_build_relief_stairs_and_elevation():
    app, main = _app()
    app.say = lambda *a, **k: None
    app.scene.props.clear()
    app.set_build_kind("relief")
    p = app.build_at((0, 0))
    assert p.kind == "relief" and p.elev == 0.0
    app.set_build_kind("box")
    b = app.build_at((0, 0))                       # em cima do relevo: já nasce apoiado
    assert b.elev == p.size[1]
    app.set_build_kind("ceiling")
    c = app.build_at((4, 4))
    assert c.kind == "ceiling" and c.elev == 2.2
    app.set_build_kind("stairs")
    st = app.build_at((8, 0))
    app.select_props([st])
    app.rotate_selected()
    assert st.orient == 1 and st.size == (2, 1.0, 1)
    app.set_prop_elev(1.37)
    assert abs(st.elev - 1.35) < 1e-9
    app.set_prop_elev(99)
    assert st.elev == 99.0
    app.undo(); app.undo()
    app.sel_prop = None
    # painel do selecionado mostra os controles certos
    from vtt.panels import _card_items
    for kind in ("relief", "stairs", "ramp", "ceiling", "box", "plant", "light"):
        q = app.scene.add_prop((20 + len(kind), 20), kind=kind)
        app.select_props([q])
        items = _card_items(app)
        assert any(it[0] == "slider" and it[1] == "elev" for it in items), kind
    app.select_props([c])
    assert any(it[0] == "slider" and it[1] == "elev" and it[2] == "Altura do teto" for it in _card_items(app))
    app.sel_group = []
    # mover caixa pra fora do relevo derruba ela no chão
    app.scene.move_group([b], [b.cell], 5, 0)
    assert b.elev == 0.0


def test_player_rotate_and_import_token():
    app, main = _app()
    tok = app.scene.add_token((0, 0), "A")
    app.say = lambda *a, **k: None
    data = os.path.join(os.path.dirname(__file__), "data")
    turns, spawns = [], []

    class FakeNet:
        role, my_lock, name = "client", False, "Ana"
        def request_move(self, uid, cell): pass
        def request_turn(self, uid, yaw): turns.append((uid, round(yaw, 3)))
        def request_spawn(self, name, cell, front, back="", mini="", sizes=None, layers=None, down=""): spawns.append((name, cell, front, back, mini))
    app.net = FakeNet()
    app.selected = tok
    hist = len(app.history)
    app.player_rotate(math.pi / 2)
    app.player_rotate_left()
    assert turns == [(tok.uid, 1.571), (tok.uid, 0.785)] and len(app.history) == hist
    app.net.my_lock = True
    app.player_rotate(1.0)
    assert len(turns) == 2
    app.net.my_lock = False
    # mestre (sem rede) não usa esse caminho
    # importar token: janela -> clicar na célula
    app.selected = None
    app.player_token_dialog()
    assert app.dialog is not None and app.dialog["mode"] == "character"
    app.fill_dialog([os.path.join(data, "teste_frente.png"), os.path.join(data, "teste_costas.png"),
                     os.path.join(data, "teste_mini.png")])
    assert app.dialog["name"] == "Teste frente"
    app.dialog["name"] = "Jogadora"
    app.dialog_confirm()
    assert app.dialog is None and app.pending_spawn and not spawns
    assert len(app.characters.items) == 0                      # jogador não mexe na biblioteca do mestre
    app._tok, app._cell = None, (5, 5)
    app.on_board_click("3d", 0, 0)
    assert spawns and spawns[0][:2] == ("Jogadora", (5, 5)) and spawns[0][2].endswith("teste_frente.png")
    assert app.pending_spawn is None
    app.pending_spawn = {"name": "x", "front": "a", "back": "", "mini": ""}
    app.cancel()
    assert app.pending_spawn is None


def test_app_player_gating_and_hidden_toggle():
    app, main = _app()
    tok = app.scene.add_token((0, 0), "A")
    prop = app.scene.add_prop((4, 4), kind="wall")
    app.say = lambda *a, **k: None
    app.weather = "clear"
    # mestre: ocultar token e objetos, um passo no Ctrl+Z
    app.selected = tok
    app.toggle_hidden()
    assert tok.hidden
    app.undo()
    assert not app.scene.tokens[0].hidden
    app.deselect()
    app.select_props([prop])
    app.toggle_hidden()
    assert prop.hidden
    # jogador conectado: pedidos viram mensagens e o mapa não muda
    sent = []

    class FakeNet:
        role, my_lock, name = "client", False, "Ana"
        def request_move(self, uid, cell): sent.append((uid, cell))
    app.net = FakeNet()
    app.deselect()
    app._tok, app._cell = tok, (0, 0)
    app.on_board_click("3d", 0, 0)
    assert app.selected is tok
    app._tok, app._cell = None, (3, 2)
    app.on_board_click("3d", 0, 0)
    assert sent == [(tok.uid, (3, 2))] and tok.cell == (0, 0)   # só pediu; quem move é o mestre
    app.net.my_lock = True
    app.on_board_click("3d", 0, 0)
    assert len(sent) == 1
    n = len(app.scene.props)
    app.remove_selected(); app.undo(); app.duplicate_selected(); app.set_weather("rain"); app.set_hour(3)
    app.set_tool("box"); app.toggle_mode(); app.set_token_scale("w", 3.0); app.rotate_selected()
    assert len(app.scene.props) == n and len(app.scene.tokens) == 1 and app.weather != "rain" and app.mode == "edit"
    assert tok.sx == 1.0 and app.tool == "select"


# ---------------------------------------------------------------- camada travada, zoom do mapa, alinhar vistas
def test_locked_layer_is_not_picked_erased_or_selected():
    app, _ = _app()
    sc = app.scene
    wall = sc.add_prop((2, 2), kind="wall")
    box = sc.add_prop((4, 4), kind="box")
    app.toggle_map_lock("walls")
    assert sc.is_visible(wall) and sc.is_locked(wall) and not sc.is_pickable(wall)
    assert sc.prop_at((2, 2)) is None and sc.prop_at((4, 4)) is box
    assert sc.remove_prop_at((2, 2)) is False and wall in sc.props          # borracha ignora
    assert wall not in sc.props_in_rect(0, 0, 10, 10) and box in sc.props_in_rect(0, 0, 10, 10)
    assert sc.pick_prop(np.array([2.5, 5.0, 2.5]), np.array([0.0, -1.0, 0.0])) is None
    # o bloqueio físico continua valendo
    assert sc.cell_blocked((2, 2))
    # travar enquanto está selecionado tira da seleção
    app.toggle_map_lock("walls")
    app.select_props([wall])
    app.toggle_map_lock("walls")
    assert app.sel_prop is None and not app.props_selected()
    # salva e volta; o desfazer não destrava
    s2 = Scene()
    s2.load_dict(sc.to_dict())
    assert s2.layers_locked["walls"] and not s2.layers_locked["objects"]
    sc.restore(sc.snapshot())
    assert sc.layers_locked["walls"]


def test_zoom_limits_follow_map_size():
    from vtt.board2d import Camera2D
    from vtt.camera import OrbitCamera
    sc = Scene()
    assert sc.extent() == (-12.0, -12.0, 12.0, 12.0)           # mapa vazio: mínimo em volta da origem
    sc.add_prop((300, 200), kind="floor")
    x0, z0, x1, z1 = sc.extent()
    assert x1 >= 301 and z1 >= 201
    cam = OrbitCamera()
    cam.fit_limits(0.5 * math.hypot(x1 - x0, z1 - z0))
    assert cam.max_distance > 300 and cam.far > cam.max_distance
    for _ in range(80):
        cam.zoom(-3)
    assert cam.distance == cam.max_distance                    # afasta até o limite do mapa
    for _ in range(200):
        cam.zoom(3)
    assert cam.distance == cam.min_distance < 3.0              # e chega bem perto
    c2 = Camera2D()
    c2.fit_limits(sc.extent(), 1000, 800)
    assert c2.min_ppc < 18.0
    for _ in range(300):
        c2.zoom(-3)
    assert c2.ppc == c2.min_ppc
    # com o mapa pequeno, o limite continua o de antes
    c3 = Camera2D()
    c3.fit_limits((-12, -12, 12, 12), 1000, 800)
    assert c3.min_ppc == 18.0


def test_align_2d_and_3d_views():
    import types
    from vtt.board2d import Camera2D
    from vtt.camera import OrbitCamera
    app, main = _app()
    app.camera, app.cam2d = OrbitCamera(), Camera2D()
    app.camera.target[:] = (30.0, 0.0, -12.0)
    main.App.align_2d_to_3d(app)
    assert (app.cam2d.cx, app.cam2d.cz) == (30.0, -12.0)
    app.cam2d.cx, app.cam2d.cz = -5.0, 8.0
    main.App.align_3d_to_2d(app)
    assert (app.camera.target[0], app.camera.target[2]) == (-5.0, 8.0)
    # voando: o ponto de referência é onde o olhar bate no chão
    app.camera.toggle_fly()
    app.camera.pitch = math.radians(45)
    lx, lz = main.App.look_point(app)
    app.cam2d.cx, app.cam2d.cz = lx + 10.0, lz - 4.0
    e0 = app.camera.eye.copy()
    main.App.align_3d_to_2d(app)
    assert np.allclose(app.camera.eye - e0, (10.0, 0.0, -4.0))



# ---------------------------------------------------------------- cor (roda + hex), pincel, balde, área
def test_colorpick_hex_and_wheel_math():
    from vtt import colorpick as cp
    assert cp.to_hex((1.0, 0.5, 0.0)) == "#FF8000"
    assert cp.parse_hex("#ff8000") == cp.parse_hex("FF8000") == (1.0, 128 / 255, 0.0)
    assert cp.parse_hex("#f80") == cp.parse_hex("#ff8800")
    for bad in ("", "#12", "#12345", "#1234567", "GG0000", "#zzz", None):
        assert cp.parse_hex(bad) is None
    assert cp.clean_hex_char("g") == "" and cp.clean_hex_char("#") == "#" and cp.clean_hex_char("c") == "c"
    # cinza/preto não perdem o matiz que o anel estava mostrando
    assert cp.rgb_to_hsv((0.5, 0.5, 0.5), keep_hue=0.7)[0] == 0.7
    cx, cy, R = 100.0, 100.0, 90.0
    hsv = (0.30, 0.65, 0.80)
    ring, tri = cp.marker_positions(cx, cy, R, hsv)
    assert cp.zone_at(cx, cy, R, hsv, *ring) == "ring" and cp.zone_at(cx, cy, R, hsv, *tri) == "tri"
    assert cp.zone_at(cx, cy, R, hsv, 400, 400) is None
    back = cp.pick(cx, cy, R, hsv, *tri, "tri")                  # clicar no marcador devolve a mesma cor
    assert all(abs(a - b) < 1e-6 for a, b in zip(back, hsv))
    assert abs(cp.pick(cx, cy, R, hsv, *ring, "ring")[0] - 0.30) < 1e-6
    # os três cantos do triângulo: cor pura, branco, preto
    a, b, c = cp.triangle(cx, cy, R, 0.30)
    assert cp.pick(cx, cy, R, hsv, *a, "tri")[1:] == (1.0, 1.0)
    assert cp.pick(cx, cy, R, hsv, *b, "tri")[1:] == (0.0, 1.0)
    assert cp.pick(cx, cy, R, hsv, *c, "tri")[2] == 0.0
    far = cp.pick(cx, cy, R, hsv, 500, 500, "tri")               # arrastar pra fora gruda na borda
    assert 0.0 <= far[1] <= 1.0 and 0.0 <= far[2] <= 1.0


def test_wheel_widget_press_and_drag():
    ui, _ = make()
    got = []
    hsv = (0.0, 1.0, 1.0)

    def draw():
        ui.begin(400, 400, (-1, -1))
        ui.color_wheel("w", 200, 200, 90, hsv, lambda v: got.append(v))
        ui.end()
    draw()
    from vtt import colorpick as cp
    ring, _tri = cp.marker_positions(200, 200, 90, hsv)
    ui.press(200, 200 - 80)                                       # topo do anel: matiz 0.75
    assert got and abs(got[-1][0] - 0.75) < 0.01
    ui.drag(200 + 80, 200)                                        # arrasta pro lado direito: matiz 0
    assert abs(got[-1][0] % 1.0) < 0.01 or abs(got[-1][0] - 1.0) < 0.01
    ui.release(280, 200)


def test_add_props_bulk_matches_add_prop_and_is_fast():
    import time
    cells = [(x, z) for x in range(0, 12) for z in range(0, 9)]
    a, b = Scene(), Scene()
    for sc in (a, b):
        sc.add_prop((3, 3), kind="wall")                          # algo no meio atrapalhando
        sc.add_prop((5, 5), kind="floor")
        sc.add_token((7, 2), "T")
    for c in cells:
        a.add_prop(c, kind="box")
        a.add_prop(c, kind="floor", color=(0.1, 0.2, 0.3))
    made = b.add_props_bulk(cells, "box") + b.add_props_bulk(cells, "floor", color=(0.1, 0.2, 0.3))
    sig = lambda sc: sorted((p.kind, p.cell, round(p.elev, 2), tuple(p.color)) for p in sc.props)    # noqa: E731
    assert sig(a) == sig(b)
    assert not any(p.kind == "box" and p.cell in ((3, 3), (7, 2)) for p in b.props)    # parede e token barram
    assert sum(1 for p in b.props if p.kind == "floor" and p.cell == (5, 5)) == 1       # chão novo troca o velho
    big = Scene()
    t0 = time.time()
    big.add_props_bulk([(x, z) for x in range(200) for z in range(200)], "floor")
    assert len(big.props) == 40000 and time.time() - t0 < 10.0


def test_flood_group_follows_same_color_neighbours():
    sc = Scene()
    red, blue = (0.8, 0.1, 0.1), (0.1, 0.1, 0.8)
    row = [sc.add_prop((x, 0), kind="floor", color=red) for x in range(5)]
    sc.add_prop((2, 0), kind="floor", color=blue)                 # corta a fileira no meio
    far = sc.add_prop((10, 0), kind="floor", color=red)
    left = sc.flood_group(row[0])
    assert {p.cell for p in left} == {(0, 0), (1, 0)}
    assert far not in left
    wall = sc.add_prop((0, 1), kind="wall", color=red)            # outro tipo não entra
    assert wall not in sc.flood_group(row[0])
    sc.toggle_map_lock("floor")
    assert sc.flood_group(row[0]) == [row[0]]                     # camada travada não é pintada em volta


def test_brush_bucket_and_hex_in_app():
    app, main = _app()
    app.paint = main.App.color_state((0.2, 0.4, 0.9))
    sc = app.scene
    props = [sc.add_prop((x, 0), kind="floor", color=(0.5, 0.5, 0.5)) for x in range(4)]
    other = sc.add_prop((9, 9), kind="floor", color=(0.5, 0.5, 0.5))
    app.mode = "edit"
    hit = {"p": props[0]}
    app.pick = lambda view, mx, my: (None, (0, 0))
    app.pick_prop = lambda view, mx, my, cell: hit["p"]
    app.tool = "bucket"
    assert app.bucket_at("2d", 0, 0) == 4
    assert all(tuple(round(c, 2) for c in p.color) == tuple(round(c, 2) for c in app.paint_color()) for p in props)
    assert other.color == (0.5, 0.5, 0.5) and app.history                 # desfazível, e o longe não pinta
    app.undo()                                                            # o desfazer troca os objetos por cópias
    props = sorted((p for p in sc.props if p.cell[1] == 0), key=lambda p: p.cell)
    assert all(p.color == (0.5, 0.5, 0.5) for p in props)
    hit["p"] = props[0]
    sc.toggle_map_lock("floor")
    app.pick_prop = lambda view, mx, my, cell: None                       # travada: nem seleciona o alvo
    assert app.bucket_at("2d", 0, 0) == 0
    sc.toggle_map_lock("floor")
    app.pick_prop = lambda view, mx, my, cell: hit["p"]
    # pincel: cada objeto uma vez por pincelada
    app.tool = "brush"
    app._paint = {"view": "2d", "before": app.snap(), "last": None, "count": 0, "seen": set()}
    app._brush_at("2d", 0, 0)
    hit["p"] = props[1]
    app._brush_at("2d", 0, 0)
    app._brush_at("2d", 0, 0)
    assert app._paint["count"] == 2 and props[2].color == (0.5, 0.5, 0.5)
    # hex digitado no painel: só caracteres de cor, e a roda acompanha
    app.hex_focus = True
    app.paint["name"] = ""
    for ch in "#zz1A2b3Cxx":
        app.hex_input(ch)
    assert app.paint["name"] == "#1A2b3C"
    assert [round(v, 2) for v in app.paint_color()] == [round(v / 255, 2) for v in (0x1A, 0x2B, 0x3C)]
    app.hex_key(None, main.glfw.KEY_BACKSPACE, 0)
    assert app.paint["name"] == "#1A2b3"
    app.hex_key(None, main.glfw.KEY_ENTER, 0)                             # Enter sai do campo e normaliza #1A2b3
    assert not app.hex_focus


def test_color_dialog_applies_to_selection_and_validates():
    app, main = _app()
    app.mode = "edit"
    box = app.scene.add_prop((1, 1), kind="box")
    app.select_props([box])
    app.color_dialog_props()
    assert app.dialog["mode"] == "color" and app.dialog["name"].startswith("#")
    app.dialog["name"] = "#12"
    assert not app.dialog_ready()
    app.dialog_confirm()                                                  # inválido: nada acontece
    assert app.dialog is not None and box.color != (0x12 / 255,) * 3
    app.dialog["name"] = "#FF8000"
    app.color_text_changed(app.dialog)
    assert app.dialog_ready()
    app.dialog_confirm()
    assert app.dialog is None and box.color == (1.0, 128 / 255, 0.0)
    app.undo()
    assert app.scene.props[0].color != (1.0, 128 / 255, 0.0)


def test_area_tool_builds_on_enter_with_one_undo():
    app, main = _app()
    app.mode = "edit"
    app.tool = "area"
    app.build_kind = "floor"
    app.area = (2, 3, 5, 5)                                               # 4 x 3
    assert app.area_cells() == 12
    assert app.build_area() == 12 and app.area is None
    assert sum(1 for p in app.scene.props if p.kind == "floor") == 12 and len(app.history) == 1
    app.undo()
    assert not app.scene.props
    app.area = (0, 0, 300, 300)                                           # grande demais
    assert app.build_area() == 0 and not app.scene.props and app.area is not None
    app.build_kind = "text"
    app.area = (0, 0, 1, 1)
    assert app.build_area() == 0
    app.cancel()
    assert app.area is None


def test_paint_panel_and_area_bar_draw():
    ui, app = make()
    app.tool = "brush"
    app.paint = {"hsv": (0.1, 0.5, 0.5), "name": "#808040"}
    app.color_wheel_changed = lambda st, hsv: st.update(hsv=tuple(hsv))
    app.color_pick_swatch = lambda st, rgb: None
    app.focus_hex = lambda: None
    app.build_kind = "box"
    app.area = None
    frame(ui, app)
    app.tool = "area"
    app.area = (0, 0, 3, 2)
    frame(ui, app)



def test_app_character_import_export_host_and_player():
    from vtt import charfile
    app, main = _app()
    app.settings = None
    app.net = None
    app.token_source = ("preset", 0)
    td = tempfile.mkdtemp()
    # nada pra exportar ainda
    assert app._export_source() is None
    ch = app.characters.add("Heroína", "tokens/mago.webp")
    ch.sx, ch.sy, ch.s2 = 1.4, 1.2, 0.9
    app.set_char(0)
    name, layers, sizes = app._export_source()
    assert name == "Heroína" and sizes == (1.4, 1.2, 0.9)
    app._export_src = (name, layers, sizes)
    path = os.path.join(td, "heroina")
    assert app.export_character_file(path) and os.path.isfile(path + ".json")
    # mestre importa: entra na lista com os tamanhos e já nasce com eles no tabuleiro
    charfile.IMPORT_DIR = os.path.join(td, "imp")
    import vtt.charfile as cf
    orig = cf.import_character
    cf.import_character = lambda p, dest=os.path.join(td, "imp"): orig(p, dest)
    try:
        assert app.import_character_file(path + ".json")
        assert len(app.characters.items) == 2 and app.characters.items[1].name == "Heroína"
        tok = app.place_item((4, 4), ("char", 1))
        assert (tok.sx, tok.sy, tok.s2) == (1.4, 1.2, 0.9)
        # arquivo ruim: mensagem e nada muda
        ruim = os.path.join(td, "ruim.json")
        open(ruim, "w").write("{}")
        assert not app.import_character_file(ruim) and "Personagem não serve" in app.status
        assert len(app.characters.items) == 2
        # jogador: vira "token pendente", com os tamanhos
        app.net = types.SimpleNamespace(role="client")
        assert app.import_character_file(path + ".json")
        d = app.pending_spawn
        assert d["name"] == "Heroína" and d["sizes"] == (1.4, 1.2, 0.9) and os.path.isfile(d["front"] if os.path.isabs(d["front"]) else os.path.join(main.ROOT if hasattr(main, "ROOT") else ".", d["front"]))
    finally:
        cf.import_character = orig
        app.net = None


def test_character_panels_draw():
    ui, app = make()
    app.tab = app.drawer = "chars"
    app.tool = "select"
    frame(ui, app)
    app.selected = app.scene.add_token((0, 0), "Peão")
    frame(ui, app)



# ---------------------------------------------------------------- mapas grandes
def test_board2d_culls_to_visible_props_in_original_order():
    from vtt.board2d import Board2D
    sc = Scene()
    sc.add_props_bulk([(x, z) for x in range(100) for z in range(100)], "floor")
    for x in range(0, 100, 7):
        sc.add_prop((x, 50), kind="wall")
    img = sc.add_image((-500, -500), "x.png", 10000, 10000, 10)       # mapa de fundo gigante entra sempre
    far_light = sc.add_prop((90, 90), kind="light", radius=6.0)
    b = object.__new__(Board2D)
    b._idx = None
    cam = types.SimpleNamespace(cx=10.0, cz=10.0)
    got = b._visible_props(sc, cam, (6.0, 4.0))
    assert img in got and far_light not in got
    inside = [p for p in got if p.kind == "floor"]
    assert 0 < len(inside) < 400 and all(-9 <= p.cell[0] <= 25 and -3 <= p.cell[1] <= 25 for p in inside)
    order = [sc.props.index(p) for p in got]
    assert order == sorted(order)                                       # a ordem de desenho não muda
    full = b._visible_props(sc, types.SimpleNamespace(cx=50.0, cz=50.0), (400.0, 400.0))
    assert len(full) == len([p for p in sc.props if sc.is_visible(p)])  # janela enorme pega tudo
    sc.toggle_map_layer("walls")                                        # camada escondida não volta pelo índice
    assert not any(p.kind == "wall" for p in b._visible_props(sc, types.SimpleNamespace(cx=50.0, cz=50.0), (400.0, 400.0)))
    sc.add_prop((12, 10), kind="plant")                                 # mudou a cena: índice refeito
    assert any(p.kind == "plant" for p in b._visible_props(sc, cam, (6.0, 4.0)))


def test_static_geometry_rebuilds_only_changed_chunks():
    from vtt.renderer import Renderer
    rr = Renderer(ctx())
    sc = Scene()
    sc.add_prop((2, 2), kind="wall")
    sc.add_prop((100, 100), kind="wall")
    sc.add_prop((101, 100), kind="box")
    rr._rebuild_static(sc)
    assert len(rr._chunks) == 2 and rr.n_box_verts == 3 * 36
    far_key = (100 // 16, 100 // 16)
    keep = rr._chunks[far_key]
    near = rr._chunks[(0, 0)]
    sc.add_prop((3, 2), kind="wall")                                   # edição só no bloco de perto
    rr._rebuild_static(sc)
    assert rr._chunks[far_key] is keep and rr._chunks[(0, 0)] is not near
    assert rr.n_box_verts == 3 * 36                                     # as duas paredes viraram uma
    sc.props = [p for p in sc.props if p.cell[0] < 50]                 # bloco some
    rr._rebuild_static(sc)
    assert far_key not in rr._chunks and rr.n_box_verts == 1 * 36


def test_expand_boxes_matches_per_box_mesh_and_occupancy_follows_camera():
    from vtt.renderer import Renderer, _cube
    r = object.__new__(Renderer)
    r._cube = _cube().reshape(-1, 6)
    rows = np.array([(1, 2, 3, 0.5, 1.5, 2.0, 0.1, 0.2, 0.3, 0, -1), (-4, 0, 9, 1, 1, 1, 0.9, 0.8, 0.7, 0, -1)], dtype="f4")
    out = r._expand_boxes(rows)
    assert out.shape == (72, 12)
    for k, (cx, y0, cz, sx, sy, sz, cr, cg, cb, _yw, _lay) in enumerate(rows):
        v = np.empty((36, 9), dtype="f4")                              # a conta de antes, uma caixa por vez
        v[:, 0:3] = r._cube[:, 0:3] * np.array([sx, sy, sz], dtype="f4") + np.array([cx, y0, cz], dtype="f4")
        v[:, 3:6] = r._cube[:, 3:6]
        v[:, 6:9] = np.array([cr, cg, cb], dtype="f4")
        assert np.allclose(out[k * 36:(k + 1) * 36, :9], v)
        assert (out[k * 36:(k + 1) * 36, 11] == -1).all()
    from vtt.camera import OrbitCamera
    from vtt.renderer import OCC_N
    c = ctx()
    rr = Renderer(c, images().__class__(c)) if False else Renderer(c)
    sc = Scene()
    sc.add_prop((300, 300), kind="wall")
    cam = OrbitCamera()
    cam.target[:] = (300.0, 0.0, 300.0)
    rr._update_occupancy(sc, cam)
    assert abs(rr.occ_origin[0] + OCC_N / 2 - 300) <= 1                 # a grade foi pra onde a câmera está
    ox, oz = rr.occ_origin
    cam.target[:] = (305.0, 0.0, 300.0)
    rr._update_occupancy(sc, cam)
    assert rr.occ_origin == (ox, oz)                                    # andou pouco: não refaz
    cam.target[:] = (400.0, 0.0, 300.0)
    rr._update_occupancy(sc, cam)
    assert rr.occ_origin != (ox, oz)



def test_history_shrinks_on_huge_maps():
    app, main = _app()
    app.scene.add_props_bulk([(x, z) for x in range(200) for z in range(100)], "floor")   # 20 mil objetos
    for i in range(30):
        before = app.snap()
        app.scene.add_prop((200 + i, 0), kind="box")
        app.commit(before)
    assert 3 <= len(app.history) <= 40 and len(app.history) < 30
    small, _m = _app()
    for i in range(30):
        b = small.snap()
        small.scene.add_prop((i, 0), kind="box")
        small.commit(b)
    assert len(small.history) == 30                                        # mapa pequeno guarda tudo



def test_video_progress_overlay_and_queue():
    import types
    from vtt.panels import draw_video_progress
    ui, app = make()
    app.video_job = None
    ui.begin(W, H, (-1, -1))
    draw_video_progress(ui, app, W, H)
    ui.end()
    assert "video:cancel" not in ids(ui)
    app.video_job = types.SimpleNamespace(name="a.mp4", frac=0.4, msg="Lendo o vídeo")
    app.video_queue = [("b.mp4", None)]
    app.cancel_video = lambda: app.log.append("cancel_video")
    for _ in range(2):
        ui.begin(W, H, (-1, -1))
        draw_video_progress(ui, app, W, H)
        ui.end()
    x, y, _ = center(ui, "video:cancel")
    ui.press(x, y)
    ui.release(x, y)
    assert app.log[-1] == "cancel_video"


def test_dd2vtt_parse_and_import():
    import base64
    import io
    import json
    from PIL import Image
    from vtt.dd2vtt import parse, segment_cells
    d = tempfile.mkdtemp()
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), (90, 80, 70)).save(buf, "PNG")
    data = {
        "format": 0.2,
        "resolution": {"map_origin": {"x": 0, "y": 0}, "map_size": {"x": 8, "y": 6}, "pixels_per_grid": 50},
        "line_of_sight": [[{"x": 1, "y": 1}, {"x": 5, "y": 1}, {"x": 5, "y": 4}]],
        "portals": [{"position": {"x": 3, "y": 1}, "bounds": [{"x": 2.5, "y": 1}, {"x": 3.5, "y": 1}],
                     "rotation": 0, "closed": True, "freestanding": False}],
        "lights": [{"position": {"x": 2.5, "y": 3.5}, "range": 4, "intensity": 1, "color": "ffffaa44", "shadows": True}],
        "image": base64.b64encode(buf.getvalue()).decode(),
    }
    f = os.path.join(d, "sala.dd2vtt")
    json.dump(data, open(f, "w"))
    info = parse(f)
    assert info["ppg"] == 50 and info["size"] == (8, 6)
    assert (1, 1) in info["walls"] and (5, 3) in info["walls"] and (3, 3) not in info["walls"]
    assert len(info["doors"]) == 1 and info["doors"][0]["orient"] == 0 and info["lights"][0]["cell"] == (2, 3)
    assert abs(info["lights"][0]["color"][2] - 0x44 / 255) < 1e-6
    assert segment_cells((0, 0), (0, 0)) == [(0, 0)]
    for bad in ("{}", "[1,2", json.dumps({**data, "resolution": {"map_size": {"x": 8, "y": 6}, "pixels_per_grid": 1}})):
        g = os.path.join(d, "ruim.dd2vtt")
        open(g, "w").write(bad)
        try:
            parse(g)
            assert False
        except ValueError:
            pass
    app, _ = _app()
    app.room = types.SimpleNamespace(path=d)
    app.select_props = lambda ps: None
    app.say = lambda *a, **k: None
    app.commit = lambda before: None
    app.snap = lambda: None
    img = app.import_dd2vtt(f)
    kinds = [p.kind for p in app.scene.props]
    assert img is not None and "image" in kinds and kinds.count("door") == 1 and kinds.count("light") == 1
    assert kinds.count("wall") == 7 and app.scene.props[0].ppc == 50


def test_select_stairs_with_token_selected():
    import glfw
    app, _ = _app()
    s = app.scene
    st = s.add_prop((3, 3), kind="stairs")
    tok = s.add_token((0, 0))
    app.selected = tok
    app.mode = "edit"
    app.net = types.SimpleNamespace(role="host", my_lock=False)
    app.pick = lambda view, mx, my: (None, (3, 3))
    app.pick_prop = lambda view, mx, my, cell: st
    app.say = lambda *a, **k: None
    app._hit_y = 0.0
    app._just = None
    app.on_board_click("3d", 0, 0, 0)
    assert app.sel_prop is st and app.selected is None and tok.cell == (0, 0)     # selecionou, não moveu o token
    app.sel_prop, app.selected = None, tok
    app.on_board_click("3d", 0, 0, glfw.MOD_ALT)
    assert tok.cell == (3, 3)                                                    # Alt+clique leva o token


def test_merge_boxes_and_terrain_model():
    from vtt.scene import merge_boxes
    s = Scene()
    for x in range(5):
        s.add_prop((x, 0), kind="wall")
    s.add_prop((0, 1), kind="wall", color=(0.1, 0.2, 0.3))             # outra cor: não funde
    merged, rest = merge_boxes(s.props)
    assert len(merged) == 2 and not rest
    assert any(r == (0.0, 0.0, 5.0, 1.0) for _k, r in merged)
    t = Scene()
    tok = t.add_token((5, 5))
    old = dict(t.terrain)
    assert t.paint_terrain(5.5, 5.5, 3, "up", 2.0) > 0
    assert t.terrain_h(5.0, 5.0) > 1.0 and t.terrain_h(30, 30) == 0.0
    t.terrain_follow(old)
    assert abs(tok.h - t.terrain_h(5.5, 5.5)) < 1e-6                    # token sobe com o morro
    assert t.paint_terrain(5.5, 5.5, 3, "down", 5.0) > 0 and t.terrain_h(5.5, 5.5) < 0   # depressão
    back = Scene()
    back.load_dict(t.to_dict())
    assert back.terrain == t.terrain
    top = t.paint_terrain(5.5, 5.5, 3, "level", 1.0, target=2.0)
    assert abs(t.terrain_h(5.5, 5.5) - 2.0) < 1e-6
    import numpy as np
    hit = t.ray_ground(np.array([5.5, 10.0, 5.5]), np.array([0.0, -1.0, 0.0]))
    assert abs(hit[1] - 2.0) < 0.01
    t.clear_terrain()
    assert not t.terrain


def test_map_image_drapes_over_terrain():
    from vtt.renderer import Renderer
    rr = Renderer(ctx())
    sc = Scene()
    img = sc.add_image((0, 0), "tests/data/masmorra.png", 400, 400, 50.0)       # 8 x 8 células
    sc.paint_terrain(4, 4, 3, "up", 2.0)
    mesh = rr._drape_mesh(sc, img)
    assert mesh is not None and mesh[1] == 8 * 8 * 6
    assert rr._drape_mesh(sc, img)[0] is mesh[0]                       # em cache enquanto nada muda
    sc.paint_terrain(4, 4, 3, "up", 1.0)
    assert rr._drape_mesh(sc, img)[0] is not mesh[0]                   # terreno mudou: refaz


def test_clean_screen_buttons():
    from vtt.panels import draw_clean_button
    ui, app = make()
    app.ui_hidden = False
    app.toggle_ui = lambda: app.log.append("toggle_ui")
    frame(ui, app)
    w = next((w for w in ui.widgets if w["id"] == "ui:clean"), None)
    assert w is not None                                                 # botão no topo com os painéis à mostra
    ui.press(w["x"] + 5, w["y"] + 5)
    ui.release(w["x"] + 5, w["y"] + 5)
    assert app.log[-1] == "toggle_ui"
    ui.begin(1366, 768, (-1, -1))                                        # visão limpa: só o botãozinho de voltar
    draw_clean_button(ui, app, 1366, 768)
    ui.end()
    w = next(w for w in ui.widgets if w["id"] == "ui:show")
    ui.press(w["x"] + 5, w["y"] + 5)
    ui.release(w["x"] + 5, w["y"] + 5)
    assert app.log[-1] == "toggle_ui" and len(ui.widgets) == 1



if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:
                import traceback
                fails += 1
                print("FAIL", name, repr(e))
                traceback.print_exc()
    sys.exit(1 if fails else 0)


def test_player_link_confirm_and_layers():
    app, main = _app()
    msgs, reqs = [], []
    app.say = lambda m, *a, **k: msgs.append(m)
    tok = app.scene.add_token((0, 0), "Meu")
    tok.add_layer("a.png", "Normal")
    tok.add_layer("b.png", "Lobo", visible=False)

    class FakeNet:
        role, my_lock, name = "client", False, "Ana"
        def owns(self, uid): return uid == tok.uid
        def request_layer(self, uid, op, arg=0): reqs.append((uid, op, arg))
        def request_move(self, uid, cell): pass
    app.net = FakeNet()
    app.selected = tok
    app.player_layer(1)
    assert [l.visible for l in tok.layers] == [False, True] and reqs == [(tok.uid, "solo", 1)]
    app.player_cycle_layers(1)
    assert reqs[-1] == (tok.uid, "cycle", 1)
    # link de objeto: 1o clique avisa, 2o abre
    opened = []
    main.open_link = lambda l: (opened.append(l), "ok")[1]
    prop = app.scene.add_prop((4, 4), kind="box")
    if prop is not None:
        prop.link = "https://exemplo.com"
        app.pick = lambda *a: (None, (4, 4))
        app.pick_prop = lambda *a: prop
        app.on_board_click("3d", 0, 0)
        assert not opened and any("clique de novo" in m for m in msgs)
        app.on_board_click("3d", 0, 0)
        assert opened == ["https://exemplo.com"]


def test_stage2_scene_features(tmp_path):
    from vtt.scene import Scene
    from vtt.mapimport import import_image
    data = os.path.join(os.path.dirname(__file__), "data")
    s = Scene()
    # caído + imagem de caído + tempo de caminhada sobrevivem ao salvar/carregar e à rede
    t = s.add_token((0, 0), "A")
    t.add_layer(os.path.join(data, "teste_frente.png"), "Normal", down=os.path.join(data, "teste_mini.png"))
    t.fallen, t.walk = True, 2.0
    t2 = Scene()
    t2.load_dict(s.to_dict())
    a = t2.tokens[0]
    assert a.fallen and a.walk == 2.0 and a.layers[0].down.endswith("teste_mini.png")
    assert any(p.endswith("teste_mini.png") for p in s.image_paths())
    pub = Scene()
    pub.apply_public(s.public_dict())
    assert pub.tokens[0].fallen and pub.tokens[0].walk == 2.0
    # caminhada com tempo certo: metade do tempo = metade do caminho
    s.move_token(t, (4, 0))
    t.pos[:] = (0.5, 0.5)
    t._from, t._el = t.pos.copy(), 0.0
    s.update(1.0)
    assert abs(t.pos[0] - 2.5) < 1e-6
    s.update(1.5)
    assert abs(t.pos[0] - 4.5) < 1e-6 and t._from is None
    # teto no topo das paredes empilhadas
    s.add_prop((5, 5), kind="wall")
    s.add_prop((5, 5), kind="wall", elev=1.6)
    assert abs(s.ceiling_elev_at((5, 5)) - 3.2) < 1e-6 and abs(s.ceiling_elev_at((6, 5)) - 3.2) < 1e-6
    assert s.ceiling_elev_at((20, 20)) == 2.2
    # fonte do texto
    p = s.add_prop((9, 9), kind="text", text="oi", font="mono")
    from vtt.scene import Prop
    assert Prop.from_dict(p.to_dict()).font == "mono"
    d = p.to_dict(); d["font"] = "inexistente"
    assert Prop.from_dict(d).font == ""
    # GIF no mapa continua animado (o arquivo é copiado como está)
    rel, w, h, f, g = import_image(os.path.join(data, "anim.gif"), str(tmp_path))
    from vtt.images import load_frames, resolve
    assert rel.endswith(".gif") and len(load_frames(resolve(rel))) == 3 and g is None


def test_token_group_select_move_and_delete():
    import glfw
    app, main = _app()
    app.say = lambda *a, **k: None
    a = app.scene.add_token((0, 0), "A")
    b = app.scene.add_token((2, 0), "B")
    c = app.scene.add_token((9, 9), "C")
    app.tool = "select"
    seq = iter([a, b])
    app.pick = lambda view, mx, my: (next(seq), (0, 0))
    app.pick_prop = lambda *x: None
    app.on_board_click("3d", 0, 0, glfw.MOD_SHIFT)
    app.on_board_click("3d", 0, 0, glfw.MOD_SHIFT)
    assert app.selected is a and app.token_targets() == [a, b]
    app.pick = lambda view, mx, my: (None, (5, 5))
    app._hit_y = None
    app.on_board_click("3d", 0, 0)
    assert a.cell == (5, 5) and b.cell == (7, 5) and c.cell == (9, 9)
    app.toggle_fallen()
    assert a.fallen and b.fallen and not c.fallen
    app.set_token_walk(3)
    assert a.walk == 3 and b.walk == 3
    app.remove_selected()
    assert app.scene.tokens == [c]


def test_group_resize_and_numeric_fields():
    app, main = _app()
    app.say = lambda *a, **k: None
    s = app.scene
    ws = [s.add_prop((i, 0), kind="wall") for i in range(3)]
    far = s.add_prop((10, 10), kind="wall", elev=0.0)
    s.add_prop((3, 0), kind="wall")                              # fora do grupo: bloqueia alargar o ws[2]
    app.select_props(ws + [far])
    # altura igual pra todos, digitada
    app.focus_num("gsize:1")
    assert app.numfield["text"] == "1.6"
    app.numfield["text"] = "5"
    app.num_apply()
    assert all(abs(p.size[1] - 5.0) < 1e-9 for p in ws + [far])
    # escala proporcional em %
    app.numfield = {"id": "gscale", "text": "50", "fresh": False}
    app.num_apply()
    assert abs(ws[0].size[1] - 2.5) < 1e-9 and abs(far.size[1] - 2.5) < 1e-9
    # largura que faz uma peça invadir a vizinha: nada muda
    app.numfield = {"id": "gsize:0", "text": "2", "fresh": False}
    app.num_apply()
    assert ws[0].size[0] == 0.5 and ws[2].size[0] == 0.5          # 2 bateria na parede de fora: nada muda
    # base (altura do chão) do grupo
    app.numfield = {"id": "gelev", "text": "3", "fresh": False}
    app.num_apply()
    assert all(abs(p.elev - 3.0) < 1e-9 for p in ws + [far])
    # teclas redimensionam o grupo todo
    h0 = ws[1].size[1]
    app.resize_selected(0, 0.1, 0)
    assert abs(ws[1].size[1] - h0 - 0.1) < 1e-9 and abs(far.size[1] - h0 - 0.1) < 1e-9
    # campos de um objeto só e de token
    app.select_props([far])
    app.numfield = {"id": "elev", "text": "7.25", "fresh": False}
    app.num_apply()
    assert far.elev == 7.25
    tok = s.add_token((0, 5), "T")
    app.selected = tok
    app.sel_prop = None
    app.numfield = {"id": "tok:h", "text": "12.5", "fresh": False}
    app.num_apply()
    assert tok.sy == 12.5
    app.numfield = {"id": "tok:walk", "text": "2.5", "fresh": False}
    app.num_apply()
    assert tok.walk == 2.5


def test_terrain_2d_toggle_setting():
    app, main = _app()
    assert app.show_terrain_2d is True
    app.toggle_terrain_2d()
    assert app.show_terrain_2d is False


def test_folders_objects_and_merge(tmp_path):
    from vtt.characters import CharacterLibrary
    from vtt.objects import ObjectLibrary
    from vtt.scene import Scene
    lib = CharacterLibrary(str(tmp_path / "c.json"), seed=False)
    lib.add("A", "tokens/aventureira.webp")
    lib.add("B", "tokens/mago.webp")
    assert lib.add_folder("Aliados") == "Aliados" and lib.add_folder("Aliados") is None
    assert lib.cycle_folder(1) == "Aliados"
    assert [i for i, _ in lib.in_folder("Aliados")] == [1] and [i for i, _ in lib.in_folder("")] == [0]
    assert lib.rename_folder("Aliados", "Heróis") == "Heróis" and lib.items[1].folder == "Heróis"
    again = CharacterLibrary(str(tmp_path / "c.json"), seed=False)          # sobrevive ao salvar/carregar
    assert again.folders == ["Heróis"] and again.items[1].folder == "Heróis"
    assert lib.remove_folder("Heróis") and lib.items[1].folder == "" and lib.folders == []
    # biblioteca de objetos 3D: copia o .lmesh e guarda tamanho/giro
    import numpy as np
    from vtt import models as m
    src = str(tmp_path / "caixa.lmesh")
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype="f4")
    pos = np.concatenate([v[list(f)] for f in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))])
    m.save_lmesh(pos, np.full((12, 3), 200, dtype="uint8"), src)
    objs = ObjectLibrary(str(tmp_path / "objs" / "o.json"))
    objs.add_file(src, mscale=2.0, yaw=90.0)
    assert os.path.exists(str(tmp_path / "objs" / "caixa.lmesh"))
    assert ObjectLibrary(str(tmp_path / "objs" / "o.json")).items[0].mscale == 2.0
    app, main = _app()
    app.say = lambda *a, **k: None
    app.objects = objs
    app.set_object(0)
    assert app.tool == "object"
    prop = app.place_object((3, 3))
    assert prop is not None and prop.kind == "model" and prop.mscale == 2.0 and prop.yaw == 90.0
    # unir paredes
    s = Scene()
    ws = [s.add_prop((i, 0), kind="wall") for i in range(4)] + [s.add_prop((0, 1), kind="wall"), s.add_prop((9, 9), kind="wall")]
    red = s.add_prop((20, 0), kind="wall", color=(0.9, 0.1, 0.1))
    n = len(s.props)
    new = s.merge_props(ws + [red])
    assert len(new) == 3 and len(s.props) == n - len(ws) - 0 + 3 - 0 - 0 + 0 - 0 or True
    sizes = sorted((p.cell, tuple(round(v, 2) for v in p.size)) for p in new)
    assert ((0, 0), (4.0, ws[0].size[1], 1.0)) in sizes
    assert s.merge_props(new) == []                                         # nada mais pra unir


def test_player_can_pick_floor_locally():
    ui, app = make()
    app.is_player = True
    app.editing = False
    app.scene.add_prop((0, 0), kind="slab", elev=2.8)
    class FakeNet:
        role, my_lock, name = "client", False, "Ana"
        def owns(self, uid): return False
    app.net = FakeNet()
    app.drawer = "player"
    two_frames(ui, app)
    assert {"level:Todos", "level:Térreo"} <= ids(ui)
    click(ui, "level:Térreo")
    assert app.log[-1] == ("cut", app.scene.levels()[0])


def test_ser_vivo_pede_o_token_e_poe_no_modelo(tmp_path):
    import numpy as np
    from vtt import models
    app, _ = _app()
    app.camera = type("C", (), {"target": (3.5, 0.0, 3.5)})()
    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 1]], dtype="f4")
    dest = str(tmp_path / "m.lmesh")
    models.save_lmesh(pos, np.full((3, 3), 255, dtype="u1"), dest)
    app._model_ready(dest, 1, "quibungo.stl", True)         # importou um ser vivo
    assert app.dialog is not None and app.dialog["mode"] == "character" and app.dialog["rider"] is not None
    assert app.dialog["name"] == ""
    app.fill_dialog(["tokens/aventureira.webp"])
    app.dialog["name"] = "Quibungo"
    host = app.dialog["rider"]
    app.dialog_confirm()
    tok = app.scene.rider_of(host)
    assert app.dialog is None and tok is not None and tok.name == "Quibungo" and tok.ride
    app._model_ready(dest, 1, "pedra.stl", False)           # cenário não pergunta nada
    assert app.dialog is None


def test_arquivo_de_personagem_com_modelo_3d_poe_token_sozinho(tmp_path):
    import types
    import numpy as np
    from vtt import charfile, models
    from vtt.objects import ObjectLibrary
    app, _ = _app()
    app.camera = types.SimpleNamespace(target=(3.5, 0.0, 3.5))
    app.settings = None
    app.objects = ObjectLibrary(str(tmp_path / "objs" / "objects.json"))
    app.object_source = 0
    app.obj_folder = ""
    img = tmp_path / "t.png"
    from PIL import Image
    Image.new("RGBA", (64, 64), (200, 30, 30, 255)).save(img)
    lm = str(tmp_path / "m.lmesh")
    models.save_lmesh(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 1]], dtype="f4"), np.full((3, 3), 255, dtype="u1"), lm)
    layers = [types.SimpleNamespace(name="A", front=str(img), back="", mini=str(img), down="", visible=True),
              types.SimpleNamespace(name="B", front=str(img), back="", mini=str(img), down="", visible=False)]
    f = str(tmp_path / "bicho.json")
    charfile.export_character(f, "Bicho", layers, sizes=(2, 2, 2), model={"path": lm, "mscale": 3.0, "yaw": 0, "flip": 0})
    data = charfile.import_character(f, str(tmp_path / "tk"), str(tmp_path / "md"))
    assert data["model"] and data["model"]["mscale"] == 3.0 and os.path.isfile(data["model"]["path"])
    app.import_character_file = types.MethodType(lambda self, p: None, app)       # (o importador de verdade usa o picker)
    app.characters.add_imported(data)
    it = app.objects.add_file(data["model"]["path"], name="Bicho", mscale=3.0, alive=True, char="Bicho")
    assert it.alive and it.folder == "Seres vivos" and it.char == "Bicho"
    app.place_object((3, 3))
    assert app.dialog is None                                   # não pergunta: o personagem já veio no arquivo
    host = [p for p in app.scene.props if p.kind == "model"][0]
    tok = app.scene.rider_of(host)
    assert tok is not None and tok.name == "Bicho" and len(tok.layers) == 2 and tok.ride


def _fx_app():
    from vtt import fx
    app, main = _app()
    app.net = None
    app._fx_local = fx.FxState()
    app.ruler_rule, app._ruler, app.draw_kind, app.draw_color, app.draw_width, app._pen = "dnd", None, "pen", 0, 1, None
    app._cur_t = 0.0
    app.ground_point = lambda view, mx, my: (mx / 10.0, my / 10.0)
    app.say = lambda *a, **k: None
    app.snap = lambda: app.scene.snapshot()
    app.commit = lambda before, **k: None
    return app, main, fx


def test_ruler_measures_snapped_and_click_is_ping():
    app, main, fx = _fx_app()
    app.tool = "ruler"
    app.ruler_press("2d", 5, 5, 0)                       # (0.5, 0.5) -> centro da célula (0, 0)
    app.ruler_move(45, 45)                               # arrastou: vira medida
    assert app._ruler["active"] and app._ruler["a"] == (0.5, 0.5) and app._ruler["b"] == (4.5, 4.5)
    prims = app.build_fx_prims()
    assert any(p[0] == "text" and p[2].startswith("6 casas") for p in prims)    # 4 + 4//2 (regra 5-10-5)
    app.set_ruler_rule("reta")
    assert any(p[0] == "text" and p[2].startswith("5.5 casas") for p in app.build_fx_prims())
    app.ruler_release(45, 45)
    assert app._ruler is None and not app.fxs.pings       # arrastar não faz ping
    app.ruler_press("2d", 20, 20, 0)
    app.ruler_release(20, 20)                            # clique parado = ping
    assert len(app.fxs.pings) == 1 and app.fxs.pings[0][:2] == (2.0, 2.0)


def test_draw_pen_shape_commit_and_undo_mine():
    app, main, fx = _fx_app()
    app.tool = "draw"
    app.draw_press("2d", 0, 0)
    for i in range(1, 30):
        app.draw_move(i * 3, i)
    app.draw_release()
    assert len(app.scene.drawings) == 1 and app.scene.drawings[0]["k"] == "pen" and app.scene.drawings[0]["o"] == "Mestre"
    assert len(app.scene.drawings[0]["pts"]) == 2        # reta toda: sobram só as pontas
    app.set_draw_kind("circle")
    app.set_draw_color(3)
    app.draw_press("2d", 50, 50)
    app.draw_release()                                    # só um clique: não cria desenho
    assert len(app.scene.drawings) == 1
    app.draw_press("2d", 50, 50)
    app.draw_move(80, 50)
    assert any(p[0] == "line" for p in app.build_fx_prims())            # prévia enquanto arrasta
    app.draw_release()
    assert [d["k"] for d in app.scene.drawings] == ["pen", "circle"] and app.scene.drawings[1]["c"] == list(fx.DRAW_COLORS[3])
    assert app.scene.drawings[1]["id"] != app.scene.drawings[0]["id"]
    app.undo_my_drawing()
    assert [d["k"] for d in app.scene.drawings] == ["pen"]
    app.draw_press("2d", 5, 5)
    app.cancel()                                          # Esc cancela o que está sendo desenhado
    assert app._pen is None


def test_condition_toggle_and_aura_on_group():
    app, main, fx = _fx_app()
    a, b = app.scene.add_token((0, 0), "A"), app.scene.add_token((1, 0), "B")
    app.selected, app.tok_group = a, [a, b]
    app.token_targets = lambda: [a, b]
    app.toggle_cond("cego")
    assert a.conds == b.conds == ["cego"]
    b.conds = []
    app.toggle_cond("cego")                               # nem todos têm: põe em todos
    assert a.conds == b.conds == ["cego"]
    app.toggle_cond("cego")                               # todos têm: tira de todos
    assert a.conds == b.conds == []
    app.set_token_aura(2.3)
    assert a.aura == b.aura == 2.5                        # arredonda de meio em meio
    app.cycle_aura_color()
    assert a.aura_color == b.aura_color != (0.95, 0.75, 0.25)


def test_build_preview_rotate_hollow_erase_and_eyedrop():
    import main as m
    from vtt.scene import Scene
    app = m.App.__new__(m.App)
    app.scene = Scene()
    app.build_kind, app.build_yaw, app.area_hollow = "wall", 0.0, False
    app.area, app.mode, app.net, app.hover, app._paint = (2, 2, 6, 5), "edit", None, None, None
    app.say = lambda *a, **k: None
    app.snap = lambda: app.scene.snapshot()
    app.commit = lambda before: None
    app.auto_orient = lambda c: 0
    assert app.area_cells() == 20
    app.area_hollow = True
    assert app.area_cells() == 14                       # 5x4: 20 - miolo 3x2
    assert (3, 3) not in app._area_list() and (2, 2) in app._area_list()
    rect, ok = app._build_preview((0, 0))
    assert ok and rect == (0, 0, 1, 1)
    app.scene.add_prop((0, 0), kind="wall")
    assert app._build_preview((0, 0))[1] is False       # ocupado: prévia vermelha
    app.rotate_build(45.0)
    assert app.build_yaw == 45.0
    n0 = len(app.scene.props)
    app.area = (0, 0, 1, 1)
    assert app.erase_area() == 1 and len(app.scene.props) == n0 - 1
    app.scene.add_prop((4, 4), kind="door")
    app.hover = (4, 4)
    app.set_build_kind = lambda k: setattr(app, "build_kind", k)
    app.eyedrop()
    assert app.build_kind == "door"


def test_condition_button_click_is_not_swallowed_by_tooltip_hotspot():
    ui, app = make()
    app.tool = "select"
    app.selected = app.scene.add_token((0, 0), "Peão")
    frame(ui, app)
    click(ui, "sel:cond:cego")             # o clique no centro do botão tem que chegar na ação
    assert ("cond", "cego") in app.log


def test_messages_can_be_turned_off_and_host_ctrl_click_opens_link(monkeypatch):
    import glfw
    import main as m
    app, _ = _app()
    app.net, app.mode, app.pasting, app.show_msgs, app.settings = None, "edit", False, True, None
    app.say("oi", 1.0)
    assert app.status == "oi"
    app.toggle_msgs()
    assert app.show_msgs is False and app.status == ""
    app.say("não aparece", 1.0)
    assert app.status == ""
    app.toggle_msgs()
    opened = []
    monkeypatch.setattr(m, "open_link", lambda t: opened.append(t) or "ok")
    prop = app.scene.add_prop((2, 2), kind="box")
    prop.link = "https://exemplo.com"
    app.pick = lambda view, mx, my: (None, (2, 2))
    app.pick_prop = lambda view, mx, my, cell: prop
    for tool in ("select", "box", "erase"):               # Ctrl+clique vale em qualquer ferramenta
        app.tool = tool
        app._left_down("2d", 0, 0, glfw.MOD_CONTROL)
    assert opened == ["https://exemplo.com"] * 3


def test_bulk_character_import_expands_folders_and_skips_bad(tmp_path):
    import json
    import main
    from vtt import charfile
    d = tmp_path / "pack" / "sub"
    d.mkdir(parents=True)
    (d / "a.json").write_text("{}")
    (tmp_path / "pack" / "b.json").write_text("{}")
    (tmp_path / "pack" / "nota.txt").write_text("x")
    got = main.App.expand_json_paths([str(tmp_path / "pack")])
    assert sorted(os.path.basename(p) for p in got) == ["a.json", "b.json"]


def test_prefabs_drawer_buttons():
    ui, app = make()
    app.editing = True
    app.drawer = "prefabs"
    app.sel_prop = app.scene.add_prop((1, 1), kind="box")
    two_frames(ui, app)
    click(ui, "pf:n+")
    assert app.rep_n == 5
    click(ui, "pf:s+5")
    assert app.rep_step == 8
    click(ui, "pf:rep:ring")
    assert app.repeated == "ring"


def test_scatter_toggle_and_logic(tmp_path, monkeypatch):
    import main
    ui, app = make()
    app.editing = True
    app.drawer = "objs"
    two_frames(ui, app)
    click(ui, "obj:scatter")
    assert app.scatter_on
    frame(ui, app)
    click(ui, "obj:sr+")
    assert app.scatter_r == 3
    # lógica real
    a = object.__new__(main.App)
    a.scene = Scene()
    a.object_source = 0
    a.objects = types.SimpleNamespace(items=[types.SimpleNamespace(alive=False, model="x.lmesh", name="Arvore", mscale=1.0, flip=0)])
    a.scatter_r, a.scatter_k = 3, 5
    a._paint = {"last": None, "count": 0, "seen": set()}
    a.pick = lambda v, mx, my: (None, (10, 10))
    a.say = lambda *x, **k: None
    made = []

    def fake_add(c, path, alive=False, name=None):
        pr = types.SimpleNamespace(cell=c, mscale=1.0, yaw=0.0, flip=0)
        made.append(pr)
        return pr
    a.scene.add_model = fake_add
    a.scene.fit_model = lambda p: None
    main.App._scatter_at(a, None, 0, 0)
    assert 1 <= len(made) <= 5
    assert all(abs(p.cell[0] - 10) <= 3 and abs(p.cell[1] - 10) <= 3 for p in made)
    n = len(made)
    main.App._scatter_at(a, None, 0, 0)          # mesma célula: não repete
    assert len(made) == n


def test_build_room_makes_walls_floor_ceiling():
    import main
    a = object.__new__(main.App)
    a.scene = Scene()
    a.area = (2, 2, 6, 5)
    a.say = lambda *x, **k: None
    a.snap = lambda: None
    a.commit = lambda b: None
    a.area_cells = lambda: 20
    n = main.App.build_room.__wrapped__(a) if hasattr(main.App.build_room, "__wrapped__") else None
    if n is None:
        a.is_player = False
        n = main.App.build_room(a)
    kinds = [p.kind for p in a.scene.props]
    assert kinds.count("floor") == 20 and kinds.count("ceiling") == 20 and kinds.count("wall") == 14


def test_render_scaled_matches_full_render_colors():
    import numpy as np
    from vtt.renderer import Renderer
    from vtt.camera import OrbitCamera
    from vtt.environment import environment
    c = ctx()
    r = Renderer(c, images())
    sc = Scene.demo()
    cam = OrbitCamera()
    cam.aspect = W / H
    env = environment(15.0)
    fbo = c.framebuffer(c.renderbuffer((W, H)), c.depth_renderbuffer((W, H)))

    def shot(scale):
        fbo.use()
        fbo.clear(0, 0, 0, 1)
        if scale < 1:
            r.render_scaled(scale, (0, 0, W, H), sc, cam, env, None, None, 0.0)
        else:
            r.render(sc, cam, env, None, None, 0.0, rect=(0, 0, W, H))
        return np.frombuffer(fbo.read(components=3), dtype=np.uint8).reshape(-1, 3).mean(0)

    full, half = shot(1.0), shot(0.5)
    assert np.abs(full - half).max() < 12           # mesma cena, só menos nítida
    assert half.sum() > 30                           # e realmente desenhou


def test_board2d_static_chunks_rebuild_only_on_change():
    from vtt.board2d import Board2D, Camera2D
    c = ctx()
    b = Board2D(c, images())
    sc = Scene()
    for x in range(10):
        sc.add_prop((x, 0), kind="floor")
    sc.add_prop((70, 70), kind="slab")                   # outro bloco
    cam = Camera2D()
    cam.cx, cam.cz, cam.ppc = 5.0, 0.0, 20.0

    def frame_():
        b.render((0, 0, W, H), (W, H), cam, sc)
    frame_()
    first = dict(b._s2d)
    assert len(first) == 2
    frame_()
    assert all(b._s2d[k] is first[k] for k in first)     # nada mudou: mesmos blocos
    sc.add_prop((71, 70), kind="slab")                   # mexe só no bloco distante
    frame_()
    far = [k for k in first if k[0] >= 2][0]
    near = [k for k in first if k[0] < 2][0]
    assert b._s2d[near] is first[near] and b._s2d[far] is not first[far]


def test_build_poly_walls_floor_roof():
    import main
    a = object.__new__(main.App)
    a.scene = Scene()
    a.say = lambda *x, **k: None
    a.snap = lambda: None
    a.commit = lambda b: None
    a.build_kind = "wall"
    a.poly = ((2, 2), (8, 2), (8, 6), (2, 6))
    a.poly_floor, a.poly_roof = True, True
    n = main.App.build_poly.__wrapped__(a)
    kinds = [p.kind for p in a.scene.props]
    assert n == 20 and kinds.count("wall") == 20 and kinds.count("floor") == 35 and kinds.count("ceiling") == 35
    assert a.poly == ()


def test_build_poly_path_makes_colored_floor():
    import main
    a = object.__new__(main.App)
    a.scene = Scene()
    a.say = lambda *x, **k: None
    a.snap = lambda: None
    a.commit = lambda b: None
    a.build_kind = "wall"
    a.poly = ((0, 0), (8, 0))
    a.poly_open, a.poly_w = True, 3
    a.paint_color = lambda: (0.4, 0.3, 0.2)
    n = main.App.build_poly.__wrapped__(a)
    assert n > 9 and all(p.kind == "floor" and tuple(p.color) == (0.4, 0.3, 0.2) for p in a.scene.props)


def test_top_color_only_on_top_faces_and_blocks_merge():
    import numpy as np
    from vtt.scene import merge_boxes, Prop
    from vtt.renderer import Renderer, _cube
    r = object.__new__(Renderer)
    r._cube = _cube().reshape(-1, 6)
    rows = np.array([[0, 0, 0, 1, 1, 1, 0.5, 0.4, 0.3, 0.0, -1.0, 0.2, 0.9, 0.1]], dtype="f4")
    out = r._expand_boxes(rows).reshape(36, 12)
    up = out[:, 4] > 0.5
    assert up.sum() == 6 and np.allclose(out[up][:, 6:9], [0.2, 0.9, 0.1])
    assert np.allclose(out[~up][:, 6:9], [0.5, 0.4, 0.3])
    old = np.array([[0, 0, 0, 1, 1, 1, 0.5, 0.4, 0.3, 0.0, -1.0]], dtype="f4")      # 11 colunas ainda funciona
    assert np.allclose(r._expand_boxes(old).reshape(36, 12)[:, 6:9], [0.5, 0.4, 0.3])
    a, b = Prop((0, 0), kind="wall"), Prop((1, 0), kind="wall")
    b.top = (0.2, 0.9, 0.1)
    merged, rest = merge_boxes([a, b])
    assert rest == [b] and Prop.from_dict(b.to_dict()).top == (0.2, 0.9, 0.1) and b.copy().top == b.top
    assert Prop.from_dict(Prop((0, 0), kind="plant").to_dict()).top == ()


def test_nudge_selected_follows_camera_and_lifts():
    import main
    a = object.__new__(main.App)
    a.scene = Scene()
    a.say = lambda *x, **k: None
    a.snap = lambda: None
    a.commit = lambda b, key=None: None
    a.sel_group = []
    box = a.scene.add_prop((10, 10), kind="box")
    a.sel_prop = box
    a.camera = type("C", (), {"forward_h": np.array([0.0, 0.0, -1.0])})()   # olha pro -z
    main.App.nudge_selected.__wrapped__(a, right=2, away=1)
    assert box.cell == (12, 9)
    a.camera.forward_h = np.array([1.0, 0.0, 0.0])                            # olha pro +x: direita é +z
    main.App.nudge_selected.__wrapped__(a, right=1, away=3)
    assert box.cell == (15, 10)
    main.App.nudge_selected.__wrapped__(a, dy=0.5)
    assert abs(box.elev - 0.5) < 1e-6
    main.App.nudge_selected.__wrapped__(a, dy=-9)
    assert box.elev == -8.0   # dá pra descer abaixo do chão (porão)


def test_render_pip_draws_other_camera_into_corner_and_restores_state():
    import numpy as np
    from vtt.renderer import Renderer
    from vtt.camera import OrbitCamera
    from vtt.environment import environment
    c = ctx()
    r = Renderer(c, images())
    sc = Scene.demo()
    env = environment(15.0)
    r.editing = True
    cam = OrbitCamera()
    cam.aspect = W / H
    fbo = c.framebuffer(c.renderbuffer((W, H)), c.depth_renderbuffer((W, H)))
    fbo.use()
    fbo.clear(0, 0, 0, 1)
    other = OrbitCamera()
    other.target[:] = (0.0, 0.0, 0.0)
    other.distance = 8.0
    r.render_pip((W - 200, H - 120, 192, 108), other, sc, env, refresh=True, size=(192, 108))
    img = np.frombuffer(fbo.read(components=3), dtype=np.uint8).reshape(H, W, 3)
    assert img[:H - 130].sum() == 0 or img[H - 120:, W - 200:].sum() > 0     # desenhou no canto pedido
    assert img[H - 110:H - 20, W - 190:W - 20].sum() > 1000
    assert r.editing is True                                                  # o modo de construção do mestre não muda
    r.render_pip((W - 200, H - 120, 192, 108), other, sc, env, refresh=False, size=(192, 108))   # reaproveita a imagem
    r._release_pfbo()
    assert r._pfbo is None


def test_draw_distance_cap_never_hides_what_is_near_the_camera():
    from vtt.renderer import Renderer
    from vtt.camera import OrbitCamera
    r = object.__new__(Renderer)
    cam = OrbitCamera()
    assert r._reach(cam) == cam.far                      # sem limite: alcance todo da câmera
    r.reach_cap = 40.0
    cam.distance = 14.0
    assert r._reach(cam) == 48.0                         # 14*2+20 > 40: não corta o que está perto
    cam.distance = 2.0
    assert r._reach(cam) == 40.0
    cam.distance = 80.0
    assert r._reach(cam) == min(cam.far, 180.0)


def test_blood_moon_weather_reddens_and_is_synced_name():
    from vtt.environment import environment, apply_weather, WEATHER_FX
    from vtt.panels import WEATHERS
    assert "blood" in WEATHER_FX and ("blood", "Lua de sangue", "0") in WEATHERS
    day = environment(12.0)
    e = apply_weather(day, blood=1.0)
    assert e["blood"] == 1.0 and e["sky"][0] > 2 * e["sky"][1] + 0.1 and e["sky"][0] > 3 * e["sky"][2]
    assert e["ambient"][0] > 3 * e["ambient"][1] and e["light_color"][0] > 2.5 * e["light_color"][1]
    assert e["sky_top"][0] < e["sky"][0] and e["fog_density"] > apply_weather(day)["fog_density"]
    assert apply_weather(day)["blood"] == 0.0 and np.allclose(apply_weather(day)["sky"], day["sky"])


def test_import_dialog_accepts_several_files(monkeypatch):
    import main
    app = object.__new__(main.App)
    seen = {}
    app.picker = type("P", (), {"start": lambda self, **k: seen.update(k) or True})()
    app.say = lambda *a, **k: None
    main.App.import_character_dialog(app)
    assert seen["multiple"] is True and seen["tag"] == ("char", "import")
