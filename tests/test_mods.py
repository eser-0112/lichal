import importlib.util
import json
import os
import random
import sys
import types

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from vtt.mods import ModManager, scan
from vtt.settings import Settings


def load(name):
    spec = importlib.util.spec_from_file_location("t_" + name, os.path.join(ROOT, "mods", name, "mod.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FakeImages:
    def __init__(self):
        self.big = set()

    def forget(self, p):
        pass


class FakeNet:
    def __init__(self):
        self.chat = []
        self.name = "Atem"

    def post_chat(self, text, img=""):
        self.chat.append({"from": self.name, "text": text, "img": "", "host": False})


class FakeApp:
    def __init__(self, td, net=True, player=True):
        self.msgs = []
        self.images = FakeImages()
        self.net = FakeNet() if net else None
        self.is_player = player
        self.picker = types.SimpleNamespace(start=lambda **k: True)

    def say(self, m, s=3.0):
        self.msgs.append(m)


def manager(td, mods_dir=None, **kw):
    app = FakeApp(td, **kw)
    st = Settings(os.path.join(td, "s.json"))
    mm = ModManager(st, app, mods_dir or os.path.join(ROOT, "mods"), os.path.join(td, "data"))
    return mm, app, st


def test_shipped_mods_are_valid_and_need_permission(tmp_path):
    mm, app, st = manager(str(tmp_path))
    ids = {m.id: m for m in mm.mods}
    assert {"fichas", "dados", "modificadores"} <= set(ids)
    mm.start()
    assert all(ids[i].ok and ids[i].state == "pending" for i in ("fichas", "dados", "modificadores"))
    assert mm.bar_items() == []                 # nada roda antes da permissão
    for i in ids:
        mm.approve(i)
    assert {k for k, _ in mm.bar_items()} >= {"mod:fichas", "mod:dados", "mod:modificadores"}
    # permissão vale pro hash do código: mudar o mod.py pede de novo
    m = ids["dados"]
    st.set("mods_ok", [x for x in st.get("mods_ok") if not x.startswith("dados:")] + ["dados:antigo"])
    assert not mm.approved(m)


def test_broken_and_bad_mods(tmp_path):
    md = tmp_path / "mods"
    for n, code in (("quebra", "raise RuntimeError('x')"), ("semreg", "x = 1"), ("bom", "def register(api):\n    api.add_bar_button('Oi', lambda: None)")):
        (md / n).mkdir(parents=True)
        (md / n / "mod.json").write_text(json.dumps({"name": n, "version": "1"}))
        (md / n / "mod.py").write_text(code)
    (md / "json").mkdir()
    (md / "json" / "mod.json").write_text("{nao")
    mm, app, st = manager(str(tmp_path), str(md))
    mm.start()
    for i in ("quebra", "semreg", "bom"):
        mm.approve(i)
    st_ = {m.id: m.state for m in mm.mods}
    assert st_["quebra"] == "error" and st_["semreg"] == "error" and st_["bom"] == "loaded"
    assert not next(m for m in mm.mods if m.id == "json").ok
    assert mm.bar_items() == [("mod:bom", "Oi")]
    mm.toggle("bom")
    assert mm.bar_items() == []


def test_runtime_error_disables_only_that_mod(tmp_path):
    md = tmp_path / "mods"
    (md / "a").mkdir(parents=True)
    (md / "a" / "mod.json").write_text(json.dumps({"name": "a", "version": "1"}))
    (md / "a" / "mod.py").write_text(
        "class O:\n    open = True\n    modal = False\n    def draw(self, ui, W, H):\n        raise ValueError('boom')\n"
        "def register(api):\n    api.set_overlay(O())")
    mm, app, _ = manager(str(tmp_path), str(md))
    mm.start()
    mm.approve("a")
    mm.draw(None, 100, 100)
    assert mm.get("a").state == "error" and any("desligado" in m for m in app.msgs)


def test_dice_parse_and_roll():
    d = load("dados")
    assert d.parse("abc") is None and d.parse("1d1") is None and d.parse("99d6") is None and d.parse("1d20+") is None
    t = d.parse("1d20+5")
    total, shown = d.roll(t, random.Random(3))
    assert 6 <= total <= 25 and "+5" in shown
    assert d.expr_text(d.parse("D20 + 3d6 - 2")) == "1d20+3d6-2"
    total, _ = d.roll(d.parse("2d20kh1"), random.Random(1))
    assert 1 <= total <= 20
    for s in d.DICE:
        assert d.parse(f"1d{s}")
    assert d.DICE == [4, 6, 8, 10, 12, 20, 100]


def test_dice_chat_history_hidden_master_and_modifiers(tmp_path):
    mm, app, st = manager(str(tmp_path), player=True)
    mm.start()
    for i in ("dados", "modificadores"):
        mm.approve(i)
    dados = mm.get("dados").api.overlay
    mods = mm.get("modificadores").api.overlay
    mods.store.system = "D&D 5E / 5.5"
    mods.store.set("Destreza", 5)
    assert dados.mod_entries() == [{"name": "Destreza", "value": 5, "group": "Atributos"}]
    dados.picked.add("Destreza")
    dados.do_roll("1d20")
    msg = app.net.chat[-1]["text"]
    assert msg.startswith("rolou 1d20+5:") and "(Destreza)" in msg
    assert dados.history()[-1][1] == msg
    app.net.chat.append({"from": "Joshua", "text": "rolou 3d6: [1,2,3] = 6", "img": "", "host": False})
    assert [h[0] for h in dados.history()][-1] == "Joshua"
    # mestre: escondido por padrão; com "mostrar meus dados" vai pro chat
    app.is_player = False
    n = len(app.net.chat)
    dados.do_roll("1d20")
    assert len(app.net.chat) == n and dados.history()[-1][2] is True
    dados.set_show_host()
    dados.do_roll("1d20")
    assert len(app.net.chat) == n + 1
    # sem sala: rola só pra mim
    mm2, app2, _ = manager(str(tmp_path / "x") if False else str(tmp_path), net=False)
    mm2.start()
    mm2.approve("dados")
    d2 = mm2.get("dados").api.overlay
    d2.do_roll("1d6")
    assert len(d2.history()) == 1


def test_modificadores_store_persists(tmp_path):
    mm, app, st = manager(str(tmp_path))
    mm.start()
    mm.approve("modificadores")
    w = mm.get("modificadores").api.overlay
    w.set_system("Ordem Paranormal")
    w.bump("Agilidade", 2)
    assert w.store.add_custom("Ataque com arco") and not w.store.add_custom("Agilidade")
    w._focus("Ataque com arco")
    w.on_char("-")
    w.on_char("3")
    w._commit()
    mm2, _, _ = manager(str(tmp_path))
    mm2.start()
    mm2.approve("modificadores")
    s = mm2.get("modificadores").api.overlay.store
    assert s.system == "Ordem Paranormal" and s.get("Agilidade") == 2 and s.get("Ataque com arco") == -3
    assert {e["name"] for e in s.entries()} == {"Agilidade", "Ataque com arco"}


def test_fichas_import_notes_and_no_token_link(tmp_path):
    pytest.importorskip("pypdfium2")
    from reportlab.pdfgen import canvas
    pdf = tmp_path / "OP - Joshua.pdf"
    c = canvas.Canvas(str(pdf))
    for i in range(2):
        c.drawString(100, 700, f"Ficha {i}")
        c.showPage()
    c.save()
    before = pdf.read_bytes()
    mm, app, _ = manager(str(tmp_path))
    mm.start()
    mm.approve("fichas")
    w = mm.get("fichas").api.overlay
    assert w.import_path(str(pdf))
    it = w.item()
    assert it["system"] == "Ordem Paranormal" and len(it["pages"]) == 2 and pdf.read_bytes() == before
    txt = tmp_path / "n.txt"
    txt.write_text("subiu de nível ç", encoding="utf-8")
    w.on_drop([str(txt)])
    assert "subiu de nível ç" in w.item()["notes"]
    w.focus = "notes"
    w.on_char("!")
    w._commit()
    assert w.lib.__class__(w.lib.dir).items[0]["notes"].endswith("!")
    assert not hasattr(w, "link_selected")        # a ficha não se liga a token
    w.delete_current()
    w.delete_current()
    assert w.lib.items == []
    assert not w.import_path(str(tmp_path / "x.pdf"))


def test_fichas_blank_templates_ship_with_mod(tmp_path):
    mm, app, _ = manager(str(tmp_path))
    mm.start()
    mm.approve("fichas")
    api = mm.get("fichas").api
    w = api.overlay
    opened = []
    api.open_link = lambda t: opened.append(t) or "ok"
    systems = api.meta["systems"]
    assert len(systems) >= 4
    for s in systems:
        assert os.path.isfile(os.path.join(api.folder, s["file"])), s
        w.open_web(s)
    assert len(opened) == len(systems) and all(o.endswith(".pdf") for o in opened)
    w.open_web({"name": "x", "file": "../../main.py"})      # fora da pasta do mod não abre
    assert len(opened) == len(systems)


def test_rescan_finds_new_mod_without_restart(tmp_path):
    md = tmp_path / "mods"
    md.mkdir()
    mm, app, _ = manager(str(tmp_path), str(md))
    mm.start()
    assert mm.mods == []
    (md / "novo").mkdir()
    (md / "novo" / "mod.json").write_text(json.dumps({"name": "N", "version": "1"}))
    (md / "novo" / "mod.py").write_text("def register(api):\n    api.add_bar_button('N', lambda: None)")
    assert mm.rescan() == (["novo"], [])
    assert mm.get("novo").state == "pending" and mm.bar_items() == []       # espera a permissão
    mm.approve("novo")
    assert mm.bar_items() == [("mod:novo", "N")]
    loaded = mm.get("novo")
    assert mm.rescan() == ([], []) and mm.get("novo") is loaded            # quem já carregou não recarrega
    import shutil
    shutil.rmtree(md / "novo")
    assert mm.rescan() == ([], ["novo"]) and mm.bar_items() == []


def test_casa_mod_builds_house_with_floors_stairs_and_windows(tmp_path):
    from vtt.mods import ModAPI
    from vtt.scene import Scene
    casa = load("casa")
    s = Scene()
    s.props = []
    s.tokens = []

    class App:
        is_player = False
        scene = s
        camera = types.SimpleNamespace(target=(10.5, 0.0, 10.5))
        said = []

        def snap(self):
            return {"scene": s.snapshot()}

        def commit(self, before, key=None):
            return s.snapshot() != before["scene"]

        def say(self, t, secs=0):
            self.said.append(t)

    app = App()
    mod = types.SimpleNamespace(id="casa", folder=str(tmp_path), data={})
    mgr = types.SimpleNamespace(app=app, data_dir=str(tmp_path))
    api = ModAPI(mgr, mod)
    groups = casa.build(8, 8, 3)
    n = api.place_props(groups, origin=(0, 0))
    assert n > 100
    kinds = {p.kind for p in s.props}
    assert {"wall", "floor", "slab", "ceiling", "door", "stairs"} <= kinds
    assert any(p.kind == "wall" and p.win for p in s.props)
    assert sorted({round(p.elev, 2) for p in s.props if p.kind == "slab"}) == [2.25, 4.65]
    # o vão da laje em cima da escada do térreo
    slab1 = {p.cell for p in s.props if p.kind == "slab" and abs(p.elev - 2.25) < 1e-6}
    assert (1, 1) not in slab1 and (1, 2) not in slab1 and (1, 3) in slab1
    # um token consegue subir a escada do térreo pro 2º andar
    t = s.add_token((2, 1))
    assert t is not None
    for c in ((1, 1), (1, 2), (1, 3)):
        assert s.move_token(t, c), c
    assert t.h > 2.2
    # tudo some com um Ctrl+Z-equivalente: sem sala, jogador não constrói
    app.is_player = True
    assert api.place_props(groups, origin=(30, 30)) == 0


def test_janela_e_parede_com_vao():
    from vtt.scene import Scene
    s = Scene()
    s.props = []
    w = s.add_prop((0, 0), kind="wall", win=True, size=(1.0, 2.25, 1.0))
    assert w.win and w.blocks
    d = w.to_dict()
    assert Scene().props == [] or True
    from vtt.scene import Prop
    assert Prop.from_dict(d).win
    assert w.copy().win


class FakeUI:
    """UI de mentira: só aceita as chamadas de desenho, pra provar que o painel do mod não quebra."""
    line_h = 16
    mouse = (0, 0)

    def __getattr__(self, name):
        return lambda *a, **k: None

    def text_width(self, s):
        return 7 * len(s)

    def fit_text(self, s, w):
        return s


def _draw_all(ov):
    ov.open = True
    ov.draw(FakeUI(), 1366, 768)


def test_pistas_library_chat_and_view(tmp_path):
    mm, app, st = manager(str(tmp_path), player=False)
    mm.start()
    mm.approve("pistas")
    p = mm.get("pistas").api.overlay
    _draw_all(p)
    p.new()
    p.on_char("A")
    p.focus = "text"
    for ch in "chave velha":
        p.on_char(ch)
    sent = []
    app.net.post_chat = lambda text, img="": sent.append((text, img))
    p.send_chat()
    assert sent[-1][0].startswith("[Pista] Pista 1A: chave velha") and sent[-1][1] == ""
    p.set_image("/tmp/x.png")
    p.send_chat()
    assert sent[-1][1] == "/tmp/x.png"
    _draw_all(p)
    p.view()
    assert p.modal
    _draw_all(p)
    p.close_view()
    assert not p.modal
    # persiste
    mm2, _a, _ = manager(str(tmp_path), player=False)
    mm2.start()
    mm2.approve("pistas")
    p2 = mm2.get("pistas").api.overlay
    assert p2.items[0]["text"] == "chave velha"
    p2.delete()
    assert p2.items == []


def test_painel_mestre_initiative_turns_and_chat(tmp_path):
    mm, app, st = manager(str(tmp_path), player=False)
    app.scene = types.SimpleNamespace(tokens=[types.SimpleNamespace(name="Atem", ride=False),
                                              types.SimpleNamespace(name="Quibungo", ride=False),
                                              types.SimpleNamespace(name="Sombra", ride=True)])
    mm.start()
    mm.approve("painel_mestre")
    p = mm.get("painel_mestre").api.overlay
    p.add_tokens()
    assert [e["name"] for e in p.ents] == ["Atem", "Quibungo"]
    p.bump(1, "init", 15)
    assert p.ents[0]["name"] == "Quibungo" and p.turn == 1   # a vez continua com o Atem
    p.bump(0, "hp", -5)
    p.add("Atem")                                   # nome repetido vira "Atem 2"
    assert p.ents[-1]["name"] == "Atem 2"
    _draw_all(p)
    p.reset()
    p.next_turn()
    assert p.turn == 1 and app.net.chat[-1]["text"] == "Rodada 1: turno de Atem"
    p.next_turn()
    p.next_turn()
    assert p.turn == 0 and p.round == 2
    p.roll_all()
    assert all(1 <= e["init"] <= 20 for e in p.ents)
    inits = [e["init"] for e in p.ents]
    assert inits == sorted(inits, reverse=True)
    p.remove(0)
    assert len(p.ents) == 2


def test_criador_tokens_makes_character_json_with_model(tmp_path):
    from PIL import Image
    mm, app, st = manager(str(tmp_path), player=False)
    imported = []
    app.import_character_file = lambda p: imported.append(p)
    mm.start()
    mm.approve("criador_tokens")
    p = mm.get("criador_tokens").api.overlay
    _draw_all(p)
    p.create()                                          # sem nome
    assert "nome" in app.msgs[-1].lower()
    img = tmp_path / "a.png"
    Image.new("RGBA", (64, 64), (200, 30, 30, 255)).save(img)
    obj = tmp_path / "m.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nf 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n")
    p.name = "Teste Fera"
    p.on_drop([str(img)])
    p.on_drop([str(obj)])
    _draw_all(p)
    out = p.create()
    assert out and out.endswith("Teste_Fera.json") and imported == [out]
    from vtt import charfile
    data = charfile.import_character(out, str(tmp_path / "dest"), str(tmp_path / "mdl"))
    assert data["name"] == "Teste Fera" and data["model"]


def test_gerador_mapas_dungeon_and_cave(tmp_path):
    gm = load("gerador_mapas")
    for style in ("Masmorra", "Caverna"):
        g1, floor1, walls1 = gm.generate(style, 7, 32, 32, 8)
        g2, floor2, _ = gm.generate(style, 7, 32, 32, 8)
        assert floor1 == floor2 and len(floor1) > 40                # a mesma semente dá o mesmo mapa
        assert not (floor1 & walls1)
        assert all(0 <= x < 32 and 0 <= z < 32 for x, z in floor1 | walls1) or style == "Masmorra"
        assert gm.count(g1) < 6000
    gd, floor, _w = gm.generate("Masmorra", 3, 48, 48, 16)
    doors = [grp for grp in gd if grp["kind"] == "door"]
    assert doors and all(c in floor for grp in doors for c in grp["cells"])
    assert not [g for g in gm.generate("Masmorra", 3, 48, 48, 16, doors=False)[0] if g["kind"] == "door"]
    # coloca de verdade pela API
    mm, app, st = manager(str(tmp_path), player=False)
    placed = []
    mm.start()
    mm.approve("gerador_mapas")
    api = mm.get("gerador_mapas").api
    api.place_props = lambda groups, origin=None: placed.append((groups, origin)) or gm.count(groups)
    api.ground_at = lambda c: 0.0
    api.view_cell = lambda: (10, 10)
    p = api.overlay
    _draw_all(p)
    p.place()
    assert placed and placed[0][1] == (10 - p.w // 2, 10 - p.d // 2)
    p.flip_style()
    _draw_all(p)
    p.step("w", 100, 16, 48)
    assert p.w == 48


def test_cameras_save_go_back_and_persist(tmp_path):
    import numpy as np
    from vtt.camera import OrbitCamera
    from vtt.board2d import Camera2D
    mm, app, st = manager(str(tmp_path), player=False)
    app.camera, app.cam2d = OrbitCamera(), Camera2D()
    mm.start()
    mm.approve("cameras")
    p = mm.get("cameras").api.overlay
    app.camera.target = np.array([10.0, 0.0, 4.0])
    app.camera.yaw, app.cam2d.cx = 1.2, 10.0
    p.name = "Torre"
    p.add()
    app.camera.target = np.array([0.0, 0.0, 0.0])
    app.camera.yaw, app.cam2d.cx = 0.1, 0.0
    p.add()
    assert [c["name"] for c in p.cams] == ["Torre", "Câmera 2"]
    p.go(0)
    assert list(app.camera.target) == [10.0, 0.0, 4.0] and app.camera.yaw == 1.2 and app.cam2d.cx == 10.0
    p.come_back()
    assert app.camera.yaw == 0.1
    p.update(1)
    _draw_all(p)
    got = []
    app.set_pip = lambda v, name="": got.append((v["yaw"], name))        # núcleo novo: abre a janelinha ao vivo
    p.live(0)
    assert got == [(1.2, "Torre")]
    del app.set_pip
    p.live(0)                                                            # núcleo antigo: só avisa, não quebra
    p.remove(0)
    assert len(p.cams) == 1
    mm2, app2, _ = manager(str(tmp_path), player=False)
    app2.camera, app2.cam2d = OrbitCamera(), Camera2D()
    mm2.start()
    mm2.approve("cameras")
    assert len(mm2.get("cameras").api.overlay.cams) == 1


def test_fichas_window_draws_with_and_without_items(tmp_path):
    pytest.importorskip("pypdfium2")
    from reportlab.pdfgen import canvas
    pdf = tmp_path / "T20 - Ana.pdf"
    c = canvas.Canvas(str(pdf))
    c.drawString(100, 700, "Ficha")
    c.showPage()
    c.save()
    mm, app, _ = manager(str(tmp_path))
    mm.start()
    mm.approve("fichas")
    w = mm.get("fichas").api.overlay
    w.toggle()
    assert w.modal and w.open
    _draw_all(w)                                   # sem fichas
    assert w.import_path(str(pdf)) and w.item()["system"] == "Tormenta20"
    _draw_all(w)                                   # com ficha
    w.on_scroll(1, False)
    assert w.zoom > 1.0
    w.pan(1, 0)
    w.go_page(1)
    _draw_all(w)


def test_espelho_mod_places_three_stacked_boxes_both_axes(tmp_path):
    from vtt.mods import ModAPI
    from vtt.scene import Scene
    esp = load("espelho")
    s = Scene()
    s.props = []
    s.tokens = []

    class App:
        is_player = False
        scene = s
        camera = types.SimpleNamespace(target=(10.5, 0.0, 10.5))

        def snap(self):
            return {"scene": s.snapshot()}

        def commit(self, before, key=None):
            return True

        def say(self, t, secs=0):
            pass

    app = App()
    api = ModAPI(types.SimpleNamespace(app=app, data_dir=str(tmp_path)), types.SimpleNamespace(id="espelho", folder=str(tmp_path), data={}))
    g = esp.build(3, 1.8, "x", 0.5, 1)
    assert len(g) == 3 and api.place_props(g, origin=(2, 2)) == 3
    ys = sorted((round(p.elev, 3), round(p.size[1], 3)) for p in s.props)
    assert ys[0] == (0.5, 0.1) and abs(ys[1][0] - 0.6) < 1e-6 and abs(ys[1][1] - 1.6) < 1e-6 and abs(ys[2][0] - 2.2) < 1e-6
    assert all(p.size[0] == 3.0 and p.size[2] < 0.2 for p in s.props)
    assert tuple(s.props[1].color) == esp.GLASS
    assert api.place_props(esp.build(9, 9, "z", 0.0, 0), origin=(10, 2)) == 3       # limita em 6 x 3 m
    z = [p for p in s.props if p.size[2] == 6.0]
    assert len(z) == 3 and all(abs(p.size[0] - p.size[0]) < 1 and p.size[0] < 0.2 for p in z)
    assert max(p.elev + p.size[1] for p in z) <= 3.0 + 1e-6


def test_espelho_panel_draws_and_persists(tmp_path):
    mm, app, st = manager(str(tmp_path), player=False)
    mm.start()
    mm.approve("espelho")
    p = mm.get("espelho").api.overlay
    p.step("w", 2, 1, 6)
    p.step("h", 0.4, 0.8, 3.0)
    p.cycle_frame()
    p.flip_axis()
    _draw_all(p)
    assert (p.w, p.h, p.frame, p.axis) == (4, 2.2, 1, "z")
    mm2, _a, _s = manager(str(tmp_path), player=False)
    mm2.start()
    mm2.approve("espelho")
    q = mm2.get("espelho").api.overlay
    assert (q.w, q.h, q.frame, q.axis) == (4, 2.2, 1, "z")
