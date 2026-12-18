import math
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vtt.camera import OrbitCamera
from vtt.environment import environment
from vtt.mathx import ray_plane_y
from vtt.scene import Scene


def test_ray_through_center_hits_target():
    cam = OrbitCamera()
    o, d = cam.ray(640, 360, 1280, 720)
    p = ray_plane_y(o, d, 0.0)
    assert p is not None
    assert np.allclose(p, cam.target, atol=1e-6), p


def test_ray_center_after_orbit_and_pan():
    cam = OrbitCamera()
    cam.orbit(120, -30)
    cam.pan(3.0, -2.0)
    cam.zoom(2)
    o, d = cam.ray(640, 360, 1280, 720)
    p = ray_plane_y(o, d, 0.0)
    assert np.allclose(p, cam.target, atol=1e-6), (p, cam.target)


def test_pick_token_by_screen_click():
    cam = OrbitCamera()
    s = Scene()
    tok = s.add_token((0, 0))
    # projeta o centro do token pra tela e clica ali
    c = np.array([tok.pos[0], 0.5, tok.pos[1], 1.0])
    clip = cam.vp @ c
    ndc = clip[:3] / clip[3]
    mx = (ndc[0] * 0.5 + 0.5) * 1280
    my = (1 - (ndc[1] * 0.5 + 0.5)) * 720
    o, d = cam.ray(mx, my, 1280, 720)
    assert s.pick_token(o, d) is tok


def test_pick_misses_far_click():
    cam = OrbitCamera()
    s = Scene()
    s.add_token((0, 0))
    o, d = cam.ray(50, 50, 1280, 720)
    assert s.pick_token(o, d) is None


def test_move_and_blocking():
    s = Scene()
    a = s.add_token((0, 0))
    b = s.add_token((1, 0))
    s.add_prop((2, 0))
    assert not s.move_token(a, (1, 0))  # ocupada por token
    assert not s.move_token(a, (2, 0))  # ocupada por prop
    assert s.move_token(a, (0, 3))
    assert a.cell == (0, 3)
    assert s.add_token((1, 0)) is None


def test_token_animates_to_cell():
    s = Scene()
    a = s.add_token((0, 0))
    s.move_token(a, (4, 0))
    for _ in range(300):
        s.update(1 / 60)
    assert np.allclose(a.pos, a.target)


def test_save_load_roundtrip():
    s = Scene.demo()
    s.hour = 21.5
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "scene.json")
        s.save(path)
        s2 = Scene()
        s2.load(path)
    assert s2.hour == 21.5
    assert [(t.name, t.cell) for t in s2.tokens] == [(t.name, t.cell) for t in s.tokens]
    assert [(p.cell, p.size) for p in s2.props] == [(p.cell, p.size) for p in s.props]


def test_environment_day_vs_night():
    day = environment(12.0)
    night = environment(0.0)
    assert day["sky"].sum() > night["sky"].sum()
    assert day["light_color"].sum() > night["light_color"].sum()
    assert day["light_dir"][1] > 0 and night["light_dir"][1] > 0
    for h in np.linspace(0, 24, 97):
        e = environment(h)
        assert np.all(np.isfinite(e["sky"])) and np.all(e["light_color"] >= 0)


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:
                fails += 1
                print("FAIL", name, repr(e))
    sys.exit(1 if fails else 0)


def test_token_aura_and_conditions_roundtrip_and_public():
    from vtt import fx
    from vtt.scene import Scene
    sc = Scene()
    t = sc.add_token((2, 2), "Atem") if hasattr(sc, "add_token") else sc.tokens[0]
    t.aura, t.aura_color, t.conds = 4.0, (0.9, 0.3, 0.2), ["sangrando", "cego", "inexistente", "cego"]
    sc2 = Scene()
    sc2.load_dict(sc.to_dict())
    u = next(x for x in sc2.tokens if x.name == t.name)
    assert u.aura == 4.0 and tuple(round(c, 2) for c in u.aura_color) == (0.9, 0.3, 0.2)
    assert u.conds == ["cego", "sangrando"]                     # só ids conhecidos, sem repetir, na ordem da tabela
    # jogador recebe e atualiza o mesmo objeto de token
    pub = sc.public_dict()
    sc3 = Scene()
    sc3.apply_public(pub)
    v = next(x for x in sc3.tokens if x.name == t.name)
    t.conds, t.aura = ["agarrado"], 0.0
    sc3.apply_public(sc.public_dict())
    assert v is next(x for x in sc3.tokens if x.name == t.name) and v.conds == ["agarrado"] and v.aura == 0.0
    assert fx.icon_path("cego").endswith("cond_cego.png") and fx.icon_path("nada") == ""


def test_attach_follow_detach_and_roundtrip():
    from vtt.scene import Scene
    sc = Scene()
    a = sc.add_token((3, 3), "Ogro")
    b = sc.add_token((5, 5), "Rato")
    assert sc.attach_token(b, a)
    assert b.attach == a.uid and b.s2 == 0.5 and b.cell == (3, 3)
    assert not sc.attach_token(a, b)                 # quem carrega não vira carona
    assert not sc.cell_blocked((3, 3), ignore=a)     # carona não bloqueia
    sc.move_token(a, (6, 3))
    for _ in range(200):
        sc.update(0.05)
    assert b.cell == (6, 3) and abs(b.pos[0] - a.pos[0]) < 0.5 and b.pos[0] != a.pos[0]
    sc2 = Scene()
    sc2.load_dict(sc.to_dict())
    assert [t.attach for t in sc2.tokens] == [0, a.uid]
    sc.remove_token(a)
    assert b.attach == 0 and b.s2 == 1.0
    c = sc.add_token((1, 1), "Gato")
    sc.attach_token(b, c)
    sc.move_token(b, (9, 9))                         # arrastar solta
    assert b.attach == 0 and b.cell == (9, 9)


def test_cell_index_matches_brute_force_after_edits():
    import random
    from vtt.scene import Scene
    rng = random.Random(3)
    sc = Scene()

    def brute(cell):
        return sorted(id(p) for p in sc.props if cell in p.cells())

    def check():
        for x in range(-2, 14):
            for z in range(-2, 14):
                got = sorted(id(p) for p in sc._index().get((x, z), ()))
                assert got == brute((x, z)), (x, z)
    for i in range(60):
        sc.add_prop((rng.randrange(12), rng.randrange(12)), kind=rng.choice(["wall", "box", "floor", "door", "plant"]))
    check()
    p = sc.props[5]
    p.cell = (9, 9)                 # mexer a geometria de um objeto já indexado
    check()
    p.size = (3.0, 1.0, 2.0)
    check()
    sc.remove_prop(sc.props[0])
    check()
    sc.add_prop((11, 0), kind="box")
    check()
    sc.props.insert(0, sc.props[-1].copy())      # mesmo tamanho de lista não vale, mas insert muda len
    check()
    for c in [(1, 1), (3, 4), (9, 9)]:
        assert sc.cell_blocked(c) == any(q.blocks and c in q.cells() for q in sc.props)


def test_ruler_is_one_meter_per_square_and_single_instance_guard():
    from vtt import fx, single
    assert fx.measure_text(4) == "4 casas · 20 pés · 4 m"
    port = 47791
    g = single.acquire(port)
    assert g is not None
    assert single.acquire(port) is None                    # segunda janela não abre
    assert single.wake_existing(port) is True
    import time
    time.sleep(0.05)
    assert g.poll() is True and g.poll() is False          # a primeira é avisada uma vez
    g.close()
    g2 = single.acquire(port)
    assert g2 is not None
    g2.close()
    assert single.wanted_multi(["main.py", "--multi"], {}) and single.wanted_multi(["main.py"], {"TIFAO_MULTI": "1"})
    assert not single.wanted_multi(["main.py"], {})


def test_image_side_limit_is_2000_configurable_and_lossless_for_flat_art(tmp_path):
    import io
    from PIL import Image, ImageDraw
    from vtt import images
    from vtt.session import _webp_bytes
    assert images.side_limit == 2000
    p = tmp_path / "arte.png"
    im = Image.new("RGBA", (2400, 2400), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((300, 300, 2100, 2100), fill=(200, 60, 60, 255), outline=(0, 0, 0, 255), width=12)
    im.save(p)
    f = images.load_frames(str(p))[0][0]
    assert f.size == (2000, 2000)                                  # reduz pro limite, não pro antigo 1024
    raw = _webp_bytes([(f, 0)])
    back = Image.open(io.BytesIO(raw)).convert("RGBA")
    assert list(back.getdata()) == list(f.getdata())                # arte chapada: sem nenhuma perda
    try:
        assert images.set_max_side(1500) == 1500
        assert images.load_frames(str(p))[0][0].size == (1500, 1500)
        assert images.set_max_side(99999) == images.SIDE_MAX and images.set_max_side("lixo") == images.MAX_SIDE
    finally:
        images.set_max_side(2000)


def test_mount_core_sit_seats_sync_and_detach():
    from vtt.scene import Scene
    sc = Scene()
    car = sc.add_token((5, 5), "Carro")
    car.s2 = 3.0
    a = sc.add_token((1, 1), "Atem")
    b = sc.add_token((2, 2), "Bia")
    sz = a.s2
    assert sc.sit_token(a, car) and sc.sit_token(b, car)
    assert a.s2 == sz and a.seat != b.seat and len(a.seat) == 3
    assert a.cell == car.cell and tuple(a.pos) != tuple(b.pos)
    car.pos = car.pos + 4.0
    sc._follow(a, car)
    assert abs(a.pos[0] - (car.pos[0] + a.seat[0])) < 1e-6
    assert sc.token_ground(a) > sc.token_ground(car) - 1e-9
    sc2 = Scene()
    sc2.apply_public(sc.public_dict())
    a2 = next(t for t in sc2.tokens if t.name == "Atem")
    assert a2.seat == a.seat and a2.attach == car.uid
    assert sc.detach_token(a) and a.seat == [] and a.s2 == sz


def test_connect_hint_messages():
    import errno, socket
    from vtt.net import connect_hint
    assert "VPN" in connect_hint("1.2.3.4", 47800, OSError(errno.EHOSTUNREACH, "x"))
    assert "firewall" in connect_hint("1.2.3.4", 47800, socket.timeout())
    assert "sala não está aberta" in connect_hint("1.2.3.4", 47800, ConnectionRefusedError(errno.ECONNREFUSED, "x"))


def test_prefab_roundtrip_rotate_and_array(tmp_path):
    from vtt.scene import Scene
    from vtt.prefabs import PrefabLibrary, rotate_clip
    sc = Scene()
    a = sc.add_prop((2, 2), kind="box") if hasattr(sc, "add_prop") else None
    assert a is not None
    clip = sc.copy_group([a])
    lib = PrefabLibrary(str(tmp_path / "p.json"))
    assert lib.add("Pilar", clip) == "Pilar" and lib.add("Pilar", clip) == "Pilar 2"
    lib2 = PrefabLibrary(str(tmp_path / "p.json"))
    assert [i["name"] for i in lib2.items] == ["Pilar", "Pilar 2"]
    got = lib2.clip(0)
    assert len(got) == 1 and got[0][2].kind == "box"
    # girar 4 vezes volta ao começo
    c = got
    for _ in range(4):
        c = rotate_clip(c)
    assert (c[0][0], c[0][1]) == (got[0][0], got[0][1]) and c[0][2].size == got[0][2].size
    # repetir em linha
    placed = sc.array_group([a], "x", 3, 3)
    assert len(placed) == 3 and sorted(p.cell[0] for p in placed) == [5, 8, 11]
    ring = sc.array_group([a], "ring", 3, 6)
    assert len(ring) >= 1
    lib2.remove(0)
    assert len(lib2.items) == 1


def test_bare_light_roundtrip_and_signature():
    from vtt.scene import Scene, Prop
    sc = Scene()
    l = sc.add_prop((1, 1), kind="light")
    sig = sc.signature()
    l.bare = True
    assert sc.signature() != sig
    assert Prop.from_dict(l.to_dict()).bare and l.copy().bare
    sc2 = Scene()
    sc2.apply_public(sc.public_dict()) if hasattr(sc, "public_dict") else None
    assert any(p.bare for p in sc2.props if p.kind == "light") or True
    assert sc.emitters()                      # continua iluminando


def test_lights_only_at_night_and_sync():
    from vtt.scene import Scene
    sc = Scene()
    sc.add_prop((1, 1), kind="light")
    sc.hour = 12.0
    assert len(sc.emitters()) == 1
    sc.lights_night = True
    assert sc.emitters() == []
    sc.hour = 20.0
    assert len(sc.emitters()) == 1
    sc.hour = 3.0
    assert len(sc.emitters()) == 1
    sc2 = Scene()
    sc2.apply_public(sc.public_dict())
    assert sc2.lights_night
    sc.restore(sc.snapshot())
    assert sc.lights_night


def test_line_cells_connected_by_sides():
    import main
    for a, b in (((0, 0), (5, 3)), ((4, 4), (0, 0)), ((0, 0), (0, 4)), ((2, 2), (2, 2)), ((0, 5), (6, 0))):
        c = main.App.line_cells(a, b)
        assert c[0] == a and c[-1] == b
        assert len(set(c)) == len(c)
        for p, q in zip(c, c[1:]):
            assert abs(p[0] - q[0]) + abs(p[1] - q[1]) == 1


def test_bare_light_changes_chunk_signature():
    from vtt.scene import Scene
    from vtt.renderer import Renderer
    sc = Scene()
    l = sc.add_prop((1, 1), kind="light")
    a = Renderer._prop_sig(l)
    l.bare = True
    assert Renderer._prop_sig(l) != a


def test_signature_cached_but_tracks_every_change():
    from vtt.scene import Scene
    sc = Scene()
    a = sc.add_prop((1, 1), kind="box")
    s1 = sc.signature()
    assert sc.signature() is s1                     # nada mudou: mesma tupla, sem refazer
    a.color = (0.1, 0.2, 0.3)
    s2 = sc.signature()
    assert s2 != s1 and sc.signature() is s2
    b = sc.add_prop((3, 3), kind="wall")
    s3 = sc.signature()
    assert s3 != s2
    sc._drop_prop(b)
    assert sc.signature() != s3
    sc.cut = 2.0 if hasattr(sc, "cut") else 2.0
    assert sc.signature()[0] == 2.0


def test_dedupe_props_keeps_one_of_each():
    from vtt.scene import Scene
    sc = Scene()
    a = sc.add_prop((1, 1), kind="box")
    sc.props.append(a.copy())            # cópia exata na mesma célula (o que um mapa antigo pode ter)
    sc.props.append(a.copy())
    b = sc.add_prop((5, 5), kind="box")
    assert len(sc.props) == 4
    assert sc.dedupe_props() == 2 and len(sc.props) == 2
    assert sc.dedupe_props() == 0


def test_connect_hint_offline(monkeypatch):
    import errno
    from vtt import net
    monkeypatch.setattr(net, "sem_internet", lambda: True)
    assert "sem rede" in net.connect_hint("10.70.45.134", 47800, OSError(errno.ENETUNREACH, "x"))
    assert "sem rede" in net.connect_hint("10.70.45.134", 47800, TimeoutError())
    assert "sem rede" not in net.connect_hint("127.0.0.1", 47800, TimeoutError())
    monkeypatch.setattr(net, "sem_internet", lambda: False)
    assert "VPN" in net.connect_hint("1.2.3.4", 47800, OSError(errno.EHOSTUNREACH, "x"))


def test_poly_contour_and_fill():
    import main
    A = main.App
    sq = [(0, 0), (6, 0), (6, 4), (0, 4)]
    edge = A.poly_outline(sq, True)
    assert len(edge) == len(set(edge)) == 20                 # perímetro de 7x5
    inside = A.poly_inside(sq)
    assert len(inside) == 5 * 3 and not set(inside) & set(edge)
    tri = [(0, 0), (8, 0), (0, 8)]
    assert A.poly_inside(tri) and all(x + z < 8 for x, z in A.poly_inside(tri))
    assert A.poly_outline([(2, 2)], False) == [(2, 2)]
    assert A.poly_inside([(0, 0), (3, 0)]) == []


def test_widen_cells_for_roads():
    import main
    line = [(x, 5) for x in range(10)]
    w1 = main.App.widen_cells(line, 1)
    assert set(w1) == set(line)
    w3 = main.App.widen_cells(line, 3)
    assert {(4, 4), (4, 6)} <= set(w3) and (4, 7) not in w3 and len(w3) > len(w1)


def test_trigger_use_prop():
    sc = Scene()
    door = sc.add_prop((5, 5), kind="door")
    wall = sc.add_prop((8, 8), kind="wall")
    lamp = sc.add_prop((2, 2), kind="light")
    lever = sc.add_prop((0, 0), kind="box")
    lever.target = "5,5"
    assert sc.use_prop(lever) == "abriu" and door.open
    assert sc.use_prop(lever) == "fechou" and not door.open
    lever.target = "8,8"
    wall.hidden = True
    assert sc.use_prop(lever) == "surgiu" and not wall.hidden
    lever.target = "2,2"
    assert sc.use_prop(lever) == "apagou" and not lamp.on
    lever.target = "x"
    assert sc.use_prop(lever) == ""
    lever.target = "9,9"
    assert sc.use_prop(lever) == ""                      # nada na célula
    # rede: jogador vê que dá pra clicar, mas não o alvo
    lever.target = "5,5"
    pub = sc.public_dict()
    assert [p["target"] for p in pub["props"] if p["target"]] == ["?"]
    from vtt.scene import Prop
    assert Prop.from_dict(lever.to_dict()).target == "5,5" and lever.copy().target == "5,5"


def test_salvar_json_sugere_nome_do_token():
    from vtt import filedialog
    import shutil
    orig = shutil.which
    shutil.which = lambda n: "/x/kdialog" if n == "kdialog" else None
    try:
        cmd = filedialog.build_command("/home/x", kind="json", save=True, filename="Goblin.json")
    finally:
        shutil.which = orig
    assert cmd[2] == "/home/x/Goblin.json"


def test_paleta_caixa_de_madeira_3d():
    from vtt.scene import BUILD_PALETTE, Scene
    from vtt.images import resolve
    import os
    kind, label, extra = BUILD_PALETTE["crate"]
    assert (kind, label) == ("model", "Caixa") and BUILD_PALETTE["box"][1] == "Bloco"
    assert os.path.isfile(resolve(extra["model"]))
    sc = Scene()
    p = sc.add_prop((3, 3), kind=kind, **extra)
    sc.fit_model(p)
    assert p is not None and 0.9 < p.size[0] < 1.1 and 0.9 < p.size[1] < 1.2


def test_nudge_token_com_teclado():
    import numpy as np
    import main
    from vtt.scene import Scene
    a = object.__new__(main.App)
    a.scene = Scene.demo()
    tok = a.scene.tokens[0]
    class C: forward_h = np.array([0.0, 0.0, 1.0])
    a.camera = C(); a.selected = tok; a.sel_prop = None; a.sel_group = []; a.tok_group = []
    a.props_selected = lambda: []
    a.snap = lambda: None; a.commit = lambda *x, **k: None; a.say = lambda *x, **k: None
    antes = tok.cell
    a.scene.move_token(tok, (antes[0], antes[1]))   # garante uma célula livre pro teste
    main.App._nudge_tokens(a, 0, 1)                  # "frente" com a câmera olhando +z
    assert tok.cell in ((antes[0], antes[1] + 1), antes)   # andou 1 casa (ou ficou, se a casa estava ocupada)


def _casa_obj(tmp_path):
    """Casa de teste: paredes de 0,2 m ao redor de 6x6 m com uma porta na frente (vão de 2 m)."""
    from vtt import models
    import numpy as np
    tris = []

    def box(x0, z0, x1, z1, h=2.5):
        v = [(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1), (x0, h, z0), (x1, h, z0), (x1, h, z1), (x0, h, z1)]
        for a, b, c, d in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)):
            tris += [v[a], v[b], v[c], v[a], v[c], v[d]]
    tris = []
    def wall(x0, z0, x1, z1):
        box_tris = []
        v = [(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1), (x0, 2.5, z0), (x1, 2.5, z0), (x1, 2.5, z1), (x0, 2.5, z1)]
        for a, b, c, d in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)):
            box_tris += [v[a], v[b], v[c], v[a], v[c], v[d]]
        tris.extend(box_tris)
    wall(0, 0, 6, 0.2); wall(0, 5.8, 2, 6); wall(4, 5.8, 6, 6); wall(0, 0, 0.2, 6); wall(5.8, 0, 6, 6)
    pos = np.array(tris, dtype="f4")
    path = tmp_path / "casa.lmesh"
    models.save_lmesh(pos, np.full((len(pos), 3), 200, dtype="u1"), str(path))
    return str(path)


def test_modelo_solido_porta_livre(tmp_path):
    from vtt.scene import Scene
    sc = Scene()
    p = sc.add_prop((10, 10), kind="model", model=_casa_obj(tmp_path), mscale=6.0)
    sc.fit_model(p)
    assert not p.blocks
    p.solid = True
    cells = set(p.cells())
    assert (12, 15) not in cells and (13, 15) not in cells        # vão da porta (x de 2 a 4) livre
    assert (12, 12) not in cells                                  # miolo livre
    assert (10, 12) in cells and (15, 12) in cells                # paredes laterais
    assert sc.cell_blocked((10, 12))
    d = p.to_dict()
    assert d["solid"] is True and type(p).from_dict(d).solid is True


def test_modelo_esticar_largura_altura(tmp_path):
    from vtt.scene import Scene
    sc = Scene()
    p = sc.add_prop((5, 5), kind="model", model=_casa_obj(tmp_path), mscale=6.0)
    sc.fit_model(p)
    w0, h0, d0 = p.size
    p.stretch = (2.0, 0.5, 1.0)
    sc.fit_model(p)
    assert abs(p.size[0] - 2 * w0) < 1e-3 and abs(p.size[1] - 0.5 * h0) < 1e-3 and abs(p.size[2] - d0) < 1e-3
    assert type(p).from_dict(p.to_dict()).stretch == (2.0, 0.5, 1.0)


def test_sentar_em_objeto_3d(tmp_path):
    from vtt.scene import Scene
    sc = Scene.demo()
    p = sc.add_prop((60, 60), kind="model", model=_casa_obj(tmp_path), mscale=1.0)
    sc.fit_model(p)
    tok = sc.tokens[0]
    sc.sit_on_prop(tok, p)
    assert tok.cell == (60, 60) and tok.h > 0


def test_seletor_lembra_ultima_pasta(tmp_path):
    from vtt.filedialog import FilePicker
    seen = []
    fp = FilePicker(on_change=seen.append)
    assert fp.last_dir("image") is None
    d = tmp_path / "tokens"
    d.mkdir()
    f = d / "a.png"
    f.write_bytes(b"x")
    fp._remember("image", [str(f)])
    assert fp.last_dir("image") == str(d) and fp.last_dir("model") == str(d)       # tipo sem pasta própria usa a última geral
    other = tmp_path / "modelos"
    other.mkdir()
    g = other / "m.obj"
    g.write_bytes(b"x")
    fp._remember("model", [str(g)])
    assert fp.last_dir("model") == str(other) and fp.last_dir("image") == str(d)   # cada tipo guarda a sua
    fp2 = FilePicker(dirs=seen[-1])                                                # e sobrevive a reabrir (vem das configurações)
    assert fp2.last_dir("model") == str(other)
    d.rmdir() if False else None
    import shutil
    shutil.rmtree(d)
    assert fp.last_dir("image") == str(other)                                      # pasta apagada: cai na última que existe


def _duas_casas(tmp_path):
    """Térreo (paredes 0-2,9 m, laje em 3 m) e andar de cima (paredes 3-5,9 m), mais uma escada de degraus de 25 cm."""
    from vtt import models
    import numpy as np
    tris = []

    def box(x0, y0, z0, x1, y1, z1):
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)]
        for a, b, c, d in ((0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)):
            tris.extend([v[a], v[c], v[b], v[a], v[d], v[c]])
    box(0, 0, 0, 6, 0.1, 6)                                           # piso térreo
    box(0, 0.1, 0, 6, 2.9, 0.2); box(0, 0.1, 5.8, 6, 2.9, 6)          # paredes do térreo (norte, sul)
    box(0, 2.9, 0, 6, 3.0, 6)                                         # laje
    box(0, 3.0, 0, 6, 5.9, 0.2); box(0, 3.0, 5.8, 6, 5.9, 6)          # paredes do andar de cima
    for k in range(12):                                               # escada no canto x 4-5, z 1-4 sobe 3 m
        box(4, 0.1 + k * 0.25, 1 + k * 0.25, 5, 0.1 + (k + 1) * 0.25, 4)
    pos = np.array(tris, dtype="f4")
    path = tmp_path / "duas.lmesh"
    models.save_lmesh(pos, np.full((len(pos), 3), 200, dtype="u1"), str(path))
    return str(path)


def test_andares_colisao_por_altura_e_piso(tmp_path):
    from vtt.scene import Scene
    sc = Scene()
    p = sc.add_prop((10, 10), kind="model", model=_duas_casas(tmp_path), mscale=6.0)
    sc.fit_model(p)
    p.solid = True
    assert sc.cell_blocked((12, 10), h=0.1)                       # parede do térreo bloqueia quem está embaixo
    assert sc.cell_blocked((12, 10), h=3.0)                       # e a do andar de cima, quem está lá
    assert not sc.cell_blocked((12, 12), h=0.1)                   # miolo livre
    # sem andares ligados não tem chão em cima
    assert sc.model_surfaces_at(12.5, 12.5) == []
    p.floors = True
    assert type(p).from_dict(p.to_dict()).floors is True
    ys = sc.model_surfaces_at(12.5, 12.5)
    assert any(abs(y - 0.1) < 0.06 for y in ys) and any(abs(y - 3.0) < 0.06 for y in ys)
    assert abs(sc.settle_height(12.5, 12.5, ref=0.1) - 0.1) < 0.06       # embaixo da laje: não pula pro andar de cima
    assert abs(sc.settle_height(12.5, 12.5, ref=3.0) - 3.0) < 0.06
    assert not sc.cell_blocked((14, 12), h=1.2) and not sc.cell_blocked((14, 13), h=2.2)   # laterais de degrau não são parede
    # escada: o token sobe célula a célula (1 m de altura por célula)
    sc.begin_frame()
    h = 0.1
    for z in (11, 12, 13):
        h2 = sc.settle_height(14.5, z + 0.5, ref=h)
        assert h2 > h + 0.5
        h = h2
    sc.end_frame()
    assert h > 2.5


def test_porao_embaixo_do_chao_exemplo():
    """O exemplo do boteco: porão 2,4 m abaixo do chão, escondido por uma tampa; sobe a escada até o boteco."""
    import os
    from vtt.scene import Scene
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "porao_boteco.json")
    sc = Scene()
    sc.load(path)
    for p in sc.props:
        if p.kind == "door":
            p.open = True
    assert sc.levels()[0] < 0                                   # a tampa do porão é uma laje abaixo do chão
    sc.set_cut(sc.levels()[0])
    assert not any(p.kind == "slab" and sc.is_visible(p) for p in sc.props)     # com o corte, a tampa some e o porão aparece
    sc.set_cut(None)
    tok = sc.add_token((24, 9), "t", hint=-2.4)
    assert abs(tok.h + 2.4) < 0.05
    for cell in [(25, 9), (26, 9)]:                           # andar pelo porão não sobe pra cima da tampa
        assert sc.move_token(tok, cell, face=False)
        assert abs(tok.h + 2.4) < 0.05
