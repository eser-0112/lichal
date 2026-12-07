"""Rede de verdade, em localhost: servidor do mestre + clientes, sem janela."""
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vtt.net import Client, Host, NetError, clean_name, make_code, split_address  # noqa: E402
from vtt.scene import Scene  # noqa: E402
from vtt.session import ClientSession, HostSession  # noqa: E402

_PORT = [47960]


def _port():
    _PORT[0] += 12
    return _PORT[0]


def pump(sessions, secs=0.6):
    end = time.time() + secs
    while time.time() < end:
        for s in sessions:
            s.update()
        time.sleep(0.02)


def join(hs, code="AB12", name="Ana", cache=None):
    """Conecta um jogador (a thread principal precisa bombear o servidor pra mandar o welcome)."""
    cl, box = Client(), {}

    def work():
        try:
            box["w"] = cl.connect(f"127.0.0.1:{hs.port}", code, name)
        except NetError as e:
            box["err"] = str(e)

    t = threading.Thread(target=work)
    t.start()
    end = time.time() + 6
    while t.is_alive() and time.time() < end:
        hs.update()
        time.sleep(0.02)
    t.join()
    if "err" in box:
        raise NetError(box["err"])
    return ClientSession(cl, Scene(), cache or tempfile.mkdtemp())


def _host(scene, weather=("clear", 0.8)):
    hs = HostSession("AB12", lambda: scene, lambda: weather, port=_port())
    hs.start()
    return hs


def test_code_and_helpers():
    code = make_code()
    assert len(code) == 4 and not set(code) & set("01OI")
    assert split_address("10.0.0.5") == ("10.0.0.5", 47800) and split_address("10.0.0.5:47801") == ("10.0.0.5", 47801)
    assert clean_name("  Ana\n  Maria  ") == "Ana Maria" and clean_name("") == "Jogador" and len(clean_name("x" * 99)) == 20


def test_join_state_hidden_never_sent():
    scene = Scene.demo()
    secret = scene.tokens[1]
    secret.hidden = True
    scene.props[0].hidden = True
    hs = _host(scene, ("rain", 0.5))
    try:
        cs = join(hs)
        pump([hs, cs])
        assert cs.got_state and cs.weather == "rain" and cs.intensity == 0.5
        assert [t.name for t in cs.scene.tokens] == [t.name for t in scene.tokens if not t.hidden]
        assert len(cs.scene.props) == len(scene.props) - 1
        raw = repr(cs.scene.to_dict())
        assert secret.name not in raw                      # o escondido nem chegou no computador do jogador
        secret.hidden = False
        pump([hs, cs])
        assert secret.name in [t.name for t in cs.scene.tokens]      # mostrar aparece
        cs.close()
    finally:
        hs.stop()


def test_wrong_code_ban_and_full_room():
    hs = _host(Scene())
    try:
        for _ in range(5):
            try:
                join(hs, code="ZZZZ")
                assert False
            except NetError as e:
                assert "errado" in str(e)
        try:
            join(hs, code="AB12")                          # certo, mas o IP já foi bloqueado
            assert False
        except NetError as e:
            assert "tentativas" in str(e)
    finally:
        hs.stop()
    hs = _host(Scene())
    hs.host.max_players = 2
    try:
        a, b = join(hs, name="A"), join(hs, name="B")
        try:
            join(hs, name="C")
            assert False
        except NetError as e:
            assert "cheia" in str(e)
        a.close(); b.close()
    finally:
        hs.stop()


def test_move_lock_and_kick():
    scene = Scene.demo()
    hs = _host(scene)
    try:
        cs = join(hs)
        pump([hs, cs])
        tok = cs.scene.tokens[0]
        cs.request_move(tok.uid, (6, 6))
        pump([hs, cs])
        assert scene.tokens[0].cell == (6, 6) and tok.cell == (6, 6) and cs.scene.tokens[0] is tok
        peer = hs.players()[0]
        hs.toggle_lock(peer)
        pump([hs, cs])
        assert cs.my_lock
        cs.request_move(tok.uid, (7, 7))
        pump([hs, cs])
        assert scene.tokens[0].cell == (6, 6) and any("travou" in n for n in cs.notices)
        hs.toggle_lock(peer)
        hs.toggle_lock_all()
        pump([hs, cs])
        assert cs.my_lock and cs.lock_all
        hs.toggle_lock_all()
        scene.add_prop((8, 8), kind="wall")
        cs.request_move(tok.uid, (8, 8))                   # parede: o mestre recusa
        cs.request_move(99999, (1, 1))                     # token que não existe
        cs.client.send({"t": "move", "uid": "x", "cell": "?"})   # lixo não derruba o servidor
        pump([hs, cs])
        assert scene.tokens[0].cell == (6, 6)
        hs.kick(peer)
        pump([hs, cs], 0.8)
        assert cs.closed_reason and "removeu" in cs.closed_reason
    finally:
        hs.stop()


def test_player_spawn_with_sizes_clamped():
    data = os.path.join(os.path.dirname(__file__), "data")
    scene = Scene.demo()
    hs = _host(scene)
    hs.upload_dir = tempfile.mkdtemp()
    try:
        cs = join(hs)
        pump([hs, cs])
        cs.request_spawn("Gigante", (12, 12), os.path.join(data, "teste_frente.png"), sizes=(2.0, 3.0, 99.0))
        pump([hs, cs], 1.0)
        tok = scene.tokens[-1]
        assert tok.name == "Gigante" and (tok.sx, tok.sy, tok.s2) == (2.0, 3.0, 4.0)
        time.sleep(1.1)
        msg = {"t": "spawn", "name": "Lixo", "cell": [13, 12], "size": {"sx": "x", "sy": float("nan"), "s2": True}}
        from vtt.session import encode_upload
        msg["front"] = encode_upload(os.path.join(data, "teste_frente.png"))
        cs.client.send(msg)
        pump([hs, cs], 1.0)
        lixo = scene.tokens[-1]
        assert lixo.name == "Lixo" and (lixo.sx, lixo.sy, lixo.s2) == (1.0, 1.0, 1.0)
    finally:
        hs.stop()



def test_player_deletes_only_own_token():
    data = os.path.join(os.path.dirname(__file__), "data")
    scene = Scene.demo()
    hs = _host(scene)
    hs.upload_dir = tempfile.mkdtemp()
    try:
        ana = join(hs, name="Ana")
        bia = join(hs, name="Bia")
        pump([hs, ana, bia])
        ana.request_spawn("Da Ana", (14, 14), os.path.join(data, "teste_frente.png"))
        pump([hs, ana, bia], 3.0)
        mine = scene.tokens[-1]
        assert mine.name == "Da Ana"
        assert ana.owns(mine.uid) and not bia.owns(mine.uid)                  # só a dona sabe que é dela
        assert not ana.owns(scene.tokens[0].uid)                              # token do mestre não é de ninguém
        n = len(scene.tokens)
        bia.request_delete(mine.uid)                                          # outra jogadora tenta
        ana.request_delete(scene.tokens[0].uid)                               # e a dona tenta apagar o do mestre
        ana.client.send({"t": "delete", "uid": "lixo"})
        pump([hs, ana, bia])
        assert len(scene.tokens) == n and any("só pode apagar" in x for x in bia.notices)
        ana.request_delete(mine.uid)
        pump([hs, ana, bia], 1.0)
        assert len(scene.tokens) == n - 1 and mine not in scene.tokens
        assert all(t.uid != mine.uid for t in bia.scene.tokens) and any("apagou" in x for x in hs.notices)
        assert not ana.owns(mine.uid)
    finally:
        hs.stop()



def test_player_turn_and_spawn_com_imagens():
    import math
    data = os.path.join(os.path.dirname(__file__), "data")
    scene = Scene.demo()
    hs = _host(scene)
    hs.upload_dir = tempfile.mkdtemp()
    try:
        cs = join(hs)
        pump([hs, cs])
        tok = cs.scene.tokens[0]
        cs.request_turn(tok.uid, 2.0)
        pump([hs, cs])
        assert abs(scene.tokens[0].yaw - 2.0) < 1e-6 and abs(tok.yaw - 2.0) < 1e-6
        cs.client.send({"t": "turn", "uid": tok.uid, "yaw": float("nan")})
        cs.client.send({"t": "turn", "uid": "x", "yaw": "y"})
        pump([hs, cs])
        assert abs(scene.tokens[0].yaw - 2.0) < 1e-6
        scene.tokens[0].hidden = True                      # escondido: jogador nem sabe que existe
        cs.request_turn(tok.uid, 1.0)
        pump([hs, cs])
        assert abs(scene.tokens[0].yaw - 2.0) < 1e-6
        scene.tokens[0].hidden = False

        n = len(scene.tokens)
        cs.request_spawn("Jogadora", (9, 9), os.path.join(data, "teste_frente.png"), os.path.join(data, "teste_costas.png"),
                         os.path.join(data, "teste_mini.png"))
        pump([hs, cs], 4.0)                                # imagens grandes (2000 px) levam um pouco mais pra codificar
        assert len(scene.tokens) == n + 1
        jogadora = scene.tokens[-1]
        assert jogadora.name == "Jogadora" and jogadora.cell == (9, 9) and len(jogadora.layers) == 1
        assert all(os.path.isfile(p) for p in (jogadora.layers[0].front, jogadora.layers[0].back, jogadora.layers[0].mini))
        assert len(cs.scene.tokens) == n + 1               # o jogador também vê, e as imagens descem pra ele
        pump([hs, cs], 1.0)
        local = cs.local_path(jogadora.layers[0].front)
        assert os.path.isfile(local)

        # GIF animado continua animado depois de passar pelo mestre
        from vtt.images import load_frames
        time.sleep(1.1)
        cs.request_spawn("Gif", (30, 0), os.path.join(data, "anim.gif"))
        pump([hs, cs], 1.0)
        gif = scene.tokens[-1]
        assert gif.name == "Gif" and len(load_frames(gif.layers[0].front)) == 3
        cs.request_move(gif.uid, (31, 0))
        pump([hs, cs])
        n += 2
        try:
            cs.request_spawn("Ruim", (40, 0), os.path.join(data, "quebrada.png"))
            assert False
        except ValueError:
            pass

        # limite por jogador, ocupada, e lixo
        time.sleep(1.1)
        cs.request_spawn("Jogadora", (9, 9), os.path.join(data, "teste_frente.png"))
        pump([hs, cs], 3.0)
        assert len(scene.tokens) == n and any("ocupada" in x for x in cs.notices)
        for i in range(6):
            time.sleep(1.05)
            cs.request_spawn(f"K{i}", (20 + i, 0), os.path.join(data, "teste_frente.png"))
            pump([hs, cs], 2.0)
        assert len(scene.tokens) == n + 2                  # 4 por jogador no total (já tinha 2)
        assert any("já tem" in x for x in cs.notices)
        time.sleep(1.05)
        cs.client.send({"t": "spawn", "name": "x", "cell": [1, 1], "front": "AAAA"})   # não é imagem
        cs.client.send({"t": "spawn", "name": "x", "cell": "?", "front": 5})
        pump([hs, cs])
        assert len(scene.tokens) == n + 2
    finally:
        hs.stop()


def test_chat_text_image_history_and_impersonation():
    data = os.path.join(os.path.dirname(__file__), "data")
    scene = Scene.demo()
    hs = _host(scene)
    hs.upload_dir = tempfile.mkdtemp()
    try:
        a = join(hs, name="Ana")
        pump([hs, a])
        hs.post_chat("Bem-vindos!")
        a.post_chat("Oi mestre")
        pump([hs, a])
        assert [m["text"] for m in hs.chat] == ["Bem-vindos!", "Oi mestre"]
        assert [m["text"] for m in a.chat] == ["Bem-vindos!", "Oi mestre"]
        assert a.chat[0]["host"] and not a.chat[1]["host"] and a.chat[1]["from"] == "Ana"
        assert hs.unread == 1 and a.unread == 2
        # quem entra depois recebe o histórico
        b = join(hs, name="Beto")
        pump([hs, a, b])
        assert [m["text"] for m in b.chat] == ["Bem-vindos!", "Oi mestre"]
        # imagem animada: mestre e jogador, e a outra ponta consegue baixar
        time.sleep(0.5)
        a.post_chat("olha isso", os.path.join(data, "anim.gif"))
        pump([hs, a, b], 1.0)
        m = hs.chat[-1]
        assert m["img"] and m["from"] == "Ana" and b.chat[-1]["img"] == m["img"]
        from vtt.images import load_frames
        assert len(load_frames(m["img"])) == 3
        pump([hs, a, b], 1.0)
        assert os.path.isfile(b.local_path(m["img"]))
        hs.post_chat("", os.path.join(data, "teste_frente.png"))
        pump([hs, a, b], 0.6)
        assert hs.chat[-1]["host"] and hs.chat[-1]["img"] and a.chat[-1]["img"]
        try:
            hs.post_chat("x", os.path.join(data, "quebrada.png"))
            assert False
        except ValueError:
            pass
        n = len(hs.chat)
        time.sleep(0.5)
        a.client.send({"t": "chat", "text": "ok", "img": "naoeimagem"})      # imagem falsa: recusada, texto não vaza
        a.client.send({"t": "chat", "text": 5})
        a.client.send({"t": "chat"})
        pump([hs, a, b])
        assert len(hs.chat) == n and any("imagem" in x for x in a.notices)
        # flood: a maioria é barrada
        for i in range(30):
            a.post_chat(f"spam {i}")
        pump([hs, a], 0.5)
        assert len(hs.chat) < n + 6
        # texto enorme é cortado; ninguém é "Mestre"
        time.sleep(0.5)
        a.post_chat("x" * 5000)
        pump([hs, a])
        assert len(hs.chat[-1]["text"]) == 300
        # só imagens do chat/cena saem do servidor (nada de /etc/passwd)
        a.client.send({"t": "asset", "path": "/etc/passwd"})
        pump([hs, a])
        assert not os.path.isfile(a.local_path("/etc/passwd"))
    finally:
        hs.stop()


def test_asset_transfer_whitelist():
    d = tempfile.mkdtemp()
    img = os.path.join(d, "heroi.png")
    from PIL import Image
    Image.new("RGBA", (8, 8), (200, 30, 30, 255)).save(img)
    scene = Scene()
    tok = scene.add_token((0, 0), "Heroi")
    tok.add_layer(img)                                     # caminho absoluto fora de tokens/
    hs = _host(scene)
    cache = tempfile.mkdtemp()
    got = []
    try:
        cs = join(hs, cache=cache)
        cs.on_asset = got.append
        pump([hs, cs], 1.0)
        local = cs.scene.tokens[0].layers[0].front
        assert local.startswith(cache) and os.path.getsize(local) == os.path.getsize(img) and got == [local]
        cs.client.send({"t": "asset", "path": "/etc/passwd"})      # fora da cena: recusa
        cs.client.send({"t": "asset", "path": os.path.join(d, "../" + os.path.basename(d) + "/heroi.png")})
        pump([hs, cs])
        assert len(os.listdir(cache)) == 1
        cs.close()
    finally:
        hs.stop()


def test_host_leaves_and_client_notices():
    hs = _host(Scene())
    cs = join(hs)
    pump([hs, cs])
    hs.stop()
    pump([cs], 0.6)
    assert cs.closed_reason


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


def test_player_formas_do_proprio_token():
    data = os.path.join(os.path.dirname(__file__), "data")
    scene = Scene.demo()
    hs = _host(scene)
    hs.upload_dir = tempfile.mkdtemp()
    try:
        cs = join(hs)
        pump([hs, cs])
        cs.request_spawn("Forma", (9, 9), os.path.join(data, "teste_frente.png"),
                         layers=[{"name": "Lobo", "front": os.path.join(data, "teste_costas.png")}])
        pump([hs, cs], 1.0)
        mine = scene.tokens[-1]
        assert [l.name for l in mine.layers] == ["Normal", "Lobo"] and [l.visible for l in mine.layers] == [True, False]
        cs.request_layer(mine.uid, "solo", 1)
        pump([hs, cs], 0.5)
        assert [l.visible for l in mine.layers] == [False, True]
        cs.request_layer(mine.uid, "cycle", 1)
        pump([hs, cs], 0.5)
        assert [l.visible for l in mine.layers] == [True, False]
        cs.request_fall(mine.uid, True)
        pump([hs, cs], 0.5)
        assert mine.fallen
        cs.request_fall(scene.tokens[0].uid, True)               # token do mestre: ignora
        pump([hs, cs], 0.5)
        assert not scene.tokens[0].fallen
        other = scene.tokens[0]                                   # token do mestre: jogador não mexe
        before = [l.visible for l in other.layers]
        cs.request_layer(other.uid, "solo", 0)
        pump([hs, cs], 0.5)
        assert [l.visible for l in other.layers] == before
    finally:
        hs.stop()


def test_ping_cursor_ruler_draw_and_condition_over_the_network():
    scene = Scene.demo()
    hs = _host(scene)
    try:
        ana, bia = join(hs, name="Ana"), join(hs, name="Bia")
        pump([hs, ana, bia])
        ana.send_fx("ping", x=3.5, z=4.5)
        ana.send_fx("cur", x=1.0, z=2.0)
        ana.send_fx("ruler", a=[0.5, 0.5], b=[4.5, 3.5], rule="dnd")
        ana.send_fx("ping", x=1e9, z=0)                    # fora do limite: ignorado
        pump([hs, ana, bia])
        assert len(bia.fxs.pings) == 1 and bia.fxs.pings[0][:2] == (3.5, 4.5)      # os outros veem
        assert len(hs.fxs.pings) == 1 and "Ana" in hs.fxs.cursors and "Ana" in hs.fxs.rulers
        assert not ana.fxs.pings                                                    # quem mandou não duplica
        hs.send_fx("ping", x=9.5, z=9.5)
        pump([hs, ana, bia])
        assert any(p[:2] == (9.5, 9.5) for p in ana.fxs.pings) and any(p[:2] == (9.5, 9.5) for p in hs.fxs.pings)
        ana.send_fx("ruler", off=True)
        pump([hs, ana, bia])
        assert "Ana" not in bia.fxs.rulers
        prims = bia.fxs.primitives()
        assert any(p[0] == "ring" for p in prims) and any(p[0] == "text" for p in prims)

        # desenho: o jogador desenha, todos recebem; só o dono apaga o dele
        ana.request_draw({"k": "line", "pts": [[0, 0], [3, 3]], "c": [1, 0, 0], "w": 0.1})
        ana.request_draw({"k": "nada", "pts": [[0, 0]], "c": [1, 0, 0]})                 # lixo
        pump([hs, ana, bia], 0.8)
        assert len(scene.drawings) == 1 and scene.drawings[0]["o"] == "Ana"
        assert len(bia.scene.drawings) == 1 and bia.scene.drawings[0]["id"] == scene.drawings[0]["id"]
        bia.request_undraw(scene.drawings[0]["id"])                                      # não é dono
        pump([hs, ana, bia])
        assert len(scene.drawings) == 1
        ana.request_undraw(scene.drawings[0]["id"])
        pump([hs, ana, bia])
        assert scene.drawings == [] and bia.scene.drawings == []

        # condição só no token que o jogador colocou
        t0 = scene.tokens[0]
        ana.request_cond(t0.uid, "cego")
        pump([hs, ana, bia])
        assert t0.conds == []
        hs.owned[ana.pid] = {t0.uid}                       # agora o token é dela
        ana.request_cond(t0.uid, "cego")
        ana.request_cond(t0.uid, "voando")                 # condição que não existe: ignorada
        pump([hs, ana, bia])
        assert t0.conds == ["cego"] and bia.scene.tokens[0].conds == ["cego"]
        ana.request_cond(t0.uid, "cego")
        pump([hs, ana, bia])
        assert t0.conds == []
    finally:
        hs.stop()


def test_player_places_simple_color_token_without_images():
    scene = Scene.demo()
    hs = _host(scene)
    try:
        ana = join(hs, name="Ana")
        pump([hs, ana])
        n0 = len(scene.tokens)
        ana.request_spawn_simple("Guerreiro", (30, 30), (0.85, 0.25, 0.25))
        pump([hs, ana], 0.8)
        assert len(scene.tokens) == n0 + 1
        tok = scene.tokens[-1]
        assert tok.name == "Guerreiro" and tok.cell == (30, 30) and tuple(round(c, 2) for c in tok.color) == (0.85, 0.25, 0.25)
        assert not tok.layers and tok.uid in hs.owned[next(iter(hs.owned))]       # é dela: pode mexer e apagar
        ana.client.send({"t": "spawn", "name": "x", "cell": [31, 30], "color": ["a", None, 3]})   # lixo: ignorado
        ana.client.send({"t": "spawn", "name": "x", "cell": [10 ** 9, 0], "color": [1, 0, 0]})
        pump([hs, ana], 0.8)
        assert len(scene.tokens) == n0 + 1
    finally:
        hs.stop()
