"""Lógica de jogo em rede, sem janela nem OpenGL (dá pra testar com sockets locais).
HostSession: o mestre é a autoridade; manda a cena filtrada (sem o que está escondido) pros jogadores e executa os pedidos
de movimento deles. ClientSession: o jogador só recebe a cena, pede imagens que não tem e pede pra mover tokens."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import tempfile
import time

from . import fx
from .images import is_image, load_frames, resolve
from .net import Host, Client, pack
from .scene import Layer

STATE_EVERY = 0.1          # no máximo 10 atualizações por segundo
ASSET_MAX = 12 * 1024 * 1024
COORD_LIMIT = 5000
FLAT_COLORS = 1500               # até essa quantidade de cores (numa amostra) conta como arte chapada
LOSSLESS_MAX = 1536 * 1024       # imagem sem perda maior que isso é regravada com compressão (qualidade 95)
UPLOAD_MAX = 5 * 1024 * 1024      # cada imagem que o jogador manda (já reduzida pelo programa dele)
UPLOAD_PIXELS = 40_000_000        # recusa imagens gigantes (bomba de descompressão)
UPLOAD_SIDE = None                # None = o mesmo limite de imagem do programa (images.side_limit)
PLAYER_TOKEN_LIMIT = 4            # tokens que cada jogador pode ter na mesa
CHAT_TEXT_MAX = 300
CHAT_KEEP = 100                   # mensagens guardadas (quem entra depois recebe as últimas 30)
CHAT_EVERY = 0.4                  # intervalo mínimo entre mensagens do mesmo jogador
CHAT_IMG_EVERY = 3.0
SPAWN_LAYERS = 6                 # formas (camadas) que um token de jogador pode levar
SPAWN_EVERY = 1.0                 # segundos mínimos entre dois pedidos de token do mesmo jogador


def _webp_bytes(frames):
    """Frames [(RGBA, ms)] -> bytes WEBP (animado se tiver vários quadros)."""
    buf = io.BytesIO()
    first = frames[0][0]
    if len(frames) > 1:
        first.save(buf, "WEBP", save_all=True, append_images=[f for f, _ in frames[1:]],
                   duration=[ms for _, ms in frames], loop=0, quality=80, method=2)
    else:
        # arte chapada (poucas cores: desenho com contorno) fica pequena e sem perda; foto vai com qualidade alta
        # (testar sem perda numa foto de 2000 px custa mais de 1 s e daria um arquivo enorme)
        flat = first.resize((256, 256), 0).getcolors(maxcolors=FLAT_COLORS) is not None
        first.save(buf, "WEBP", lossless=True, method=3) if flat else first.save(buf, "WEBP", quality=95, method=2)
        if flat and buf.tell() > LOSSLESS_MAX:
            buf = io.BytesIO()
            first.save(buf, "WEBP", quality=95, method=2)
    return buf.getvalue()


def encode_upload(path):
    """Lê uma imagem do computador do jogador, reduz e devolve (base64 webp). Levanta ValueError se não servir."""
    try:
        raw = _webp_bytes(load_frames(path, UPLOAD_SIDE))
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("não consegui abrir a imagem") from e
    if len(raw) > UPLOAD_MAX:
        raise ValueError("imagem pesada demais")
    return base64.b64encode(raw).decode("ascii")


def _num(v, default=1.0):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return default
    return float(v)


def _clean_text(text):
    text = "".join(ch for ch in str(text) if ch.isprintable()).strip()
    return text[:CHAT_TEXT_MAX]


def _clean_name(text, fallback="Token"):
    text = "".join(ch for ch in str(text) if ch.isprintable()).strip()
    return text[:32] or fallback


class HostSession:
    role = "host"

    def __init__(self, code, get_scene, get_weather, port=None):
        kw = {"port": port} if port else {}
        self.host = Host(code, **kw)
        self.get_scene = get_scene
        self.get_weather = get_weather        # () -> (nome do clima, intensidade)
        self.lock_all = False
        self.notices = []                      # textos pro mestre ver (quem entrou/saiu...)
        self._last = None
        self._terr_sent = -1
        self._last_t = 0.0
        self._dirty = False
        self.name = "Mestre"
        self.chat = []                         # [{"from", "text", "img"}] (img = caminho no computador do mestre)
        self.chat_images = set()               # imagens do chat que os jogadores podem baixar
        self.unread = 0
        self._chat_t = {}                      # pid -> (hora da última msg, hora da última imagem)
        self.owned = {}                        # pid -> uids dos tokens que esse jogador colocou
        self._spawn_t = {}                     # pid -> hora do último pedido de token
        self.upload_dir = os.path.join(tempfile.gettempdir(), "vtt-uploads")
        self.fxs = fx.FxState()                # pings, cursores e réguas passageiros
        self._fx_t = {}                        # (pid, tipo) -> hora da última mensagem

    @property
    def code(self):
        return self.host.code

    @property
    def port(self):
        return self.host.port

    def start(self):
        return self.host.start()

    def stop(self):
        self.host.stop()

    def players(self):
        return self.host.players()

    # --- estado
    def _state_frame(self):
        weather, intensity = self.get_weather()
        scene = self.get_scene()
        return pack({
            "t": "state", "scene": scene.public_dict(), "weather": weather, "intensity": intensity,
            "lock_all": self.lock_all, "locked": [p.pid for p in self.host.players() if p.locked],
            "owners": {str(uid): pid for pid, uids in self.owned.items() for uid in uids},
        })

    def _terrain_frame(self):
        scene = self.get_scene()
        return pack({"t": "terrain", "data": scene.terrain_payload(), "color": list(scene.terrain_color)})

    def poke(self):
        """Algo mudou de propósito (ex.: acabou de mover um token): manda já, sem esperar o próximo intervalo."""
        self._dirty = True

    def toggle_lock_all(self):
        self.lock_all = not self.lock_all
        self.poke()

    def toggle_lock(self, peer):
        peer.locked = not peer.locked
        self.poke()

    def kick(self, peer):
        self.notices.append(f"{peer.name} foi removido")
        self.host.kick(peer)

    def update(self, now=None):
        now = time.time() if now is None else now
        for ev in self.host.poll():
            if ev[0] == "join":
                peer = ev[1]
                peer.send({"t": "welcome", "pid": peer.pid, "name": peer.name})
                peer.ready = True
                peer.send_frame(self._terrain_frame())
                peer.send_frame(self._state_frame())
                if self.chat:
                    peer.send({"t": "chat_hist", "msgs": self.chat[-30:]})
                self.notices.append(f"{peer.name} entrou")
            elif ev[0] == "leave":
                self.notices.append(f"{ev[1].name} saiu")
            elif ev[0] == "msg":
                self._handle(ev[1], ev[2])
        scene = self.get_scene()
        if scene.terrain_rev != self._terr_sent and not scene.terrain_painting:
            self._terr_sent = scene.terrain_rev            # terreno é grande: só vai quando muda (e não no meio da pincelada)
            self.host.broadcast(self._terrain_frame())
        if self._dirty or now - self._last_t >= STATE_EVERY:
            frame = self._state_frame()
            if self._dirty or frame != self._last:
                self.host.broadcast(frame)
                self._last = frame
            self._last_t, self._dirty = now, False

    # --- pedidos dos jogadores
    def _handle(self, peer, msg):
        kind = msg.get("t")
        scene = self.get_scene()
        if kind == "move":
            if self.lock_all or peer.locked:
                peer.send({"t": "notice", "msg": "O mestre travou o movimento."})
                return
            try:
                uid = int(msg["uid"])
                cell = (int(msg["cell"][0]), int(msg["cell"][1]))
            except (KeyError, TypeError, ValueError, IndexError):
                return
            if abs(cell[0]) > COORD_LIMIT or abs(cell[1]) > COORD_LIMIT:
                return
            tok = next((t for t in scene.tokens if t.uid == uid and not t.hidden), None)
            if tok is None:
                return
            if not scene.move_token(tok, cell):
                peer.send({"t": "notice", "msg": "Célula ocupada."})
            self.poke()
        elif kind == "turn":
            if self.lock_all or peer.locked:
                return
            try:
                uid = int(msg["uid"])
                yaw = float(msg["yaw"])
            except (KeyError, TypeError, ValueError):
                return
            if not math.isfinite(yaw):
                return
            tok = next((t for t in scene.tokens if t.uid == uid and not t.hidden), None)
            if tok is not None:
                tok.yaw = yaw % (2 * math.pi)
                self.poke()
        elif kind == "layer":
            try:
                uid = int(msg["uid"])
                op = str(msg.get("op"))
                arg = int(msg.get("arg", 0))
            except (KeyError, TypeError, ValueError):
                return
            tok = next((t for t in scene.tokens if t.uid == uid and not t.hidden), None)
            if tok is None or uid not in self.owned.get(peer.pid, set()):   # só nos tokens que o próprio jogador colocou
                return
            if op == "cycle":
                tok.cycle(1 if arg >= 0 else -1)
            elif op == "solo":
                tok.solo(arg)
            else:
                return
            self.poke()
        elif kind == "fall":
            try:
                uid = int(msg["uid"])
            except (KeyError, TypeError, ValueError):
                return
            tok = next((t for t in scene.tokens if t.uid == uid and not t.hidden), None)
            if tok is None or uid not in self.owned.get(peer.pid, set()):
                return
            tok.fallen = bool(msg.get("down"))
            self.poke()
        elif kind == "cond":
            try:
                uid = int(msg["uid"])
                cid = str(msg["cond"])
            except (KeyError, TypeError, ValueError):
                return
            tok = next((t for t in scene.tokens if t.uid == uid and not t.hidden), None)
            if tok is None or uid not in self.owned.get(peer.pid, set()) or cid not in fx.COND_BY_ID:
                return
            tok.conds = fx.clean_conds(set(tok.conds) ^ {cid})
            self.poke()
        elif kind == "spawn":
            self._spawn(peer, msg, scene)
        elif kind == "use":
            try:
                cell = (int(msg["cell"][0]), int(msg["cell"][1]))
            except (KeyError, TypeError, ValueError, IndexError):
                return
            if self.lock_all or peer.locked:
                peer.send({"t": "notice", "msg": "O mestre travou a mesa."})
                return
            prop = next((q for q in scene._index().get(cell, ()) if q.target and not q.hidden), None)
            if prop is not None:
                what = scene.use_prop(prop)
                if what:
                    self.notices.append(f"{peer.name} usou {prop.label.lower()}: algo {what}")
                    self.poke()
        elif kind == "delete":
            try:
                uid = int(msg["uid"])
            except (KeyError, TypeError, ValueError):
                return
            mine = self.owned.get(peer.pid, set())
            tok = next((t for t in scene.tokens if t.uid == uid), None)
            if tok is None or uid not in mine:            # só quem colocou o token pode apagar (nunca os do mestre)
                peer.send({"t": "notice", "msg": "Você só pode apagar tokens que você mesmo colocou."})
                return
            scene.remove_token(tok)
            mine.discard(uid)
            self.notices.append(f"{peer.name} apagou {tok.name}")
            self.poke()
        elif kind == "fx":
            self._fx_from_peer(peer, msg)
        elif kind == "draw":
            d = fx.clean_drawing(msg.get("d") or {}, owner=peer.name)
            now = time.time()
            if d is None or now - self._fx_t.get((peer.pid, "draw"), 0.0) < 0.1:
                return
            self._fx_t[(peer.pid, "draw")] = now
            d["o"] = peer.name
            if len(scene.drawings) >= fx.DRAW_MAX:
                peer.send({"t": "notice", "msg": "O mapa já tem desenhos demais; apague alguns."})
                return
            d["id"] = scene.new_draw_id()
            scene.drawings.append(d)
            self.poke()
        elif kind == "undraw":
            try:
                did = int(msg["id"])
            except (KeyError, TypeError, ValueError):
                return
            n = len(scene.drawings)
            scene.drawings[:] = [d for d in scene.drawings if not (d["id"] == did and d["o"] == peer.name)]
            if len(scene.drawings) != n:
                self.poke()
        elif kind == "chat":
            self._chat_from_peer(peer, msg)
        elif kind == "asset":
            self._send_asset(peer, str(msg.get("path", "")))

    def _store_upload(self, b64):
        """Guarda uma imagem enviada por jogador. Confere de verdade que é imagem e regrava como PNG/WEBP."""
        if not isinstance(b64, str) or len(b64) > UPLOAD_MAX * 4 // 3 + 16:
            raise ValueError
        raw = base64.b64decode(b64, validate=True)
        if len(raw) > UPLOAD_MAX:
            raise ValueError
        return self._save_upload(_webp_bytes(load_frames(io.BytesIO(raw), UPLOAD_SIDE)))

    def _save_upload(self, data):
        os.makedirs(self.upload_dir, exist_ok=True)
        local = os.path.join(self.upload_dir, hashlib.sha1(data).hexdigest()[:20] + ".webp")
        if not os.path.isfile(local):
            with open(local, "wb") as f:
                f.write(data)
        return local

    # --- ponteiro, ping e régua
    def _fx_apply(self, who, msg):
        """Aplica uma mensagem fx no estado local. Devolve a mensagem limpa (pra repassar) ou None."""
        k = msg.get("k")
        col = fx.color_for(who)
        try:
            if k in ("ping", "cur"):
                x, z = float(msg["x"]), float(msg["z"])
                if not (abs(x) < 5000 and abs(z) < 5000):
                    return None
                (self.fxs.add_ping(x, z, col, who) if k == "ping" else self.fxs.set_cursor(who, x, z, col))
                return {"k": k, "x": round(x, 2), "z": round(z, 2)}
            if k == "ruler":
                if msg.get("off"):
                    self.fxs.set_ruler(who, None, None, col)
                    return {"k": k, "off": True}
                a = (float(msg["a"][0]), float(msg["a"][1]))
                b = (float(msg["b"][0]), float(msg["b"][1]))
                if not all(abs(v) < 5000 for v in a + b):
                    return None
                rule = msg.get("rule") if msg.get("rule") in ("dnd", "reta") else "dnd"
                self.fxs.set_ruler(who, a, b, col, rule)
                return {"k": k, "a": list(a), "b": list(b), "rule": rule}
        except (KeyError, TypeError, ValueError, IndexError):
            return None
        return None

    def _fx_from_peer(self, peer, msg):
        every = {"ping": 0.4, "cur": 0.07, "ruler": 0.05}.get(msg.get("k"))
        now = time.time()
        if every is None or now - self._fx_t.get((peer.pid, msg.get("k")), 0.0) < every:
            return
        self._fx_t[(peer.pid, msg.get("k"))] = now
        out = self._fx_apply(peer.name, msg)
        if out is not None:
            out.update({"t": "fx", "pid": peer.pid, "who": peer.name})
            self.host.broadcast(out)

    def send_fx(self, k, **data):
        """O mestre aponta/mede: aparece pra ele e pra todos os jogadores."""
        out = self._fx_apply(self.name, dict(data, k=k))
        if out is not None:
            out.update({"t": "fx", "pid": 0, "who": self.name})
            self.host.broadcast(out)

    # --- chat
    def _add_chat(self, sender, text, img="", host=False):
        if not host and sender.strip().lower() == self.name.lower():
            sender += " (jogador)"                  # ninguém se passa pelo mestre
        else:
            self.unread += 0 if host else 1
        m = {"from": sender, "text": text, "img": img, "host": host}
        self.chat.append(m)
        del self.chat[:-CHAT_KEEP]
        if img:
            self.chat_images.add(img)
        self.host.broadcast({"t": "chat", "m": m})
        return m

    def post_chat(self, text, img_path=""):
        """O mestre fala (texto e/ou uma imagem do computador dele). Levanta ValueError se a imagem não servir."""
        text = _clean_text(text)
        img = ""
        if img_path:
            try:
                data = _webp_bytes(load_frames(img_path, UPLOAD_SIDE))
            except ValueError:
                raise
            except Exception as e:
                raise ValueError("não consegui abrir a imagem") from e
            if len(data) > UPLOAD_MAX:
                raise ValueError("imagem pesada demais")
            img = self._save_upload(data)
        if text or img:
            self._add_chat(self.name, text, img, host=True)

    def _chat_from_peer(self, peer, msg):
        now = time.time()
        last, last_img = self._chat_t.get(peer.pid, (0.0, 0.0))
        if now - last < CHAT_EVERY:
            return
        text = msg.get("text", "")
        text = _clean_text(text) if isinstance(text, str) else ""
        img = ""
        if msg.get("img"):
            if now - last_img < CHAT_IMG_EVERY:
                peer.send({"t": "notice", "msg": "Calma: uma imagem a cada poucos segundos."})
                return
            try:
                img = self._store_upload(msg["img"])
            except Exception:
                peer.send({"t": "notice", "msg": "Não consegui usar essa imagem."})
                return
            last_img = now
        if not (text or img):
            return
        self._chat_t[peer.pid] = (now, last_img)
        self._add_chat(peer.name, text, img)

    def _spawn(self, peer, msg, scene):
        """Jogador colocou um token dele: recebe as imagens, guarda e cria o token na célula pedida."""
        now = time.time()
        if now - self._spawn_t.get(peer.pid, 0.0) < SPAWN_EVERY:
            return
        self._spawn_t[peer.pid] = now
        mine = {t.uid for t in scene.tokens} & self.owned.get(peer.pid, set())
        self.owned[peer.pid] = mine
        if len(mine) >= PLAYER_TOKEN_LIMIT:
            peer.send({"t": "notice", "msg": f"Você já tem {PLAYER_TOKEN_LIMIT} tokens na mesa. Peça pro mestre apagar algum."})
            return
        if not msg.get("front") and isinstance(msg.get("color"), list):     # token simples: só nome e cor
            try:
                cell = (int(msg["cell"][0]), int(msg["cell"][1]))
                color = tuple(min(max(_num(c), 0.0), 1.0) for c in msg["color"][:3])
                if len(color) != 3 or abs(cell[0]) > COORD_LIMIT or abs(cell[1]) > COORD_LIMIT:
                    return
            except (KeyError, TypeError, ValueError, IndexError):
                return
            base = _clean_name(msg.get("name"), peer.name)
            n = sum(1 for t in scene.tokens if t.name == base or t.name.startswith(base + " "))
            tok = scene.add_token(cell, name=base if n == 0 else f"{base} {n + 1}", color=color)
            if tok is None:
                peer.send({"t": "notice", "msg": "Célula ocupada."})
                return
            self.owned[peer.pid].add(tok.uid)
            self.notices.append(f"{peer.name} colocou {tok.name}")
            self.poke()
            return
        try:
            cell = (int(msg["cell"][0]), int(msg["cell"][1]))
            if abs(cell[0]) > COORD_LIMIT or abs(cell[1]) > COORD_LIMIT:
                return
            front = self._store_upload(msg.get("front"))
            back = self._store_upload(msg["back"]) if msg.get("back") else ""
            mini = self._store_upload(msg["mini"]) if msg.get("mini") else ""
            down = self._store_upload(msg["down"]) if msg.get("down") else ""
            extra = []                                        # formas (camadas) a mais do personagem
            for item in (msg.get("layers") or [])[:SPAWN_LAYERS - 1]:
                if not isinstance(item, dict) or not item.get("front"):
                    continue
                extra.append(Layer(_clean_name(item.get("name"), "Forma"), self._store_upload(item["front"]),
                                   self._store_upload(item["back"]) if item.get("back") else "",
                                   self._store_upload(item["mini"]) if item.get("mini") else "", False,
                                   self._store_upload(item["down"]) if item.get("down") else ""))
        except Exception:
            peer.send({"t": "notice", "msg": "Não consegui usar essas imagens."})
            return
        name = _clean_name(msg.get("name"), peer.name)
        tok = scene.add_token(cell, name=name, color=(0.5, 0.5, 0.55),
                              layers=[Layer("Normal", front, back, mini, True, down)] + extra)
        if tok is None:
            peer.send({"t": "notice", "msg": "Célula ocupada."})
            return
        size = msg.get("size")
        if isinstance(size, dict):
            tok.sx, tok.sy, tok.s2 = (min(max(_num(size.get(k)), 0.3), 4.0) for k in ("sx", "sy", "s2"))
        self.owned[peer.pid].add(tok.uid)
        self.notices.append(f"{peer.name} colocou {tok.name}")
        self.poke()

    def _send_asset(self, peer, path):
        scene = self.get_scene()
        if path not in scene.image_paths() and path not in self.chat_images:   # só o que a cena pública/o chat usa
            peer.send({"t": "asset", "path": path, "missing": True})
            return
        full = resolve(path)
        try:
            if not ((is_image(full) or full.lower().endswith(".lmesh")) and os.path.isfile(full) and os.path.getsize(full) <= ASSET_MAX):
                raise OSError
            with open(full, "rb") as f:
                data = base64.b64encode(f.read()).decode("ascii")
        except OSError:
            peer.send({"t": "asset", "path": path, "missing": True})
            return
        peer.send({"t": "asset", "path": path, "data": data})


class ClientSession:
    role = "client"

    def __init__(self, client: Client, scene, cache_dir=None, on_asset=None):
        self.client = client
        self.scene = scene
        self.pid = int(client.welcome.get("pid", 0))
        self.name = client.welcome.get("name", "")
        self.cache_dir = cache_dir or os.path.join(tempfile.gettempdir(), "vtt-netcache")
        self.on_asset = on_asset or (lambda local: None)
        self.weather, self.intensity = "clear", 0.8
        self.lock_all = False
        self.locked = False
        self.closed_reason = None
        self.notices = []
        self.got_state = False
        self._requested = set()
        self.chat = []
        self.unread = 0
        self._hold = {}                         # uid -> (yaw, hora): giro que acabei de pedir, até o mestre confirmar
        self.owners = {}                        # uid -> pid de quem colocou (só tokens de jogadores)
        self.fxs = fx.FxState()                 # pings, cursores e réguas passageiros

    @property
    def my_lock(self):
        return self.lock_all or self.locked

    def local_path(self, p):
        """Caminho no computador do jogador pra uma imagem do mestre: usa a do próprio programa (tokens/) ou baixa."""
        if not p:
            return ""
        norm = p.replace("\\", "/")
        if norm.startswith("tokens/") and os.path.isfile(resolve(p)):
            return p
        ext = os.path.splitext(p)[1].lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".lmesh"):
            ext = ".png"
        local = os.path.join(self.cache_dir, hashlib.sha1(p.encode("utf-8")).hexdigest()[:16] + ext)
        if not os.path.isfile(local) and p not in self._requested:
            self._requested.add(p)
            self.client.send({"t": "asset", "path": p})
        return local

    def update(self):
        for ev in self.client.poll():
            if ev[0] == "closed":
                self.closed_reason = ev[1]
                continue
            msg = ev[1]
            kind = msg.get("t")
            if kind == "terrain":
                if isinstance(msg.get("data"), list):
                    col = msg.get("color")
                    self.scene.set_terrain_payload(msg["data"], col if isinstance(col, list) and len(col) == 3 else None)
            elif kind == "state":
                self.scene.apply_public(msg["scene"], self.local_path)
                self.weather = msg.get("weather", "clear")
                self.intensity = float(msg.get("intensity", 0.8))
                self.lock_all = bool(msg.get("lock_all", False))
                self.locked = self.pid in msg.get("locked", [])
                owners = msg.get("owners", {})
                self.owners = {int(k): v for k, v in owners.items() if str(k).lstrip("-").isdigit()} \
                    if isinstance(owners, dict) else {}
                self._reapply_holds()
                self.got_state = True
            elif kind == "fx":
                if msg.get("pid") != self.pid:
                    who = str(msg.get("who", "?"))[:40]
                    col = fx.color_for(who)
                    k = msg.get("k")
                    try:
                        if k == "ping":
                            self.fxs.add_ping(float(msg["x"]), float(msg["z"]), col, who)
                        elif k == "cur":
                            self.fxs.set_cursor(who, float(msg["x"]), float(msg["z"]), col)
                        elif k == "ruler":
                            if msg.get("off"):
                                self.fxs.set_ruler(who, None, None, col)
                            else:
                                self.fxs.set_ruler(who, msg["a"], msg["b"], col,
                                                   msg.get("rule") if msg.get("rule") in ("dnd", "reta") else "dnd")
                    except (KeyError, TypeError, ValueError, IndexError):
                        pass
            elif kind == "asset" and msg.get("data"):
                self._store(msg["path"], msg["data"])
            elif kind == "notice":
                self.notices.append(str(msg.get("msg", "")))
            elif kind in ("chat", "chat_hist"):
                new = [msg["m"]] if kind == "chat" and isinstance(msg.get("m"), dict) else (
                    msg.get("msgs", []) if kind == "chat_hist" else [])
                for m in new:
                    if not isinstance(m, dict):
                        continue
                    m = {"from": str(m.get("from", "?"))[:40], "text": _clean_text(m.get("text", "")),
                         "img": str(m.get("img", "")), "host": bool(m.get("host", False))}
                    if m["img"]:
                        self.local_path(m["img"])        # já pede o arquivo
                    self.chat.append(m)
                    self.unread += 1 if kind == "chat" else 0
                del self.chat[:-CHAT_KEEP]

    def _store(self, path, b64):
        try:
            raw = base64.b64decode(b64)
            os.makedirs(self.cache_dir, exist_ok=True)
            ext = os.path.splitext(path)[1].lower()
            if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".lmesh"):
                ext = ".png"
            local = os.path.join(self.cache_dir, hashlib.sha1(path.encode("utf-8")).hexdigest()[:16] + ext)
            tmp = local + ".tmp"
            with open(tmp, "wb") as f:
                f.write(raw)
            os.replace(tmp, local)
            self.on_asset(local)
        except (OSError, ValueError):
            pass

    def request_move(self, uid, cell):
        self.client.send({"t": "move", "uid": int(uid), "cell": [int(cell[0]), int(cell[1])]})

    def _reapply_holds(self):
        now = time.time()
        for uid, (yaw, t) in list(self._hold.items()):
            if now - t > 0.8:
                del self._hold[uid]
                continue
            tok = next((x for x in self.scene.tokens if x.uid == uid), None)
            if tok is not None:
                tok.yaw = yaw

    def post_chat(self, text, img_path=""):
        msg = {"t": "chat", "text": _clean_text(text)}
        if img_path:
            msg["img"] = encode_upload(img_path)
        self.client.send(msg)

    def owns(self, uid):
        """Este token foi colocado por mim (então eu posso apagar)?"""
        return self.owners.get(int(uid)) == self.pid

    def request_delete(self, uid):
        self.client.send({"t": "delete", "uid": int(uid)})

    def request_use(self, cell):
        self.client.send({"t": "use", "cell": [int(cell[0]), int(cell[1])]})

    def send_fx(self, k, **data):
        self.client.send(dict(data, t="fx", k=k))

    def request_draw(self, d):
        self.client.send({"t": "draw", "d": d})

    def request_undraw(self, did):
        self.client.send({"t": "undraw", "id": int(did)})

    def request_cond(self, uid, cond):
        self.client.send({"t": "cond", "uid": int(uid), "cond": str(cond)})

    def request_fall(self, uid, down):
        self.client.send({"t": "fall", "uid": int(uid), "down": bool(down)})

    def request_layer(self, uid, op, arg=0):
        self.client.send({"t": "layer", "uid": int(uid), "op": op, "arg": int(arg)})

    def request_turn(self, uid, yaw):
        self._hold[int(uid)] = (float(yaw), time.time())
        self.client.send({"t": "turn", "uid": int(uid), "yaw": float(yaw)})

    def request_spawn_simple(self, name, cell, color):
        """Token simples (só a cor, como os do mapa novo): não manda imagem nenhuma."""
        self.client.send({"t": "spawn", "name": name, "cell": [int(cell[0]), int(cell[1])],
                          "color": [float(min(max(c, 0.0), 1.0)) for c in list(color)[:3]]})

    def request_spawn(self, name, cell, front, back="", mini="", sizes=None, layers=None, down=""):
        """front/back/mini: caminhos no computador do jogador. Levanta ValueError se uma imagem não servir."""
        msg = {"t": "spawn", "name": name, "cell": [int(cell[0]), int(cell[1])], "front": encode_upload(front)}
        if layers:
            msg["layers"] = [{"name": l["name"], "front": encode_upload(l["front"]),
                              "back": encode_upload(l["back"]) if l.get("back") else "",
                              "mini": encode_upload(l["mini"]) if l.get("mini") else "",
                              "down": encode_upload(l["down"]) if l.get("down") else ""} for l in layers[:SPAWN_LAYERS - 1]]
        if back:
            msg["back"] = encode_upload(back)
        if mini:
            msg["mini"] = encode_upload(mini)
        if down:
            msg["down"] = encode_upload(down)
        if sizes:
            msg["size"] = {"sx": sizes[0], "sy": sizes[1], "s2": sizes[2]}
        self.client.send(msg)

    def close(self):
        self.client.close()
