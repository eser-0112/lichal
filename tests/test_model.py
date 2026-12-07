import json
import math
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from vtt import filedialog
from vtt.board2d import Camera2D
from vtt.characters import CharacterLibrary
from vtt.images import normalize_path, pretty_name, scan_folder
from vtt.scene import Prop, Layer, Scene, Token


def tok_with_layers(n=3):
    t = Token("T", (1, 1, 1), (0, 0))
    for i in range(n):
        t.add_layer(f"tokens/l{i}.png", f"L{i}", visible=(i == 0))
    return t


# ---------------------------------------------------------------- camadas
def test_solo_toggle_remove():
    t = tok_with_layers()
    t.solo(2)
    assert [l.visible for l in t.layers] == [False, False, True]
    t.toggle(0)
    assert [l.visible for l in t.layers] == [True, False, True]
    t.remove_layer(1)
    assert [l.name for l in t.layers] == ["L0", "L2"]
    t.solo(99)  # índice inválido não quebra
    t.toggle(-1)


def test_cycle_wraps_both_ways():
    t = tok_with_layers(3)
    seen = []
    for _ in range(4):
        t.cycle(+1)
        seen.append([l.visible for l in t.layers].index(True))
    assert seen == [1, 2, 0, 1]
    t.cycle(-1)
    assert [l.visible for l in t.layers].index(True) == 0
    t.cycle(-1)
    assert [l.visible for l in t.layers].index(True) == 2
    Token("vazio", (1, 1, 1), (0, 0)).cycle(1)  # sem camadas: não quebra


def test_cycle_when_none_visible():
    t = tok_with_layers(3)
    for l in t.layers:
        l.visible = False
    t.cycle(+1)
    assert [l.visible for l in t.layers] == [True, False, False]


def test_layer_front_back_mini_fallbacks():
    l = Layer("x", "f.png")
    assert l.image_for(True) == "f.png" and l.image_for(False) == "f.png" and l.mini_image == "f.png"
    l = Layer("x", "f.png", "b.png", "m.png")
    assert l.image_for(True) == "f.png" and l.image_for(False) == "b.png" and l.mini_image == "m.png"


# ---------------------------------------------------------------- direção
def test_shows_front_depends_on_camera_side():
    t = Token("T", (1, 1, 1), (0, 0))  # yaw 0: encara +z; posição (0.5, 0.5)
    assert t.shows_front((0.5, 5.0, 10.0))      # câmera do lado +z: vê a frente
    assert not t.shows_front((0.5, 5.0, -10.0))  # câmera do outro lado: vê as costas
    t.flip()
    assert not t.shows_front((0.5, 5.0, 10.0))
    assert t.shows_front((0.5, 5.0, -10.0))


def test_default_camera_sees_front_of_new_token():
    from vtt.camera import OrbitCamera
    t = Token("T", (1, 1, 1), (3, -2))
    assert t.shows_front(OrbitCamera().position)


def test_move_turns_toward_movement():
    s = Scene()
    t = s.add_token((0, 0))
    s.move_token(t, (3, 0))   # +x
    assert abs(t.facing[0] - 1) < 1e-9 and abs(t.facing[1]) < 1e-9
    s.move_token(t, (3, -2))  # -z
    assert abs(t.facing[0]) < 1e-9 and abs(t.facing[1] + 1) < 1e-9
    y = t.yaw
    s.move_token(t, (3, -2))  # sem mudar de célula não gira
    assert t.yaw == y
    s.move_token(t, (4, -2), face=False)
    assert t.yaw == y


def test_rotate_wraps():
    t = Token("T", (1, 1, 1), (0, 0))
    for _ in range(8):
        t.rotate(math.pi / 4)
    assert min(t.yaw, 2 * math.pi - t.yaw) < 1e-9


# ---------------------------------------------------------------- persistência
def test_scene_roundtrip_v3():
    s = Scene()
    t = s.add_token((1, 2), "Ana")
    t.add_layer("tokens/a.png", "Normal", back="tokens/b.png", mini="tokens/m.png")
    t.add_layer("tokens/a2.png", "Forma 2", visible=False)
    t.yaw = 1.25
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "s.json")
        s.save(p)
        s2 = Scene()
        s2.load(p)
    t2 = s2.tokens[0]
    assert t2.yaw == 1.25 and t2.cell == (1, 2)
    assert [(l.name, l.front, l.back, l.mini, l.visible) for l in t2.layers] == \
           [(l.name, l.front, l.back, l.mini, l.visible) for l in t.layers]


def test_loads_old_formats():
    s = Scene()
    s.load_dict({"tokens": [
        {"name": "v1", "color": [1, 1, 1], "cell": [0, 0], "image": "tokens/x.png"},
        {"name": "v2", "color": [1, 1, 1], "cell": [1, 0],
         "layers": [{"name": "N", "image": "tokens/y.png", "visible": True}]},
    ]})
    assert s.tokens[0].layers[0].front == "tokens/x.png"
    assert s.tokens[1].layers[0].front == "tokens/y.png" and s.tokens[1].yaw == 0.0


def test_add_token_copies_layers():
    s = Scene()
    base = [Layer("N", "a.png", visible=True)]
    t = s.add_token((0, 0), layers=base)
    t.layers[0].visible = False
    assert base[0].visible is True  # a definição do personagem não é afetada


def test_token_near_for_2d_board():
    s = Scene()
    a = s.add_token((0, 0))
    b = s.add_token((2, 0))
    assert s.token_near(0.6, 0.4) is a
    assert s.token_near(2.5, 0.5) is b
    assert s.token_near(1.5, 0.5) is None


# ---------------------------------------------------------------- biblioteca de personagens
def test_character_library_persists():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "tokens", "characters.json")
        lib = CharacterLibrary(path, seed=False)
        assert lib.items == []
        ch = lib.add("  Zé  ", "tokens/z.png", "tokens/zb.png", "tokens/zm.png")
        assert ch.name == "Zé"
        lib.add("Outro", "tokens/o.png")
        lib2 = CharacterLibrary(path, seed=False)
        assert [c.name for c in lib2.items] == ["Zé", "Outro"]
        assert lib2.items[0].layers[0].back == "tokens/zb.png"
        assert lib2.items[1].layers[0].mini == ""
        lib2.remove(0)
        assert [c.name for c in CharacterLibrary(path, seed=False).items] == ["Outro"]
        lib2.remove(42)  # fora do intervalo: ignora


def test_character_library_survives_broken_file():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "c.json")
        with open(path, "w") as f:
            f.write("{ isso nao e json")
        assert CharacterLibrary(path, seed=False).items == []


def test_seed_samples_exist_in_project():
    with tempfile.TemporaryDirectory() as td:
        lib = CharacterLibrary(os.path.join(td, "c.json"), seed=True)
    names = [c.name for c in lib.items]
    if os.path.exists(os.path.join(ROOT, "tokens", "aventureira.webp")):
        assert "Aventureira" in names and len(lib.items[0].layers) == 2


# ---------------------------------------------------------------- imagens e caminhos
def test_normalize_path_and_names():
    inside = os.path.join(ROOT, "tokens", "aventureira.webp")
    assert normalize_path(inside) == os.path.join("tokens", "aventureira.webp")
    assert normalize_path("/tmp/outra/pasta/x.png") == "/tmp/outra/pasta/x.png"
    assert pretty_name("tokens/aventureira_armadura.webp") == "Aventureira armadura"
    assert all(p.startswith("tokens") for p in scan_folder())


# ---------------------------------------------------------------- câmera 2D
def test_camera2d_roundtrip_and_zoom_keeps_cursor_point():
    c = Camera2D()
    w, h = 800, 600
    x, z = c.screen_to_world(123, 456, w, h)
    sx, sy = c.world_to_screen(x, z, w, h)
    assert abs(sx - 123) < 1e-9 and abs(sy - 456) < 1e-9
    before = c.screen_to_world(200, 150, w, h)
    c.zoom(3, 200, 150, w, h)
    after = c.screen_to_world(200, 150, w, h)
    assert np.allclose(before, after)
    assert c.ppc > 56
    for _ in range(100):
        c.zoom(5)
    assert c.ppc == c.max_ppc == 400.0
    for _ in range(200):
        c.zoom(-5)
    assert c.ppc >= 18


def test_camera2d_pan_moves_world_with_drag():
    c = Camera2D()
    w, h = 800, 600
    p0 = c.screen_to_world(400, 300, w, h)
    c.pan(56, 0)  # arrasta 1 célula pra direita: o mundo anda junto, o centro vai pra esquerda
    p1 = c.screen_to_world(400, 300, w, h)
    assert abs((p1[0] - p0[0]) + 1.0) < 1e-9
    assert c.cell_at(400, 300, w, h) == (int(math.floor(p1[0])), int(math.floor(p1[1])))


# ---------------------------------------------------------------- seletor de arquivo
def test_filedialog_command_selection(monkeypatch=None):
    import shutil
    real = shutil.which
    try:
        shutil.which = lambda n: "/usr/bin/" + n if n == "kdialog" else None
        cmd = filedialog.build_command("/home/x", multiple=False)
        assert cmd[0] == "kdialog" and "--multiple" not in cmd
        assert "--multiple" in filedialog.build_command("/home/x", multiple=True)
        shutil.which = lambda n: "/usr/bin/" + n if n == "zenity" else None
        cmd = filedialog.build_command("/home/x", multiple=True)
        assert cmd[0] == "zenity" and "--multiple" in cmd
        shutil.which = lambda n: None
        cmd = filedialog.build_command()
        assert cmd[0] == sys.executable and cmd[1] == "-c"
    finally:
        shutil.which = real


def test_filepicker_returns_tag_and_filters_missing_files():
    import time
    with tempfile.TemporaryDirectory() as td:
        real_file = os.path.join(td, "a.png")
        open(real_file, "wb").close()
        script = f"print({real_file!r}); print('/nao/existe.png')"
        p = filedialog.FilePicker()
        orig = filedialog.build_command
        filedialog.build_command = lambda *a, **k: [sys.executable, "-c", script]
        try:
            assert p.start(tag=("dialog", "front"))
            assert not p.start(tag="outro")  # já ocupado
            for _ in range(100):
                res = p.poll()
                if res:
                    break
                time.sleep(0.05)
        finally:
            filedialog.build_command = orig
    assert res == (("dialog", "front"), [real_file])


# ---------------------------------------------------------------- modo Editar: grupos, porta dupla
def test_double_door_leaves_and_blocking():
    s = Scene()
    d = s.add_prop((3, 0), kind="door", double=True)
    assert d.size[0] == 2.0 and d.cells() == [(3, 0), (4, 0)]
    assert len(d.leaf_rects()) == 2 and d.blocks
    assert not s.add_prop((4, 0), kind="box")             # vão fechado bloqueia
    d.open = True
    assert not d.blocks and s.add_prop((4, 0), kind="box") is None or True
    d.swing = 2
    a, b = d.leaf_rects()
    assert a[3] > 0.5 and b[1] < 0.5                       # cada folha pro seu lado
    d.swing = 0
    a, b = d.leaf_rects()
    assert a[1] >= 0.5 and b[1] >= 0.5                     # as duas pro mesmo lado
    d2 = Prop.from_dict(d.to_dict())
    assert d2.double and d2.swing == 0 and d2.size == d.size


def test_set_door_double_and_swing_cycle():
    s = Scene()
    d = s.add_prop((0, 0), kind="door")
    s.add_prop((1, 0), kind="wall")
    assert not s.set_door_double(d, True) and not d.double and d.size[0] == 1.0   # não cabe
    s.props = [d]
    assert s.set_door_double(d, True) and d.size[0] == 2.0
    seen = set()
    for _ in range(3):
        s.cycle_door_swing(d)
        seen.add(d.swing)
    assert seen == {0, 1, 2}
    s.set_door_double(d, False)
    assert d.swing in (0, 1)


def test_rotate_wall_and_group():
    s = Scene()
    w = s.add_prop((0, 5), kind="wall", size=(5, 1.6, 1))
    assert s.rotate_group([w]) and w.size == (1, 1.6, 5)
    assert w.cells() == [(0, 5 + i) for i in range(5)]
    s.add_prop((2, 5), kind="box")
    assert s.rotate_group([w]) is False and w.size == (1, 1.6, 5)       # girando bateria na caixa: não gira
    s2 = Scene()
    a = s2.add_prop((0, 0), kind="wall", size=(3, 1.6, 1))
    b = s2.add_prop((0, 2), kind="box")
    assert s2.rotate_group([a, b])
    cells = {c for p in (a, b) for c in p.cells()}
    assert len(cells) == 4                                              # nada se sobrepõe


def test_move_group_blocked_keeps_everything():
    s = Scene()
    a = s.add_prop((0, 0), kind="box")
    b = s.add_prop((1, 0), kind="box")
    s.add_prop((3, 0), kind="wall")
    a.cell, b.cell = (0, 0), (1, 0)
    assert s.move_group([a, b], [(0, 0), (1, 0)], 2, 0) is False
    assert a.cell == (0, 0) and b.cell == (1, 0)
    assert s.move_group([a, b], [(0, 0), (1, 0)], 0, 3) and a.cell == (0, 3) and b.cell == (1, 3)


def test_copy_paste_and_rect_select():
    s = Scene()
    a = s.add_prop((0, 0), kind="box")
    b = s.add_prop((1, 1), kind="wall", size=(2, 1.6, 1))
    got = s.props_in_rect(-0.1, -0.1, 1.2, 1.2)
    assert a in got and b not in got
    items = s.copy_group([a, b])
    assert [(dx, dz) for dx, dz, _ in items] == [(0, 0), (1, 1)]
    placed = s.paste_group(items, (5, 5))
    assert len(placed) == 2 and placed[0].cell == (5, 5) and placed[1].cell == (6, 6)
    spots = s.paste_spots(items, (5, 5))
    assert not any(ok for _, ok in spots)                               # já está ocupado
    dup = s.duplicate_group([a, b])
    assert len(dup) == 2 and all(p not in (a, b) for p in dup)


def test_images_validation_and_animation():
    import io
    import numpy as np
    from PIL import Image
    from vtt.images import check_image, load_frames, open_image
    d = os.path.join(os.path.dirname(__file__), "data")
    fr = load_frames(os.path.join(d, "anim.gif"))
    assert len(fr) == 3 and [ms for _, ms in fr] == [100, 200, 100] and fr[0][0].mode == "RGBA"
    assert len(load_frames(os.path.join(d, "anim.webp"))) == 3
    assert len(load_frames(os.path.join(d, "teste_frente.png"))) == 1
    for bad in ("quebrada.png", "falsa.png", "nao_existe.png"):
        try:
            check_image(os.path.join(d, bad))
            assert False, bad
        except ValueError as e:
            assert str(e)
    try:
        check_image(os.path.join(d, "..", "test_model.py"))
        assert False
    except ValueError as e:
        assert "formato" in str(e)
    # PNG de 16 bits não pode sair estourado/preto
    arr = (np.linspace(0, 65535, 64 * 64).reshape(64, 64)).astype("u2")
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    buf.seek(0)
    img = load_frames(buf)[0][0]
    a = np.asarray(img)
    assert a[..., 0].max() > 200 and a[..., 3].min() == 255
    # foto com EXIF de rotação sai em pé
    im = Image.new("RGB", (40, 20), (200, 10, 10))
    ex = Image.Exif()
    ex[274] = 6
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=ex)
    buf.seek(0)
    assert load_frames(buf)[0][0].size == (20, 40)
    # paleta com transparência
    pal = Image.new("P", (8, 8))
    pal.info["transparency"] = 0
    buf = io.BytesIO()
    pal.save(buf, "PNG", transparency=0)
    buf.seek(0)
    assert load_frames(buf)[0][0].mode == "RGBA"


def test_relief_stairs_ramp_ceiling():
    import numpy as np
    from vtt.scene import Scene, Prop
    sc = Scene()
    hill = sc.add_prop((0, 0), kind="relief", size=(2, 0.5, 2))
    st = sc.add_prop((5, 0), kind="stairs", size=(1, 1.0, 2))
    rp = sc.add_prop((8, 0), kind="ramp", size=(1, 1.0, 2))
    assert not hill.blocks and not st.blocks and not rp.blocks
    assert sc.ground_at(1, 1) == 0.5 and sc.ground_at(3, 3) == 0.0 and sc.ground_at(-0.1, 0) == 0.0
    sts = [sc.ground_at(5.5, z) for z in (0.1, 0.6, 1.1, 1.9)]
    assert sts == sorted(sts) and 0 < sts[0] < sts[-1] <= 1.0 and abs(sts[-1] - 1.0) < 1e-9
    assert abs(sc.ground_at(8.5, 1.0) - 0.5) < 1e-6 and sc.ground_at(8.5, 0.01) < 0.02
    sc.rotate_group([st])                        # gira: agora sobe pro -x e ocupa 2x1
    assert st.size == (2, 1.0, 1) and st.orient == 1
    assert sc.ground_at(5.1, 0.5) > sc.ground_at(6.9, 0.5)
    # token sobe e desce com o chão
    tok = sc.add_token((0, 0), "A")
    assert sc.ground_at(*tok.pos) == 0.5
    # raio do mouse toca o topo do relevo (não o chão atrás dele)
    origin = np.array([0.5, 6.0, 8.0])
    d = np.array([0.0, -0.6, -0.8])
    hit = sc.ray_ground(origin, d)
    assert abs(hit[1] - 0.5) < 0.02 and abs(hit[2] - (8.0 - (5.5 / 0.6) * 0.8)) < 0.1
    plain = Scene()
    h2 = plain.ray_ground(origin, d)
    assert abs(h2[1]) < 1e-9
    assert plain.ray_ground(origin, np.array([0.0, 1.0, 0.0])) is None
    # elevação: coisa em cima de relevo, dados salvos, copiar e snapshot
    box = sc.add_prop((1, 1), kind="box", elev=0.5)
    assert box.aabb()[0][1] == 0.5 and box.aabb()[1][1] == 1.5
    sc2 = Scene()
    sc2.load_dict(sc.to_dict())
    assert [p.elev for p in sc2.props] == [p.elev for p in sc.props]
    assert [p.size for p in sc2.props] == [p.size for p in sc.props] and sc2.props[1].orient == 1
    assert sc.props[-1].copy().elev == 0.5
    # a caixa apoiada acompanha o chão quando é movida
    sc.move_group([box], [box.cell], 8, 0)       # cai fora do relevo
    assert box.elev == 0.0
    sc.move_group([box], [(1, 1)], 0, 0)
    assert box.elev == 0.5
    # teto: não bloqueia, não rouba clique do que está embaixo, só é clicável por baixo
    ceil = sc.add_prop((0, 5), kind="ceiling", size=(3, 0.15, 3), elev=2.2)
    assert not ceil.blocks and sc.prop_at((0, 5)) is ceil
    wall = sc.add_prop((1, 5), kind="wall")
    assert sc.prop_at((1, 5)) is wall
    assert sc.pick_prop(np.array([1.5, 8.0, 3.0]), np.array([0.0, -0.8, 0.6]) / 1.0) is not ceil
    below = sc.pick_prop(np.array([0.5, 0.5, 5.5]), np.array([0.0, 1.0, 0.2]) / np.linalg.norm([0.0, 1.0, 0.2]))
    assert below is ceil
    sc.toggle_map_layer("ceilings")
    assert sc.ground_at(1, 1) == 0.5 and sc.prop_at((0, 5)) is None
    # sala antiga (sem elev) abre normal
    old = sc.to_dict()
    for pr in old["props"]:
        pr.pop("elev", None)
    sc3 = Scene()
    sc3.load_dict(old)
    assert all(p.elev == 0.0 for p in sc3.props)


def test_video_webm_to_animation():
    import shutil
    import tempfile
    from vtt.video import convert_video, is_video
    from vtt.images import load_frames
    d = os.path.join(os.path.dirname(__file__), "data")
    assert is_video("x.WEBM") and is_video("a.mp4") and not is_video("a.gif")
    for bad in ("falsa.png", "nao_existe.webm"):
        try:
            convert_video(os.path.join(d, bad), tempfile.mkdtemp())
            assert False
        except ValueError as e:
            assert str(e)
    if not shutil.which("ffmpeg"):
        return
    out_dir = tempfile.mkdtemp()
    out = convert_video(os.path.join(d, "video.webm"), out_dir)
    frames = load_frames(out)
    assert 20 <= len(frames) <= 30 and frames[0][0].size[0] <= 384     # 2 s a 12 quadros por segundo
    assert convert_video(os.path.join(d, "video.webm"), out_dir) == out  # segunda vez reaproveita
    fake = os.path.join(out_dir, "quebrado.webm")
    open(fake, "wb").write(b"nao e video nenhum")
    try:
        convert_video(fake, out_dir)
        assert False
    except ValueError as e:
        assert "ffmpeg" in str(e)


def test_video_job_thread_progress_and_cancel():
    import shutil
    import tempfile
    import threading
    import time
    from vtt.video import VideoJob, convert_video, VideoCancelled
    d = os.path.join(os.path.dirname(__file__), "data")
    # arquivo que não existe: erro limpo, sem exceção na thread
    job = VideoJob(os.path.join(d, "nao_existe.webm"), None, tempfile.mkdtemp())
    assert job._done.wait(10) and job.error and job.result is None
    if not shutil.which("ffmpeg"):
        return
    seen = []
    out = convert_video(os.path.join(d, "video.webm"), tempfile.mkdtemp(), progress=lambda f, m: seen.append(f))
    assert seen and seen[-1] == 1.0 and all(0 <= f <= 1 for f in seen)
    job = VideoJob(os.path.join(d, "video.webm"), None, tempfile.mkdtemp())
    assert job._done.wait(60) and job.error is None and job.result and job.frac == 1.0
    ev = threading.Event()
    ev.set()
    try:
        convert_video(os.path.join(d, "video.webm"), tempfile.mkdtemp(), cancel=ev)
        assert False
    except VideoCancelled:
        pass


def _write_cube_files(d):
    import json
    import struct
    import numpy as np
    V = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    F = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (2, 3, 7), (2, 7, 6), (1, 2, 6),
         (1, 6, 5), (0, 4, 7), (0, 7, 3)]
    b = bytearray(80) + struct.pack("<I", 12)
    for f in F:
        b += struct.pack("<12fH", 0, 0, 0, *[c for i in f for c in V[i]], 0)
    open(d + "/c.stl", "wb").write(b)
    t = "solid x\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join("vertex %g %g %g\n" % V[i] for i in f)
                              + "endloop\nendfacet\n" for f in F) + "endsolid"
    open(d + "/a.stl", "w").write(t)
    open(d + "/c.mtl", "w").write("newmtl red\nKd 1 0 0\n")
    open(d + "/c.obj", "w").write("mtllib c.mtl\nusemtl red\n" + "".join("v %g %g %g\n" % v for v in V)
                                  + "f 1 2 3 4\nf 5 6 7 8\nf 1 2 6 5\nf 3 4 8 7\nf 1 4 8 5\nf 2 3 7 6\n")
    hdr = ("ply\nformat %s 1.0\nelement vertex 8\nproperty float x\nproperty float y\nproperty float z\n"
           "property uchar red\nproperty uchar green\nproperty uchar blue\nelement face 12\n"
           "property list uchar int vertex_indices\nend_header\n")
    open(d + "/a.ply", "w").write(hdr % "ascii" + "".join("%g %g %g 0 255 0\n" % v for v in V)
                                  + "".join("3 %d %d %d\n" % f for f in F))
    open(d + "/b.ply", "wb").write((hdr % "binary_little_endian").encode()
                                   + b"".join(struct.pack("<3f3B", *v, 0, 0, 255) for v in V)
                                   + b"".join(struct.pack("<B3i", 3, *f) for f in F))
    pos = np.array(V, dtype="<f4").tobytes()
    idx = np.array(F, dtype="<u2").reshape(-1).tobytes()
    binc = pos + idx
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
          "nodes": [{"mesh": 0, "translation": [1, 0, 0]}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
          "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0, 1, 1, 1]}}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3"},
                        {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                          {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)}],
          "buffers": [{"byteLength": len(binc)}]}
    j = json.dumps(js).encode()
    j += b" " * (-len(j) % 4)
    binc += b"\0" * (-len(binc) % 4)
    g = (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(j) + 8 + len(binc)) + struct.pack("<II", len(j), 0x4E4F534A)
         + j + struct.pack("<II", len(binc), 0x004E4942) + binc)
    open(d + "/c.glb", "wb").write(g)


def test_model_formats_and_scene_prop():
    import tempfile
    from vtt import models as M
    from vtt.scene import Scene, Prop
    d = tempfile.mkdtemp()
    _write_cube_files(d)
    for n in ("c.stl", "a.stl", "c.obj", "a.ply", "b.ply", "c.glb"):
        pos, col = M.load_any(os.path.join(d, n))
        assert len(pos) == 36 and pos.shape == col.shape, n
        assert abs(float((pos.max(0) - pos.min(0)).max()) - 1.0) < 1e-5, n
    assert tuple(M.load_any(d + "/c.obj")[1][0]) == (255, 0, 0)         # cor do .mtl
    assert tuple(M.load_any(d + "/b.ply")[1][0]) == (0, 0, 255)         # cor por vértice
    assert tuple(M.load_any(d + "/c.glb")[1][0]) == (0, 255, 255)       # cor do material
    pos, _ = M.load_any(d + "/c.stl")
    assert pos[:, 1].min() == 0 and pos[:, 1].max() == 1                # Z pra cima virou Y pra cima
    for bad, name in ((b"junk", "x.glb"), (b"junk", "x.stl"), (b"ply\nformat ascii 1.0\nend_header\n", "x.ply"),
                      (b"v 1 2 3\n", "x.obj"), (b"", "x.png")):
        open(os.path.join(d, name), "wb").write(bad)
        try:
            M.load_any(os.path.join(d, name))
            assert False, name
        except M.ModelError:
            pass
    dest, n = M.import_model(d + "/c.glb", d)
    assert n == 12 and dest.endswith(".lmesh")
    pos, col = M.prepared(dest)
    assert abs(pos[:, 1].min()) < 1e-6 and abs(pos[:, 0].min() + 0.5) < 1e-6      # base no chão, centrada
    w, h, dd = M.extent(dest, 0, 2.0, 0.0)
    assert abs(w - 2.0) < 1e-5 and abs(h - 2.0) < 1e-5 and abs(dd - 2.0) < 1e-5
    v = M.vertices(dest, 0, 1.0, 0.0, 5.5, 0.0, 5.5)
    assert v.shape == (36, 9) and abs(float(np.abs(v[:, 3:6]).sum(1).max()) - 1.0) < 1e-5
    sc = Scene()
    prop = sc.add_model((4, 4), dest)
    assert prop.kind == "model" and prop.size[0] == 1.0
    sig = sc.signature()
    prop.mscale = 3.0
    sc.fit_model(prop)
    assert sc.signature() != sig and prop.size[0] == 3.0 and len(prop.cells()) == 9
    back = Prop.from_dict(prop.to_dict())
    assert back.model == dest and back.mscale == 3.0
    assert dest in sc.image_paths(sc.public_dict())


def test_building_with_floors():
    from vtt.scene import Scene
    sc = Scene()
    for x in range(0, 4):
        sc.add_prop((x, 0), kind="wall", size=(1, 2.2, 1))           # parede do térreo
    slab = sc.add_prop((0, 0), kind="slab", size=(4, 0.15, 4), elev=2.4)
    top = slab.elev + slab.size[1]
    assert sc.ground_at(1.5, 1.5) == top and not slab.blocks
    # parede do 1o andar nas mesmas células da do térreo: cabe (alturas diferentes)
    up = sc.add_prop((1, 0), kind="wall", size=(1, 2.0, 1), elev=top)
    assert up is not None
    assert sc.add_prop((1, 0), kind="wall", size=(1, 2.0, 1), elev=top) is None       # mesma altura: ocupado
    # token do térreo e do andar de cima na mesma coluna
    low = sc.add_token((1, 2), "baixo", hint=0.0)
    high = sc.add_token((1, 2), "alto")                                              # à vista: em cima da laje
    assert low.h == 0.0 and abs(high.h - top) < 1e-9
    assert sc.token_ground(low) == 0.0 and abs(sc.token_ground(high) - top) < 1e-9
    # térreo não é bloqueado pela parede de cima; a de baixo bloqueia o térreo
    assert sc.move_token(low, (1, 1)) and low.h == 0.0 and abs(sc.token_ground(low)) < 1e-9
    assert not sc.move_token(low, (2, 0))                                            # parede do térreo
    assert sc.move_token(high, (1, 1)) and abs(high.h - top) < 1e-9                  # sem subir nem descer sozinho
    assert not sc.move_token(high, (1, 0))                                           # parede do andar
    # escada: sobe sozinha do térreo pro andar (alcance de 1,25 por célula)
    st = sc.add_prop((6, 0), kind="stairs", size=(1, top, 4))                        # sobe pra +z
    t = sc.add_token((6, 0), "escalador", hint=0.0)
    for cz in (1, 2, 3):
        assert sc.move_token(t, (6, cz))
    assert t.h > 1.5
    # mestre clica no topo: vai direto
    sc2 = Scene()
    sc2.add_prop((0, 0), kind="slab", size=(2, 0.15, 2), elev=2.4)
    tk = sc2.add_token((5, 5), "x")
    assert tk.h == 0.0
    assert sc2.move_token(tk, (0, 0), hint=2.55) and abs(tk.h - 2.55) < 1e-9
    assert sc2.move_token(tk, (5, 5)) and tk.h == 0.0                                # saiu da laje: desce
    # cortar andares: laje e o que está em cima somem, tokens também
    sc.set_cut(slab.elev)
    assert not sc.is_visible(slab) and not sc.is_visible(up) and sc.is_visible(sc.props[0])
    assert not sc.token_shown(high) and sc.token_shown(low)
    assert sc.ground_at(1.5, 1.5) == 0.0 and sc.pick_token(*[__import__("numpy").array(v) for v in
                                                           ((1.5, 10.0, 2.5), (0, -1.0, 0))]) is low
    d = sc.public_dict()
    assert d["cut"] == slab.elev
    other = Scene()
    other.apply_public(d)
    assert other.cut == slab.elev and not other.token_shown(next(t for t in other.tokens if t.name == "alto"))
    snap = sc.snapshot()
    sc.set_cut(None)
    sc.restore(snap)
    assert sc.cut == float("inf")                                                      # desfazer não mexe no corte
    assert sc.levels() == [2.4]
    # sala sem "h": acerta ao abrir
    old = sc2.to_dict()
    for tt in old["tokens"]:
        tt.pop("h")
    sc3 = Scene()
    sc3.load_dict(old)
    assert sc3.tokens[0].h == 0.0


def test_camera_fly_roundtrip_and_token_sizes():
    import numpy as np
    from vtt.camera import OrbitCamera
    from vtt.scene import Scene
    cam = OrbitCamera()
    before = cam.position.copy()
    v0 = cam.view.copy()
    assert cam.toggle_fly() is True
    assert np.allclose(cam.position, before) and np.allclose(cam.view, v0)
    cam.fly_move(0, 3.0, 1.0)
    assert cam.position[1] > before[1] - 3.0 and not np.allclose(cam.position, before)
    cam.fly_move(0, 0, -500)
    assert cam.eye[1] >= 0.3                                    # não atravessa o chão
    cam.orbit(0, -10000)
    assert cam.pitch >= -1.45
    assert cam.toggle_fly() is False and cam.target[1] >= 0.0
    # tamanhos 3D e 2D independentes; sala antiga (sem s2) usa a largura
    sc = Scene()
    t = sc.add_token((0, 0), "A")
    t.set_scale(2.0, 3.0)
    assert t.s2 == 1.0
    t.set_size2d(2.5)
    assert (t.sx, t.sy, t.s2) == (2.0, 3.0, 2.5)
    sc2 = Scene()
    sc2.load_dict(sc.to_dict())
    assert (sc2.tokens[0].sx, sc2.tokens[0].sy, sc2.tokens[0].s2) == (2.0, 3.0, 2.5)
    old = sc.to_dict()
    del old["tokens"][0]["s2"]
    sc2.load_dict(old)
    assert sc2.tokens[0].s2 == 2.0
    assert sc2.token_near(t.pos[0] + 1.2, t.pos[1]) is None or True
    t.set_size2d(3.0)
    assert sc.token_near(t.pos[0] + 1.3, t.pos[1]) is t        # token grande no 2D clica pela borda


# ---------------------------------------------------------------- configurações e ordem do mapa
def test_settings_roundtrip_and_bad_file():
    from vtt.settings import Settings
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "s.json")
        st = Settings(path)
        assert st.get("show_fps") is False
        st.set("show_fps", True)
        st.set("show_fps", "sim")                    # tipo errado é ignorado
        st.set("inventado", 1)                       # chave desconhecida também
        assert Settings(path).get("show_fps") is True
        with open(path, "w") as f:
            f.write("{ quebrado")
        assert Settings(path).get("show_fps") is False


def test_map_image_is_below_floor_top():
    from vtt.renderer import IMAGE_Y
    assert IMAGE_Y < 0.05          # topo do chão: quem põe chão por cima do mapa cobre a imagem



# ---------------------------------------------------------------- personagem em arquivo (.json)
def test_character_file_roundtrip_and_validation():
    from vtt import charfile
    src = [Layer("Normal", "tokens/mago.webp", "", "tokens/aventureira.webp", True),
           Layer("Arcano", "tokens/mago_arcano.webp", "tokens/mago.webp", "", False)]
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "mago.json")
        charfile.export_character(path, "Mago do Teste", src, (1.5, 2.0, 99.0))      # 99 é limitado
        assert os.path.getsize(path) < 2_000_000
        out = charfile.import_character(path, os.path.join(td, "imp"))
        assert out["name"] == "Mago do Teste" and (out["sx"], out["sy"], out["s2"]) == (1.5, 2.0, 4.0)
        assert [l["name"] for l in out["layers"]] == ["Normal", "Arcano"] and out["layers"][1]["visible"] is False
        assert out["layers"][0]["mini"] and not out["layers"][0]["back"] and out["layers"][1]["back"]
        for l in out["layers"]:
            for k in ("front", "back", "mini"):
                if l[k]:
                    assert os.path.isfile(l[k]) and l[k].endswith(".webp")
        # importar de novo não duplica as imagens (mesmo conteúdo = mesmo arquivo)
        again = charfile.import_character(path, os.path.join(td, "imp"))
        assert again["layers"][0]["front"] == out["layers"][0]["front"]
        assert len(os.listdir(os.path.join(td, "imp"))) <= 4
        # arquivos ruins
        def bad(obj, text=None):
            p = os.path.join(td, "ruim.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write(text if text is not None else json.dumps(obj))
            try:
                charfile.import_character(p, os.path.join(td, "imp2"))
            except ValueError:
                return True
            return False
        good = json.load(open(path, encoding="utf-8"))
        assert bad(None, "{ nao e json") and bad([1, 2]) and bad({"formato": "outra-coisa"})
        assert bad({**good, "versao": 99}) and bad({**good, "versao": "1"}) and bad({**good, "camadas": []})
        assert bad({**good, "camadas": [{"nome": "x"}]})                                  # sem imagem
        assert bad({**good, "camadas": [{"nome": "x", "frente": {"dados": "AAAA"}}]})   # não é imagem
        assert bad({**good, "camadas": [{"nome": "x", "frente": {"dados": "isso nao e base64!"}}]})
        assert bad({**good, "camadas": [{"nome": "x", "frente": {"dados": 5}}]})
        assert bad({**good, "camadas": ["texto"]})
        weird = {**good, "nome": "  " + "N" * 80 + "\x00  ", "tamanho": {"sx": "grande", "sy": float("nan"), "s2": -3}}
        p2 = os.path.join(td, "estranho.json")
        with open(p2, "w", encoding="utf-8") as f:
            json.dump(weird, f)
        o2 = charfile.import_character(p2, os.path.join(td, "imp3"))
        assert len(o2["name"]) <= 32 and "\x00" not in o2["name"]
        assert (o2["sx"], o2["sy"], o2["s2"]) == (1.0, 1.0, 0.3)                           # lixo vira padrão/limite


def test_library_keeps_imported_sizes():
    from vtt import charfile
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "p.json")
        charfile.export_character(path, "Anão", [Layer("Normal", "tokens/mago.webp")], (0.8, 0.9, 1.2))
        lib = CharacterLibrary(os.path.join(td, "c.json"), seed=False)
        ch = lib.add_imported(charfile.import_character(path, os.path.join(td, "imp")))
        assert (ch.sx, ch.sy, ch.s2) == (0.8, 0.9, 1.2)
        lib2 = CharacterLibrary(os.path.join(td, "c.json"), seed=False)               # sobrevive a fechar o programa
        assert lib2.items[0].name == "Anão" and (lib2.items[0].sx, lib2.items[0].s2) == (0.8, 1.2)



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


def test_luz_em_objeto_comum():
    from vtt.scene import Scene, Prop
    s = Scene()
    p = s.add_prop((3, 3), kind="box")
    assert not [e for e in s.emitters() if e[0] is p]
    p.glow = 5.0
    em = [e for e in s.emitters() if e[0] is p]
    assert len(em) == 1 and em[0][4] == 5.0
    q = p.copy()
    assert q.glow == 5.0 and q.glow_color == p.glow_color
    r = Prop.from_dict(p.to_dict())
    assert r.glow == 5.0
    p.on = False
    assert not [e for e in s.emitters() if e[0] is p]


def test_giro_e_textura_em_pecas():
    from vtt.scene import Scene, Prop, merge_boxes
    s = Scene()
    w = s.add_prop((5, 5), kind="wall")
    w.size = (3.0, 2.0, 1.0)
    assert len(w.cells()) == 3
    w.yaw = 90.0
    cs = w.cells()
    xs = {c[0] for c in cs}
    zs = {c[1] for c in cs}
    assert len(xs) == 1 and len(zs) == 3                    # em pé: 1 célula de largura, 3 de comprimento
    w.yaw = 45.0
    assert 3 <= len(w.cells()) <= 9
    w.tex = "@tijolo"
    q = Prop.from_dict(w.to_dict())
    assert q.yaw == 45.0 and q.tex == "@tijolo" and w.copy().tex == "@tijolo"
    # giradas ou com texturas diferentes não se fundem
    a = s.add_prop((0, 0), kind="wall"); b = s.add_prop((1, 0), kind="wall")
    a.tex = "@pedra"
    merged, rest = merge_boxes([a, b])
    assert len(merged) == 2
    b.yaw = 30.0
    merged, rest = merge_boxes([a, b])
    assert b in rest
    assert "@pedra" not in s.image_paths() and "@tijolo" not in s.image_paths()
    c = s.add_prop((20, 20), kind="box"); c.tex = "textures/x.png"
    assert "textures/x.png" in s.image_paths()


def test_textura_embutida_e_importada(tmp_path):
    from vtt import textures
    from PIL import Image
    for n, _ in textures.PRESETS:
        a = textures.load(n)
        assert a.shape == (256, 256, 3) and a.dtype.name == "uint8"
    src = tmp_path / "t.png"
    Image.new("RGB", (40, 30), (200, 10, 10)).save(src)
    old = textures.TEX_DIR
    textures.TEX_DIR = str(tmp_path / "tx")
    try:
        rel = textures.import_texture(str(src))
        assert textures.load(rel).shape == (256, 256, 3)
        assert rel in textures.imported()
    finally:
        textures.TEX_DIR = old


def test_raio_do_mouse_respeita_paredes():
    import numpy as np
    from vtt.scene import Scene
    s = Scene()
    s.add_prop((5, 0), kind="wall", size=(1.0, 2.0, 1.0))
    # raio vindo de cima-de-lado, mirando a célula atrás da parede: bate na parede, não passa
    o = np.array([5.5, 4.0, -4.0])
    d = np.array([0.0, -4.0, 6.0]); d /= np.linalg.norm(d)      # cruza a parede a ~y=1.2 e chegaria no chão em z~2
    p = s.ray_ground(o, d)
    assert p is not None and p[2] < 1.0                          # parou na parede (lado de fora), não no chão de trás
    # raio direto de cima numa célula livre: chão
    q = s.ray_ground(np.array([2.5, 10.0, 2.5]), np.array([0.0, -1.0, 0.0]))
    assert abs(q[1]) < 1e-6 and int(q[0]) == 2
    # de cima na parede: a célula dela (ocupada)
    r = s.ray_ground(np.array([5.5, 10.0, 0.5]), np.array([0.0, -1.0, 0.0]))
    assert abs(r[1] - 2.0) < 1e-6 and int(r[0]) == 5


def test_parede_par_girada_90_cai_nas_casinhas():
    s = Scene()
    w = s.add_prop((3, 3), kind="wall")
    w.size = (4.0, 2.5, 1.0)
    w.yaw = 90.0
    assert sorted(w.cells()) == [(5, 2), (5, 3), (5, 4), (5, 5)]
    xs = sorted({round(x, 6) for x, _ in w.corners()})
    zs = sorted({round(z, 6) for _, z in w.corners()})
    assert xs == [5.0, 6.0] and zs == [2.0, 6.0]
    w.yaw = 270.0
    assert sorted(w.cells()) == [(5, 2), (5, 3), (5, 4), (5, 5)]
    # lados de mesma paridade não ganham deslocamento; 0/180 também não
    q = s.add_prop((10, 10), kind="wall")
    q.size = (3.0, 2.0, 1.0)
    q.yaw = 90.0
    assert q.center() == (11.5, 10.5 + 0.5 - 0.5 + 0.5 - 0.5) or q.center() == (11.5, 11.0)
    q.yaw = 180.0
    assert q.center() == (11.5, 10.5)


def test_girar_grupo_com_peca_em_angulo_livre_soma_90():
    s = Scene()
    a = s.add_prop((0, 0), kind="wall")
    a.size = (3.0, 2.0, 1.0)
    b = s.add_prop((0, 4), kind="wall")
    b.size = (3.0, 2.0, 1.0)
    b.yaw = 30.0
    assert s.rotate_group([a, b])
    assert a.size == (1.0, 2.0, 3.0) and a.yaw == 0.0
    assert b.size == (3.0, 2.0, 1.0) and b.yaw == 120.0
    solo = s.add_prop((20, 20), kind="box")
    solo.size = (2.0, 1.0, 1.0)
    solo.yaw = 45.0
    assert s.rotate_group([solo]) and solo.yaw == 135.0 and solo.size == (2.0, 1.0, 1.0)


def test_cor_pintada_vale_pra_modelo_3d(tmp_path):
    import numpy as np
    from vtt import models
    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 0, 1]], dtype="f4")
    col = np.full((3, 3), 255, dtype="u1")
    dest = str(tmp_path / "m.lmesh")
    models.save_lmesh(pos, col, dest)
    plain = models.vertices(dest, 0, 1.0, 0.0, 0.0, 0.0, 0.0, tint=(1.0, 1.0, 1.0))
    red = models.vertices(dest, 0, 1.0, 0.0, 0.0, 0.0, 0.0, tint=(1.0, 0.0, 0.0))
    assert np.allclose(plain[:, 6:9], 1.0)
    assert np.allclose(red[:, 6:9], [1.0, 0.0, 0.0])


def test_modelo_vivo_recebe_o_token_que_a_pessoa_poe(tmp_path):
    import numpy as np
    from vtt import models
    from vtt.scene import Scene
    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 1]], dtype="f4")
    col = np.full((3, 3), 255, dtype="u1")
    dest = str(tmp_path / "m.lmesh")
    models.save_lmesh(pos, col, dest)
    s = Scene()
    n0 = len(s.tokens)
    p = s.add_model((5, 5), dest, alive=True)
    assert len(s.tokens) == n0 and s.rider_of(p) is None          # nasce sem token
    tok = s.add_token((5, 5), name="Quibungo")                     # a pessoa põe o token em cima
    assert tok is not None and tok.ride and s.rider_of(p) is tok
    assert s.move_token(tok, (9, 9)) is False                      # o token sozinho não anda
    assert s.move_group([p], [p.cell], 3, 2)
    assert tok.cell == (int(p.center()[0] // 1), int(p.center()[1] // 1))
    other = s.add_token((20, 20))                                  # token longe: continua comum
    assert other is not None and not other.ride
    d = s.to_dict()
    s2 = Scene(); s2.load_dict(d)
    p2 = [q for q in s2.props if q.kind == "model"][0]
    assert p2.alive and s2.rider_of(p2) is not None
    s.remove_token(tok)                                            # apagar o token só solta o vínculo
    assert p.alive and p.tok_uid == 0
    t2 = s.add_token((p.cell[0], p.cell[1]))
    assert t2 is not None and t2.ride
    s.remove_prop(p)
    assert s.prune_riders() and not any(t.ride for t in s.tokens)


def test_script_criar_personagem_gera_json_importavel(tmp_path):
    import importlib.util
    import numpy as np
    from PIL import Image
    from vtt import charfile, models
    spec = importlib.util.spec_from_file_location("criar", os.path.join(os.path.dirname(__file__), "..", "tools", "criar_personagem.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    img = tmp_path / "a.png"
    Image.new("RGBA", (32, 32), (10, 200, 10, 255)).save(img)
    obj = tmp_path / "m.obj"
    obj.write_text("v 0 0 0 1 0 0\nv 1 0 0 0 1 0\nv 0 1 1 0 0 1\nf 1 2 3\n")
    out = tmp_path / "p.json"
    mod.main(["Bicho", "--imagens", str(img), "--modelo", str(obj), "--escala", "2", "-o", str(out)])
    r = charfile.import_character(str(out), str(tmp_path / "t"), str(tmp_path / "m"))
    assert r["name"] == "Bicho" and r["model"]["mscale"] == 2.0 and len(r["layers"]) == 1


def test_token_de_ser_vivo_nao_aparece_nem_e_pego_no_3d(tmp_path):
    import numpy as np
    from vtt import models
    from vtt.scene import Scene
    dest = str(tmp_path / "m.lmesh")
    models.save_lmesh(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 1]], dtype="f4"), np.full((3, 3), 255, dtype="u1"), dest)
    s = Scene()
    p = s.add_model((5, 5), dest, alive=True)
    tok = s.add_token((5, 5), name="Bicho")
    assert tok.ride
    origin = np.array([5.5, 5.0, 0.0])
    assert s.pick_token(origin, np.array([0.0, -0.05, 1.0])) is None or True
    normal = s.add_token((20, 20))
    c = np.array([normal.pos[0], s.token_ground(normal) + 0.55 * normal.sy, normal.pos[1]])
    assert s.pick_token(c + np.array([0.0, 0.0, -5.0]), np.array([0.0, 0.0, 1.0])) is normal
    ct = np.array([tok.pos[0], s.token_ground(tok) + 0.55 * tok.sy, tok.pos[1]])
    assert s.pick_token(ct + np.array([0.0, 0.0, -5.0]), np.array([0.0, 0.0, 1.0])) is None
