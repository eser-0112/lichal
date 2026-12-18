#!/usr/bin/env python3
"""Tifão — VTT 2.5D — janela GLFW + moderngl. Sem engine.

Vistas (Tab troca): Mapa 3D | Dividido | Tabuleiro 2D (só grade e minis, visto de cima).
Personagens: nome + imagem de frente + costas + mini 2D (aba "Meus" > "+ Personagem").
Mapa: aba "Mapa" (caixa, parede, porta, chão, planta, luz, texto) + ferramenta Construir.

Mouse
  botão direito + arrastar ... girar/tilt (3D) ou mover (2D)       clique curto no direito .. cancelar
  botão do meio + arrastar ... mover a câmera (WASD também)        scroll .................. zoom
  clique esquerdo ............ usa a ferramenta atual              arrastar do painel ...... colocar token
  arrastar o token selecionado ... gira pra onde o mouse aponta    Ctrl+clique ............. abre o link
  Construir/Apagar: segure e arraste pra pintar várias células

Teclado
  V T B X ..... ferramentas     1..9 ........ clima (limpo, chuva, tempestade, neve, neblina, areia, cinzas...)
  Tab ......... troca a vista   Esc ......... cancela / desmarca
  Ctrl+Z ...... desfaz          Ctrl+Y ou Ctrl+Shift+Z ... refaz        Ctrl+D ... duplica
  R / Shift+R . gira (token 45 graus, porta troca de lado)     F ... vira o token (frente <-> costas)
  O ........... abre/fecha porta, liga/desliga luz        Q / E .... troca a camada do token
  setas / PgUp PgDn ... largura, profundidade e altura do objeto selecionado
  Delete ...... remove          [ ] ......... hora (Shift = 2h)    Espaço ... tempo automático
  F5 / F9 ..... salvar / carregar scene.json     F11 ... tela cheia
"""
import functools
import json
import math
import random
import os
import re
import queue
import shutil
import threading
import sys
import time

import glfw
import moderngl
import numpy as np

from vtt.board2d import Board2D, Camera2D
from vtt import colorpick
from vtt.camera import OrbitCamera
from vtt import charfile, fx, images, single
from vtt.characters import CharacterLibrary
from vtt.objects import ObjectLibrary
from vtt.prefabs import PrefabLibrary, rotate_clip
from vtt import textures
from vtt.environment import WEATHER_FX, apply_weather, environment
from vtt.filedialog import FilePicker
from vtt.images import ROOT, FONT_KEYS, ImageCache, check_image, is_image, normalize_path, pretty_name, resolve
from vtt.dd2vtt import parse as parse_dd2vtt
from vtt.video import VideoJob, is_video
from vtt.links import normalize_link, open_link
from vtt.mapimport import import_image
from vtt.net import Client, NetError, local_addresses
from vtt.session import ClientSession, HostSession
from vtt.mathx import ray_plane_y
from vtt.panels import LEFT_W, PRESETS, PROP_COLORS, RIGHT_W, VIEWS, WEATHERS, draw_chat, draw_clean_button, draw_panels, draw_video_progress
from vtt.renderer import Renderer
from vtt.rooms import RoomStore
from vtt.scene import BUILD_PALETTE, ELEV_MAX, KINDS, MODEL_SCALE, MERGE_KINDS, ROT_KINDS, TEX_KINDS, TOP_KINDS, STACKABLE, WALK_MAX, Prop, Scene
from vtt import models as models3d
from vtt.settings import Settings
from vtt.mods import ModManager
from vtt.start import StartScreen
from vtt.ui import UI

AUTOSAVE_SECS = 60.0
GROUP_SIZEABLE = ("box", "wall", "door", "floor", "relief", "slab", "stairs", "ramp", "ceiling", "plant")
CLICK_SLOP = 6.0  # px: abaixo disso é clique, acima é arraste
VIEW_ORDER = [k for k, _ in VIEWS]
HISTORY_MAX = 100
HISTORY_PROP_BUDGET = 400_000     # mapas grandes guardam menos passos de desfazer (cada passo copia o mapa todo)
COALESCE_SECS = 0.9  # mudanças contínuas (slider, arrastar) da mesma coisa viram um passo só no Ctrl+Z
TEXT_LIMITS = {"folder": 24, "character": 32, "layer": 32, "text": 80, "link": 400, "color": 7}
AREA_MAX = 40000        # células numa área só (200 x 200)
PAINT_TOOLS = ("brush", "bucket")
EDIT_TOOLS = ("box", "erase", "brush", "bucket", "area", "terrain", "object")
TERRAIN_MODES = ("up", "down", "level", "smooth")


def host_only(fn):
    """Ação que só o mestre (ou quem joga sozinho) pode fazer: o jogador conectado é ignorado."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if self.is_player:
            self.say("Só o mestre pode fazer isso", 1.5)
            return None
        return fn(self, *args, **kwargs)
    return wrapper


class App:
    mods = None
    single = None          # trava de janela única (vtt/single.py)
    build_yaw = 0.0
    area_hollow = False
    pip = None            # câmera ao vivo: {"name": str, "v": estado da vista} ou None
    _pip_n = 0
    PIP_W, PIP_H = 384, 216

    def set_pip(self, v, name="Câmera"):
        """Abre (ou troca) a janelinha de câmera ao vivo com a vista `v` (mesmo formato do mod Câmeras)."""
        self.pip = {"name": str(name), "v": dict(v)}
        self._pip_n = 0

    def close_pip(self):
        self.pip = None
        self.renderer._release_pfbo()

    def _pip_camera(self):
        v = self.pip["v"]
        cam = type(self.camera)()
        cam.target[:] = v["t"]
        cam.distance, cam.yaw, cam.pitch = float(v["d"]), float(v["yaw"]), float(v["pitch"])
        cam.fly = bool(v.get("fly", False))
        cam.eye[:] = v["eye"]
        return cam

    _target_wait = False  # esperando clicar na célula que o gatilho selecionado vai controlar
    _attach_wait = False  # esperando clicar no token que vai carregar o selecionado
    _attach_sit = False   # esse "carregar" é de montaria (sentar), não de colar encolhido
    _ruler = None        # medição da régua em andamento
    _pen = None          # desenho em andamento
    chat_open = False
    _hit_y = None          # altura do chão clicado no 3D (escolhe o andar certo)
    chat_text = ""
    chat_t = 0.0           # hora da última mensagem (a caixa aparece uns segundos)
    _chat_n = 0
    ui_hidden = False      # F1: esconde painéis (visão limpa)
    show_fps = False       # F3: mostra o FPS no canto
    light_quality = 0      # 0 alta (8 luzes), 1 média (4 luzes, alcance até 14), 2 baixa (2 luzes, até 10)
    render_scale = 1.0     # resolução do 3D: 1.0, 0.75 ou 0.5 (menos pixels = mais FPS em placa fraca)
    show_msgs = True       # F4: avisos sobre as ações aparecem na barra de baixo
    show_terrain_2d = True  # cor do relevo no tabuleiro 2D (liga/desliga)
    hex_focus = False      # campo hex do seletor de cor (no painel) recebendo teclas
    area = None            # ferramenta Área: (x0, z0, x1, z1) em células, inclusive
    _area_drag = None
    paint = None           # cor do Pincel/Balde: {"hsv": (h, s, v), "name": "#RRGGBB"}
    fps = 0.0
    settings = None
    _link_ask = ("", 0.0)  # jogador: último link de objeto clicado e quando
    pending_spawn = None   # jogador: token dele esperando a célula onde vai entrar
    _turn_sent = 0.0
    net = None        # HostSession (mestre com a sala aberta) | ClientSession (jogador) | None
    _join = None
    screen = "room"   # "start" (tela inicial) | "room" (dentro de uma sala)
    room = None
    mode = "edit"     # "play" (jogar: mapa travado) | "edit" (editar mapa); os testes com App falso usam edit
    sel_group = ()    # vários objetos selecionados (modo Editar)
    char_folder = None  # pasta em exibição na aba Meus (None = todas, "" = sem pasta)
    obj_folder = None   # idem na aba 3D (objetos)
    object_source = -1  # objeto 3D armado pra colocar
    tok_group = ()    # vários tokens selecionados (Shift+clique ou retângulo); o primeiro é a âncora
    clipboard = ()    # copiados com Ctrl+C: [(dx, dz, Prop)]
    pasting = False   # colando: a cópia acompanha o cursor
    numfield = None   # campo numérico em edição: {"id": ..., "text": ...}
    _move = None
    _box = None
    _just = None

    def __init__(self):
        if not glfw.init():
            sys.exit("Falha ao iniciar o GLFW")
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
        glfw.window_hint(glfw.SAMPLES, 4)
        self.win = glfw.create_window(1366, 768, "Tifão", None, None)
        if not self.win:
            glfw.terminate()
            sys.exit("Não consegui criar a janela (precisa de OpenGL 3.3)")
        glfw.make_context_current(self.win)
        glfw.swap_interval(1)

        self.ctx = moderngl.create_context()
        self.images = ImageCache(self.ctx)
        self.renderer = Renderer(self.ctx, self.images)
        self.board2d = Board2D(self.ctx, self.images)
        self.board2d.texts = self.renderer.texts
        try:
            scale = glfw.get_window_content_scale(self.win)[0]
        except Exception:
            scale = 1.0
        self.ui = UI(self.ctx, scale, self.images)
        self.camera = OrbitCamera()
        self.cam2d = Camera2D()
        self.scene = Scene()
        self.store = RoomStore()
        self.start = StartScreen(self.store)
        self.screen = "start"
        self.room = None
        self._saved_snapshot = None
        self._autosave_at = 0.0
        self.menu_scene = Scene.demo()      # cena que roda ao fundo da tela inicial
        self.menu_scene.hour = 17.5
        self.menu_cam = OrbitCamera()
        self.menu_cam.distance = 17.0
        self.characters = CharacterLibrary()
        self.objects = ObjectLibrary()
        self.prefabs = PrefabLibrary()
        self.picker = FilePicker()   # (a pasta lembrada é ligada quando as configurações carregam)

        # estado da interface (lido pelos painéis)
        self.tool = "select"
        self.tab = "tokens"
        self.token_source = ("preset", 0)   # ("preset", i) | ("char", i)
        self.build_kind = "box"             # o que a ferramenta Construir coloca
        self.build_yaw = 0.0                # giro (graus) do que a ferramenta Construir coloca: R gira antes de pôr
        self.area_hollow = False            # Área: só o contorno (sala oca)
        self.view_mode = "3d"
        self.weather = "clear"
        self.intensity = 0.8
        self.selected = None                # token selecionado
        self.sel_prop = None                # objeto do mapa selecionado
        self.auto_time = False
        self.settings = Settings()
        self.picker.dirs = dict(self.settings.get("last_dirs") or {})
        self.picker.on_change = lambda d: self.settings.set("last_dirs", d)
        images.set_max_side(self.settings.get("max_image_side"))
        self.mods = ModManager(self.settings, self)
        self.mods.start()
        self.paint = self.color_state((0.62, 0.25, 0.22))
        self.show_fps = bool(self.settings.get("show_fps"))
        self.show_msgs = bool(self.settings.get("show_msgs"))
        self.light_quality = int(self.settings.get("light_quality") or 0) % 3
        self.apply_light_quality()
        self.draw_distance = int(self.settings.get("draw_distance") or 0) % len(self.DRAW_STEPS)
        self.renderer.reach_cap = self.DRAW_STEPS[self.draw_distance]
        self.render_scale = float(self.settings.get("render_scale") or 1.0)
        if self.render_scale not in (1.0, 0.75, 0.5):
            self.render_scale = 1.0
        self.show_terrain_2d = bool(self.settings.get("terrain_2d"))
        self.video_job = None
        self.video_queue = []
        self.left_scroll = self.left_max_scroll = 0      # painéis laterais rolam com o mouse
        self.right_scroll = self.right_max_scroll = 0
        self.bg_jobs = []
        self.ghost = None          # cor (preset) ou caminho de imagem (personagem) sendo arrastado
        self.status = ""
        self._status_until = 0.0
        self.lib_scroll = 0
        self.dialog = None         # janela "novo personagem / camada / texto / link"
        self.mode = "play"
        self.sel_group = []
        self.clipboard = []
        self.pasting = False
        self.numfield = None
        self._move = None          # arrastar objetos selecionados pra outro lugar
        self._box = None           # retângulo de seleção

        self.history = []          # snapshots anteriores (Ctrl+Z)
        self.redo_stack = []
        self._coalesce = (None, 0.0)

        self.hover = None
        self._drag = None          # "orbit" | "pan3d" | "pan2d"
        self._last = (0.0, 0.0)
        self._lpress = None        # (x, y, vista, mods) do clique esquerdo no tabuleiro
        self._rpress = None
        self._fx_local = fx.FxState()          # pings/réguas quando não há sala aberta
        self.ruler_rule = "dnd"                # regra da diagonal da régua (fx.RULES)
        self._ruler = None                     # medição em andamento: {"view","a","b","active"}
        self.draw_kind = "pen"                 # pen | line | arrow | rect | circle
        self.draw_color = 0
        self.draw_width = 1
        self._pen = None                       # desenho em andamento: {"view","kind","pts"}
        self._cur_t = 0.0
        self._paint = None         # arrastar pintando com Construir/Apagar
        self._terr = None          # pincel de terreno em uso: {before, old}
        self.terr = {"mode": "up", "radius": 3.0, "strength": 1.5, "target": 1.0}
        self._turn = None          # arrastar o token selecionado pra girar
        self._drag_item = None     # ("preset", i) | ("char", i) arrastado do painel
        self._drag_from = (0.0, 0.0)

        glfw.set_mouse_button_callback(self.win, self.on_button)
        glfw.set_cursor_pos_callback(self.win, self.on_cursor)
        glfw.set_scroll_callback(self.win, self.on_scroll)
        glfw.set_key_callback(self.win, self.on_key)
        glfw.set_char_callback(self.win, self.on_char)
        glfw.set_drop_callback(self.win, self.on_drop)

    # ------------------------------------------------------------ propriedades usadas pelos painéis
    @property
    def hour(self):
        return self.scene.hour

    def say(self, msg, secs=3.0):
        if not self.show_msgs:      # avisos desligados (F4 ou botão "Avisos"): a barra só mostra a dica da ferramenta
            return
        self.status = msg
        self._status_until = time.time() + secs

    def token_label(self):
        kind, i = self.token_source
        if kind == "preset":
            return PRESETS[i][0]
        items = self.characters.items
        return items[i].name if 0 <= i < len(items) else "?"

    @property
    def is_player(self):
        return self.net is not None and self.net.role == "client"

    @property
    def is_host(self):
        return self.net is not None and self.net.role == "host"

    @property
    def editing(self):
        return self.mode == "edit"

    @property
    def has_selection(self):
        return self.selected is not None or self.sel_prop is not None or bool(self.sel_group)

    def props_selected(self):
        """Objetos do mapa selecionados (um ou vários)."""
        if self.sel_group:
            return list(self.sel_group)
        return [self.sel_prop] if self.sel_prop is not None else []

    def select_props(self, props):
        props = [p for p in props if p in self.scene.props]
        self.selected = None
        if len(props) == 1:
            self.sel_prop, self.sel_group = props[0], []
        else:
            self.sel_prop, self.sel_group = None, props

    @host_only
    def toggle_mode(self):
        """M: alterna Jogar/Editar. Jogar trava o mapa (some tudo que é de construção)."""
        self.mode = "play" if self.editing else "edit"
        self.pasting = False
        self.numfield = None
        if not self.editing:
            self.sel_prop, self.sel_group = None, []
            if self.tool in EDIT_TOOLS:
                self.tool = "select"
            self.area = None
            if self.tab in ("map", "objs"):
                self.tab = "tokens"
        self.say("Modo Editar: mexa no mapa (M volta pro Jogar)" if self.editing else
                 "Modo Jogar: o mapa fica travado", 2.5)

    @property
    def target(self):
        """O que está selecionado (token ou objeto do mapa)."""
        return self.selected if self.selected is not None else self.sel_prop

    # ------------------------------------------------------------ salas (tela inicial <-> sala)
    def open_room(self, room):
        """Carrega a sala e entra nela."""
        self.stop_net()
        scene = self.store.load_scene(room)
        self.scene = scene
        self.room = room
        self.screen = "room"
        self.selected = self.sel_prop = None
        self.dialog = None
        self.history, self.redo_stack, self._coalesce = [], [], (None, 0.0)
        self.tool, self.tab = "select", "tokens"
        self.mode, self.sel_group, self.pasting, self.numfield = "play", [], False, None
        self.camera = OrbitCamera()
        self.cam2d = Camera2D()
        self._saved_snapshot = scene.snapshot()
        self._autosave_at = time.time() + AUTOSAVE_SECS
        self.say(f"Sala \"{room.name}\" aberta", 3.0)

    def save_room(self, quiet=False):
        if self.room is None:
            return
        try:
            self.store.save_scene(self.room, self.scene)
            self._saved_snapshot = self.scene.snapshot()
            if not quiet:
                self.say(f"Sala \"{self.room.name}\" salva", 2.0)
        except OSError as e:
            self.say(f"Não consegui salvar: {e}", 5.0)

    def leave_room(self):
        """Salva e volta pra tela inicial."""
        if self.room is not None:
            self.save_room(quiet=True)
        self.stop_net()
        self.room = None
        self.screen = "start"
        self.selected = self.sel_prop = None
        self.sel_group, self.pasting, self.numfield = [], False, None
        self.dialog = None
        self.start.go("menu")
        self.start.refresh()

    # ------------------------------------------------------------ rede
    def start_hosting(self, code):
        """Abre a sala pros jogadores entrarem (IP + código)."""
        self.stop_net()
        sess = HostSession(code, lambda: self.scene, lambda: (self.weather, self.intensity))
        try:
            sess.start()
        except NetError as e:
            self.say(str(e), 6.0)
            return False
        self.net = sess
        self.net_ips = local_addresses()
        ip = self.net_ips[0][0] if self.net_ips else "?"
        self.say(f"Sala aberta pra jogadores: {ip}:{sess.port}  código {code}", 10.0)
        return True

    def stop_net(self):
        if self.net is not None:
            try:
                self.net.close() if self.net.role == "client" else self.net.stop()
            except Exception:
                pass
        self.net = None

    def join_room(self, address, code, name):
        """Tenta entrar na sala de um mestre (numa thread, pra janela não congelar)."""
        if self._join is not None:
            return
        client, box = Client(), queue.Queue()

        def work():
            try:
                client.connect(address, code, name)
                box.put(("ok", None))
            except NetError as e:
                box.put(("err", str(e)))
            except Exception as e:  # nunca deixa a janela esperando pra sempre
                box.put(("err", f"Erro ao conectar: {e}"))

        self._join = {"client": client, "box": box, "address": address}
        self.start.error, self.start.status = "", "Conectando..."
        threading.Thread(target=work, daemon=True).start()

    def poll_join(self):
        job = self._join
        if job is None:
            return
        try:
            kind, why = job["box"].get_nowait()
        except queue.Empty:
            return
        self._join = None
        self.start.status = ""
        if kind == "err":
            self.start.error = why
            return
        self.enter_client(job["client"])

    def enter_client(self, client):
        self.stop_net()
        self.scene = Scene()
        self.net = ClientSession(client, self.scene, on_asset=lambda local: self.images.forget(local))
        self.room = None
        self.screen = "room"
        self.selected = self.sel_prop = None
        self.sel_group, self.pasting, self.numfield, self.dialog = [], False, None, None
        self.history, self.redo_stack, self._coalesce = [], [], (None, 0.0)
        self.tool, self.tab, self.mode, self.auto_time = "select", "tokens", "play", False
        self.camera, self.cam2d = OrbitCamera(), Camera2D()
        self.say(f"Conectado como {self.net.name}", 4.0)

    def net_update(self, dt):
        self.poll_join()
        n = self.net
        if n is None:
            return
        n.update()
        if len(getattr(n, "chat", ())) != self._chat_n:
            if len(n.chat) > self._chat_n:
                self.chat_t = time.time()
            self._chat_n = len(n.chat)
        if self.chat_open:
            n.unread = 0
        for msg in n.notices:
            self.say(msg, 3.0)
        n.notices.clear()
        if n.role == "client":
            self.weather, self.intensity = n.weather, n.intensity
            if n.closed_reason:
                why = n.closed_reason
                self.leave_room()
                self.start.error = why

    @host_only
    def toggle_hidden(self):
        """H: esconde/mostra dos jogadores o selecionado (token ou objetos)."""
        items = self.token_targets() if self.selected is not None else self.props_selected()
        if not items:
            return
        before = self.snap()
        new = not all(i.hidden for i in items)
        for i in items:
            i.hidden = new
        self.commit(before)
        if self.is_host:
            self.net.poke()
        self.say("Escondido dos jogadores" if new else "Visível pros jogadores", 2.0)

    # ------------------------------------------------------------ histórico (Ctrl+Z / Ctrl+Y)
    def _sel_index(self):
        if self.selected is not None and self.selected in self.scene.tokens:
            return ("tok", self.scene.tokens.index(self.selected))
        if self.sel_prop is not None and self.sel_prop in self.scene.props:
            return ("prop", self.scene.props.index(self.sel_prop))
        return None

    def snap(self):
        return {"scene": self.scene.snapshot(), "sel": self._sel_index()}

    def commit(self, before, key=None):
        """Registra `before` no histórico se a cena mudou desde então. Devolve True se mudou.
        Com `key`, mudanças seguidas da mesma coisa (slider, arraste) viram um passo só."""
        self.scene.prune_riders()
        self.scene.prune_attached()
        if self.scene.snapshot() == before["scene"]:
            return False
        now = time.time()
        if key is not None and key == self._coalesce[0] and now - self._coalesce[1] < COALESCE_SECS:
            self._coalesce = (key, now)
            return True
        self.history.append(before)
        del self.history[:-HISTORY_MAX]
        total = sum(len(h["scene"].get("props", ())) for h in self.history)
        while total > HISTORY_PROP_BUDGET and len(self.history) > 3:
            total -= len(self.history.pop(0)["scene"].get("props", ()))
        self.redo_stack.clear()
        self._coalesce = (key, now) if key is not None else (None, 0.0)
        return True

    def _apply(self, state):
        self.scene.restore(state["scene"])
        self.selected = self.sel_prop = None
        self.sel_group = []
        sel = state["sel"]
        if sel:
            kind, i = sel
            if kind == "tok" and i < len(self.scene.tokens):
                self.selected = self.scene.tokens[i]
            elif kind == "prop" and i < len(self.scene.props):
                self.sel_prop = self.scene.props[i]
        self._coalesce = (None, 0.0)

    @host_only
    def undo(self):
        if not self.history:
            self.say("Nada pra desfazer", 1.5)
            return
        self.redo_stack.append(self.snap())
        self._apply(self.history.pop())
        self.say(f"Desfeito  ({len(self.history)} restantes)", 1.5)

    @host_only
    def redo(self):
        if not self.redo_stack:
            self.say("Nada pra refazer", 1.5)
            return
        self.history.append(self.snap())
        self._apply(self.redo_stack.pop())
        self.say("Refeito", 1.5)

    # ------------------------------------------------------------ ações (botões e atalhos)
    left_scroll = left_max_scroll = right_scroll = right_max_scroll = 0

    def set_tool(self, tool):
        self.left_scroll = 0
        if self.is_player and tool not in ("select", "ruler", "draw"):
            return
        if tool in EDIT_TOOLS and not self.editing:
            self.say("Isso é do modo Editar (tecla M)", 2.0)
            return
        self.tool = tool
        self.pasting = False
        self.hex_focus = False
        if tool != "area":
            self.area = None
            self.poly = ()
        if tool != "select":
            self.selected = self.sel_prop = None
            self.sel_group = []
        self._ruler = self._pen = None

    # --- terreno (relevo modelado) ---------------------------------------
    def set_terrain_mode(self, mode):
        self.terr["mode"] = mode

    def set_terrain_param(self, key, v):
        lim = {"radius": (1.0, 16.0), "strength": (0.2, 4.0), "target": (-8.0, 16.0)}[key]
        self.terr[key] = round(min(max(float(v), lim[0]), lim[1]) * 4) / 4

    def terrain_start(self, view, mx, my, mods):
        gp = self.ground_point(view, mx, my)
        if gp is None:
            return
        if mods & glfw.MOD_SHIFT:                       # Shift+clique: pega a altura do ponto como alvo de nivelar
            self.terr["target"] = round(self.scene.terrain_h(gp[0], gp[1]) * 4) / 4
            self.terr["mode"] = "level"
            self.say(f"Altura alvo: {self.terr['target']:.2f}", 2.0)
            return
        self._terr = {"before": self.snap(), "old": dict(self.scene.terrain), "view": view}
        self.scene.terrain_painting = True

    def poll_terrain(self, dt):
        st = self._terr
        if st is None or not self.editing:
            return
        mx, my = glfw.get_cursor_pos(self.win)
        gp = self.ground_point(st["view"], mx, my)
        if gp is None:
            return
        t = self.terr
        dt = min(dt, 0.1)
        if t["mode"] in ("up", "down"):
            amount = t["strength"] * dt
        elif t["mode"] == "level":
            amount = min(1.0, 6.0 * dt)
        else:
            amount = min(1.0, 5.0 * dt)
        self.scene.paint_terrain(gp[0], gp[1], t["radius"], t["mode"], amount, t["target"])

    def terrain_end(self):
        st, self._terr = self._terr, None
        self.scene.terrain_painting = False
        if st is None:
            return
        self.scene.terrain_follow(st["old"])
        if self.scene.terrain != st["old"]:
            self.commit(st["before"])
            if self.is_host:
                self.net.poke()

    @host_only
    def clear_terrain(self):
        if not self.scene.terrain:
            return
        before = self.snap()
        old = dict(self.scene.terrain)
        self.scene.clear_terrain()
        self.scene.terrain_follow(old)
        self.commit(before)
        self.say("Terreno zerado (Ctrl+Z desfaz)", 3.0)

    def set_terrain_color(self, rgb):
        before = self.snap()
        self.scene.terrain_color = tuple(rgb)
        self.scene.terrain_dirty_all()
        self.commit(before)

    drawer = None          # gaveta aberta da barra inferior (tokens, chars, map, objs, layers, env, player) ou None
    drawer_rect = None

    def set_drawer(self, name):
        """Abre/fecha a gaveta da barra inferior; as de lista também trocam a aba que elas mostram."""
        if name.startswith("mod:"):
            if self.mods is not None:
                self.mods.click(name)           # botão que um mod pôs na barra
            return
        self.drawer = None if self.drawer == name else name
        self.left_scroll = 0
        if self.drawer in ("tokens", "chars", "map", "objs"):
            self.set_tab(self.drawer)

    def set_tab(self, tab):
        self.left_scroll = 0
        self.tab = tab
        self.lib_scroll = 0

    @host_only
    def player_preset(self, i):
        """Jogador: escolhe um token simples (cor, sem imagem) e depois clica na célula onde ele entra."""
        if not self.is_player or not 0 <= i < len(PRESETS):
            return
        name, color = PRESETS[i]
        self.pending_spawn = {"name": name, "color": tuple(color)}
        self.say(f"Clique no tabuleiro pra colocar {name}", 5.0)

    def set_preset(self, i):
        self.token_source = ("preset", i)
        self.tool = "token"
        self.selected = self.sel_prop = None

    @host_only
    def set_char(self, i):
        self.token_source = ("char", i)
        self.tool = "token"
        self.selected = self.sel_prop = None

    @host_only
    def set_build_kind(self, kind):
        if not self.editing:
            return
        self.build_kind = kind
        self.tool = "box"
        self.pasting = False
        self.selected = self.sel_prop = None
        self.sel_group = []

    @host_only
    def delete_char(self, i):
        name = self.characters.items[i].name if 0 <= i < len(self.characters.items) else "?"
        self.characters.remove(i)
        if self.token_source[0] == "char":
            self.token_source = ("preset", 0)
            if self.tool == "token":
                self.tool = "select"
        self.say(f"{name} removido da biblioteca (os tokens já no mapa continuam)")

    # --- pastas das bibliotecas (personagens e objetos 3D)
    def _lib(self, kind):
        return self.characters if kind == "char" else self.objects

    def set_view_folder(self, kind, folder):
        setattr(self, f"{kind}_folder", folder)
        self.lib_scroll = 0

    @host_only
    def folder_new_dialog(self, kind):
        self.dialog = {"mode": "folder", "name": "", "front": "", "back": "", "mini": "", "down": "",
                       "kind": kind, "target": None}

    @host_only
    def folder_rename_dialog(self, kind):
        cur = getattr(self, f"{kind}_folder")
        if cur:
            self.dialog = {"mode": "folder", "name": cur, "front": "", "back": "", "mini": "", "down": "",
                           "kind": kind, "target": cur}

    @host_only
    def folder_delete(self, kind):
        cur = getattr(self, f"{kind}_folder")
        if cur and self._lib(kind).remove_folder(cur):
            self.say(f"Pasta {cur} apagada (o que tinha dentro ficou sem pasta)", 3.0)
            self.set_view_folder(kind, None)

    @host_only
    def cycle_item_folder(self, kind, i):
        lib = self._lib(kind)
        if not lib.folders:
            self.say("Crie uma pasta primeiro (+ Pasta)", 2.5)
            return
        f = lib.cycle_folder(i)
        if f is not None:
            self.say(f"{lib.items[i].name} -> {f or 'sem pasta'}", 2.0)

    @host_only
    def delete_item(self, kind, i):
        if kind == "char":
            self.delete_char(i)
        else:
            lib = self.objects
            name = lib.items[i].name if 0 <= i < len(lib.items) else "?"
            lib.remove(i)
            if self.tool == "object":
                self.tool = "select"
            self.object_source = -1
            self.say(f"{name} removido da biblioteca (os objetos já no mapa continuam)")

    # --- objetos 3D guardados
    @host_only
    def set_object(self, i):
        if not 0 <= i < len(self.objects.items):
            return
        self.object_source = i
        self.tool = "object"
        self.selected = self.sel_prop = None
        self.sel_group = []

    @host_only
    def place_object(self, cell):
        if not 0 <= self.object_source < len(self.objects.items):
            return None
        it = self.objects.items[self.object_source]
        before = self.snap()
        try:
            prop = self.scene.add_model(cell, it.model, alive=it.alive, name=it.name)
            prop.mscale, prop.yaw, prop.flip = it.mscale, it.yaw, it.flip
            self.scene.fit_model(prop)
        except (models3d.ModelError, OSError, ValueError) as e:
            self.say(f"{it.name}: {e}", 5.0)
            return None
        self.commit(before)
        self.say(f"{it.name} colocado", 1.5)
        if it.alive:
            self.rider_from_item(prop, it)
        return prop

    @host_only
    def import_object_dialog(self, alive=False):
        if self.picker.start(tag=("lib", "alive" if alive else "model"), kind="model", title="Modelo 3D (STL, OBJ, PLY, GLB)"):
            self.say("Escolha o modelo 3D na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    @host_only
    def save_object_from_selected(self):
        p = self.sel_prop
        if p is None or p.kind != "model":
            return
        src = resolve(p.model)
        it = self.objects.add_file(src, mscale=p.mscale, yaw=p.yaw, flip=p.flip, alive=p.alive,
                                   folder=self.obj_folder if self.obj_folder else "")
        self.say(f"{it.name} guardado na biblioteca 3D", 2.5)

    def set_view(self, mode):
        self.view_mode = mode

    def look_point(self):
        """Ponto do chão (x, z) pra onde a câmera 3D olha: o alvo, ou onde o olhar bate quando voando."""
        cam = self.camera
        if not cam.fly:
            return float(cam.target[0]), float(cam.target[2])
        fwd = cam.forward3
        if fwd[1] < -0.05 and cam.eye[1] > 0:
            t = cam.eye[1] / -fwd[1]
            return float(cam.eye[0] + fwd[0] * t), float(cam.eye[2] + fwd[2] * t)
        return float(cam.eye[0]), float(cam.eye[2])

    def align_2d_to_3d(self):
        """Centra o tabuleiro 2D no ponto que a câmera 3D está olhando."""
        self.cam2d.cx, self.cam2d.cz = self.look_point()
        self.say("2D alinhado com o 3D", 1.5)

    def align_3d_to_2d(self):
        """Leva a câmera 3D pro ponto que está no centro do tabuleiro 2D."""
        cam = self.camera
        lx, lz = self.look_point()
        dx, dz = self.cam2d.cx - lx, self.cam2d.cz - lz
        if cam.fly:
            cam.eye = cam.eye + np.array([dx, 0.0, dz])
        else:
            cam.target = cam.target + np.array([dx, 0.0, dz])
        self.say("3D alinhado com o 2D", 1.5)

    def cycle_view(self):
        self.set_view(VIEW_ORDER[(VIEW_ORDER.index(self.view_mode) + 1) % len(VIEW_ORDER)])

    @host_only
    def set_weather(self, w):
        self.weather = w

    @host_only
    def set_intensity(self, v):
        self.intensity = float(v)

    @host_only
    def set_hour(self, v):
        self.scene.hour = float(v) % 24.0

    def toggle_terrain_2d(self):
        """Liga/desliga a coloração do relevo no tabuleiro 2D (só pra quem aperta; não muda a cena)."""
        self.show_terrain_2d = not self.show_terrain_2d
        if self.settings is not None:
            self.settings.set("terrain_2d", self.show_terrain_2d)

    def apply_light_quality(self):
        r = getattr(self, "renderer", None)
        if r is not None:
            r.max_lights, r.light_cap = ((8, 99.0), (4, 14.0), (2, 10.0))[self.light_quality]

    DRAW_STEPS = (0.0, 120.0, 70.0, 40.0)      # sem limite | longe | médio | perto (em células)
    draw_distance = 0

    def cycle_draw_distance(self):
        self.draw_distance = (self.draw_distance + 1) % len(self.DRAW_STEPS)
        self.renderer.reach_cap = self.DRAW_STEPS[self.draw_distance]
        if self.settings is not None:
            self.settings.set("draw_distance", self.draw_distance)
        self.say("Distância de desenho: " + ("sem limite", "longe (120 casas)", "média (70 casas)", "curta (40 casas)")[self.draw_distance], 3.0)

    def cycle_light_quality(self):
        self.light_quality = (self.light_quality + 1) % 3
        self.apply_light_quality()
        if self.settings is not None:
            self.settings.set("light_quality", self.light_quality)
        self.say("Luzes: " + ("alta (até 8, alcance total)", "média (até 4, alcance 14)", "baixa (até 2, alcance 10)")[self.light_quality], 3.0)

    @host_only
    def dedupe_props(self):
        before = self.snap()
        n = self.scene.dedupe_props()
        if n:
            self.commit(before)
        self.say(f"{n} peça(s) repetida(s) removida(s)" if n else "Nenhuma peça repetida", 3.0)

    def cycle_render_scale(self):
        order = (1.0, 0.75, 0.5)
        self.render_scale = order[(order.index(self.render_scale) + 1) % 3] if self.render_scale in order else 1.0
        if self.settings is not None:
            self.settings.set("render_scale", self.render_scale)
        self.say(f"Resolução do 3D: {int(self.render_scale * 100)}%", 2.5)

    def toggle_msgs(self):
        """Liga/desliga os avisos sobre as ações ("Célula ocupada", "Tipo pego"...). Só vale pra quem aperta."""
        self.show_msgs = not self.show_msgs
        if not self.show_msgs:
            self.status = ""
        if self.settings is not None:
            self.settings.set("show_msgs", self.show_msgs)

    def toggle_fps(self):
        self.show_fps = not self.show_fps
        if self.settings is not None:
            self.settings.set("show_fps", self.show_fps)

    @host_only
    def toggle_lights_night(self):
        self.scene.lights_night = not self.scene.lights_night
        self.say("Luzes só acendem à noite (18h–6h)" if self.scene.lights_night else "Luzes acesas o tempo todo", 2.5)

    @host_only
    def toggle_auto(self):
        self.auto_time = not self.auto_time

    @host_only
    def toggle_map_lock(self, key):
        self.scene.toggle_map_lock(key)
        keep = [p for p in self.props_selected() if self.scene.is_pickable(p)]
        if len(keep) != len(self.props_selected()):      # travou a camada de algo que estava selecionado
            self.select_props(keep) if keep else self.cancel()
        self.say("Camada travada" if self.scene.layers_locked.get(key) else "Camada destravada", 1.5)

    @host_only
    def toggle_map_layer(self, key):
        self.scene.toggle_map_layer(key)
        if self.sel_prop is not None and not self.scene.is_visible(self.sel_prop):
            self.sel_prop = None
        self.sel_group = [p for p in self.sel_group if self.scene.is_visible(p)]

    def deselect(self):
        self.pending_spawn = None
        self.selected = self.sel_prop = None
        self.sel_group = []
        self.tok_group = []

    def token_targets(self):
        """Tokens que os comandos atingem: o grupo (se o selecionado faz parte dele) ou só o selecionado."""
        t = self.selected
        if t is None:
            return []
        g = [x for x in self.tok_group if x in self.scene.tokens]
        return g if len(g) > 1 and t in g else [t]

    @host_only
    def remove_selected(self):
        before = self.snap()
        if self.selected is not None:
            for t in self.token_targets():
                self.scene.remove_token(t)
            self.tok_group = []
        else:
            for p in self.props_selected():
                if self.scene.is_pickable(p):
                    self.scene.remove_prop(p)
        self.selected = self.sel_prop = None
        self.sel_group = []
        self.commit(before)

    @host_only
    def rotate_selected(self, radians=math.pi / 4):
        before = self.snap()
        if self.selected is not None:
            self.selected.rotate(radians)
        elif self.sel_prop is not None and self.sel_prop.kind == "model" and len(self.props_selected()) == 1:
            self.sel_prop.yaw = (self.sel_prop.yaw + 90.0) % 360.0
            self.scene.fit_model(self.sel_prop)
        elif self.props_selected() and self.editing:
            if not self.scene.rotate_group(self.props_selected()):
                self.say("Não dá pra girar: bate em algo (ou não gira)", 2.0)
        self.commit(before)

    @host_only
    def set_token_scale(self, which, value, exact=False):
        """which: "w" largura, "h" altura, "all" proporcional (value = tamanho médio). Slider = um passo no Ctrl+Z."""
        tok = self.selected
        if tok is None:
            return
        before = self.snap()
        v = round(float(value), 2) if exact else round(float(value) * 20) / 20  # passos de 0.05
        if which == "s2":
            tok.set_size2d(v)
        elif which == "w":
            tok.set_scale(sx=v)
        elif which == "h":
            tok.set_scale(sy=v)
        else:
            tok.scale_all(v / math.sqrt(tok.sx * tok.sy))
        self.commit(before, key=("tokscale", id(tok), which))

    @host_only
    def nudge_token_scale(self, step):
        tok = self.selected
        if tok is None:
            return
        before = self.snap()
        tok.scale_all((math.sqrt(tok.sx * tok.sy) + step) / math.sqrt(tok.sx * tok.sy))
        self.commit(before, key=("tokscale", id(tok), "keys"))

    @host_only
    def reset_token_scale(self):
        tok = self.selected
        if tok is None:
            return
        before = self.snap()
        tok.sx = tok.sy = tok.s2 = 1.0
        self.commit(before)

    @host_only
    def flip_selected(self):
        before = self.snap()
        if self.selected is not None:
            self.selected.flip()
        self.commit(before)

    @host_only
    def duplicate_selected(self):
        before = self.snap()
        new = None
        if self.selected is not None:
            new = self.scene.duplicate_token(self.selected)
            if new is not None:
                self.selected = new
        elif self.sel_group:
            made = self.scene.duplicate_group(self.sel_group)
            if made:
                self.select_props(made)
                new = made
        elif self.sel_prop is not None:
            new = self.scene.duplicate_prop(self.sel_prop)
            if new is not None:
                self.sel_prop = new
        if not new:
            self.say("Selecione algo pra duplicar (ou não tem espaço livre perto)", 2.0)
            return
        self.say("Duplicado", 1.5)
        self.commit(before)

    # --- objetos do mapa
    @host_only
    def toggle_prop_state(self):
        """Porta: abre/fecha. Luz: liga/desliga."""
        p = self.sel_prop
        if p is None:
            return
        before = self.snap()
        if p.kind == "door":
            if not self.scene.toggle_door(p):
                self.say("Tem alguém no caminho da porta", 2.0)
            else:
                self.say("Porta aberta" if p.open else "Porta fechada", 1.5)
        elif p.kind == "light" or p.glow > 0:
            p.on = not p.on
            self.say("Luz ligada" if p.on else "Luz desligada", 1.5)
        self.commit(before)

    @host_only
    def set_prop_size(self, axis, value, snap=True):
        """axis 0/1/2 = largura/altura/profundidade. Slider contínuo -> um passo só no Ctrl+Z."""
        p = self.sel_prop
        if p is None:
            return
        before = self.snap()
        step = 0.1 if axis == 1 else 0.25
        v = round(float(value) / step) * step if snap else round(float(value), 2)
        if p.kind == "image":   # mantém a proporção da imagem: muda os px por célula
            if v > 0:
                self.scene.set_image_ppc(p, (p.px_w if axis == 0 else p.px_h) / v)
        elif p.kind == "text":
            p.size = (v, v, v)
        else:
            size = list(p.size)
            size[axis] = v
            if not self.scene.resize_prop(p, *size):
                self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before, key=("size", id(p), axis))

    @host_only
    @host_only
    def nudge_selected(self, right=0, away=0, dy=0.0):
        """Alt+setas: move os objetos selecionados 1 casa (Shift: 5) pra direita/pra frente da câmera, e Alt+PgUp/PgDn
        sobe/desce 0,25 (Shift: 1). Os eixos acompanham a câmera: "pra frente" é o lado do mundo mais perto do olhar."""
        props = [q for q in self.props_selected() if q in self.scene.props]
        if not props and self.selected is not None:
            self._nudge_tokens(right, away)          # sem objeto selecionado: anda o token (ou o grupo)
            return
        if not props:
            return
        f = self.camera.forward_h
        fx, fz = float(f[0]), float(f[2])
        if abs(fx) >= abs(fz):
            fwd = (1 if fx > 0 else -1, 0)
        else:
            fwd = (0, 1 if fz > 0 else -1)
        rgt = (-fwd[1], fwd[0])                  # direita de quem olha em `fwd` (vista de cima, z pra baixo)
        dx, dz = rgt[0] * right + fwd[0] * away, rgt[1] * right + fwd[1] * away
        before = self.snap()
        if dx or dz:
            if not self.scene.move_group(props, [q.cell for q in props], dx, dz):
                self.say("Não cabe: tem algo no caminho", 1.5)
                return
        if dy:
            for q in props:
                q.elev = max(-8.0, min(ELEV_MAX, round(q.elev + dy, 3)))
                self.scene.sync_alive(q)
        self.commit(before, key=("nudge", "keys"))

    def _nudge_tokens(self, right, away):
        targets = [t for t in self.token_targets() if not t.ride]
        if not targets:
            self.say("Esse token acompanha um modelo 3D: mova o modelo", 3.0)
            return
        f = self.camera.forward_h
        fx, fz = float(f[0]), float(f[2])
        fwd = (1 if fx > 0 else -1, 0) if abs(fx) >= abs(fz) else (0, 1 if fz > 0 else -1)
        rgt = (-fwd[1], fwd[0])
        dx, dz = rgt[0] * right + fwd[0] * away, rgt[1] * right + fwd[1] * away
        if not (dx or dz):
            return
        before = self.snap()
        ok = 0
        for t in sorted(targets, key=lambda t: -(dx * t.cell[0] + dz * t.cell[1])):
            step = (1 if dx > 0 else -1 if dx < 0 else 0, 1 if dz > 0 else -1 if dz < 0 else 0)
            moved = False
            for _ in range(max(abs(dx), abs(dz))):          # Shift anda 5 casas, parando onde bater
                if not self.scene.move_token(t, (t.cell[0] + step[0], t.cell[1] + step[1])):
                    break
                moved = True
            ok += moved
        if not ok:
            self.say("Não dá pra ir pra lá: tem algo no caminho", 1.5)
            return
        self.commit(before, key=("nudge", "tokens"))

    @host_only
    def toggle_model_solid(self):
        p = self.sel_prop
        if p is None or p.kind != "model":
            return
        before = self.snap()
        p.solid = not p.solid
        if p.solid and not self.scene._group_fits([p]):
            p.solid = False
            self.say("Tem algo (token ou objeto) dentro das paredes: tire de lá e tente de novo", 3.5)
            return
        self.commit(before)
        self.say("Colisão ligada: as paredes do modelo bloqueiam" if p.solid else "Colisão desligada: tokens atravessam o modelo", 3.0)

    @host_only
    def toggle_model_floors(self):
        p = self.sel_prop
        if p is None or p.kind != "model":
            return
        before = self.snap()
        p.floors = not p.floors
        self.commit(before)
        self.say("Andares ligados: tokens sobem nos pisos e degraus do modelo (degraus de até 1 m)" if p.floors
                 else "Andares desligados: o modelo não tem chão pisável", 3.5)

    def nudge_left(self): self.nudge_selected(right=-1)
    def nudge_right(self): self.nudge_selected(right=1)
    def nudge_fwd(self): self.nudge_selected(away=1)
    def nudge_back(self): self.nudge_selected(away=-1)
    def nudge_up(self): self.nudge_selected(dy=0.25)
    def nudge_down(self): self.nudge_selected(dy=-0.25)

    def resize_selected(self, dx=0.0, dy=0.0, dz=0.0):
        if self.sel_group:
            props = self.group_props()
            if props:
                before = self.snap()
                if not self.scene.resize_group(props, lambda q: (q.size[0] + dx, q.size[1] + dy, q.size[2] + dz)):
                    self.say("Não cabe: tem algo no caminho", 1.5)
                self.commit(before, key=("gsize", "keys"))
            return
        p = self.sel_prop
        if p is None:
            return
        before = self.snap()
        size = list(p.size)
        if p.kind == "text":
            k = max(0.25, size[0] + dx + dy + dz)
            p.size = (k, k, k)
        elif not self.scene.resize_prop(p, size[0] + dx, size[1] + dy, size[2] + dz):
            self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before, key=("size", id(p), "keys"))

    def group_props(self):
        """Objetos do grupo que têm largura/altura/profundidade editáveis (texto, imagem, luz e modelo ficam de fora)."""
        return [p for p in self.props_selected() if p.kind in GROUP_SIZEABLE]

    @host_only
    def merge_selected(self):
        """Une as paredes/caixas selecionadas (mesma cor e altura) em peças únicas."""
        props = self.props_selected()
        before = self.snap()
        new = self.scene.merge_props(props)
        if not new:
            self.say("Nada pra unir: selecione paredes ou caixas vizinhas, da mesma cor e altura", 3.0)
            return
        n_old = len([p for p in props if p.kind in MERGE_KINDS])
        self.select_props(new)
        self.commit(before)
        self.say(f"{n_old} peças viraram {len(new)}", 2.5)

    @host_only
    def set_group_size(self, axis, value):
        """Largura/altura/profundidade (axis 0/1/2) igual pra todo o grupo."""
        props = self.group_props()
        if not props:
            return
        before = self.snap()
        v = round(float(value), 2)
        if v <= 0:
            return

        def fn(q):
            s = list(q.size)
            s[axis] = v
            return tuple(s)
        if not self.scene.resize_group(props, fn):
            self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before, key=("gsize", axis))

    @host_only
    def set_group_scale(self, percent):
        """Escala proporcional do grupo (150 = 1,5x em cada medida)."""
        props = self.group_props()
        k = float(percent) / 100.0
        if not props or k <= 0:
            return
        before = self.snap()
        if not self.scene.resize_group(props, lambda q: tuple(v * k for v in q.size)):
            self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before, key=("gscale",))

    @host_only
    def set_group_elev(self, value):
        props = [p for p in self.props_selected() if p.kind not in ("image", "text")]
        if not props:
            return
        before = self.snap()
        old = [p.elev for p in props]
        v = max(-8.0, min(ELEV_MAX, round(float(value), 2)))
        for p in props:
            p.elev = v
        if not self.scene._group_fits(props):
            for p, o in zip(props, old):
                p.elev = o
            self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before, key=("gelev",))

    @host_only
    def set_prop_glow(self, v, exact=False):
        """Alcance da luz que o objeto emite (0 = não emite)."""
        p = self.sel_prop
        if p is None or p.kind in ("light", "text", "image"):
            return
        before = self.snap()
        v = max(0.0, min(40.0, round(float(v), 2) if exact else round(float(v) * 2) / 2))
        p.glow = 0.0 if v < 0.5 else v
        self.commit(before, key=("glow", id(p)))

    @host_only
    def cycle_glow_color(self):
        p = self.sel_prop
        if p is None or p.kind in ("light", "text", "image"):
            return
        pal = PROP_COLORS["light"]
        cur = min(range(len(pal)), key=lambda i: sum((a - b) ** 2 for a, b in zip(pal[i], p.glow_color)))
        before = self.snap()
        p.glow_color = tuple(pal[(cur + 1) % len(pal)])
        self.commit(before)

    @host_only
    def toggle_light_bare(self):
        p = self.sel_prop
        if p is None or p.kind != "light":
            return
        before = self.snap()
        p.bare = not p.bare
        self.say("Só a luz, sem tocha" if p.bare else "Luz com tocha", 1.5)
        self.commit(before)

    @host_only
    def toggle_glow_flicker(self):
        p = self.sel_prop
        if p is None:
            return
        before = self.snap()
        p.flicker = not p.flicker
        self.say("Luz tremulando" if p.flicker else "Luz firme", 1.5)
        self.commit(before)

    @host_only
    def set_prop_radius(self, v, exact=False):
        p = self.sel_prop
        if p is None or p.kind != "light":
            return
        before = self.snap()
        p.radius = max(0.5, min(40.0, round(float(v), 2))) if exact else round(float(v) * 2) / 2
        self.commit(before, key=("radius", id(p)))

    @host_only
    def set_model_field(self, name, v, exact=False):
        p = self.sel_prop
        if p is not None and p.kind in ROT_KINDS and name == "yaw":
            self.set_prop_yaw(v, exact)
            return
        if p is None or p.kind != "model":
            return
        before = self.snap()
        if name in ("mw", "mh", "md"):
            i = ("mw", "mh", "md").index(name)
            st = list(p.stretch)
            st[i] = min(max(round(float(v), 2) if exact else round(float(v) * 20) / 20, 0.1), 10.0)
            p.stretch = tuple(st)
        elif name == "mscale":
            p.mscale = min(max(round(float(v), 2) if exact else round(float(v) * 20) / 20, MODEL_SCALE[0]), MODEL_SCALE[1])
        else:
            p.yaw = (round(float(v), 1) if exact else round(float(v) / 5) * 5) % 360.0
        self.scene.fit_model(p)
        self.commit(before, key=(name, id(p)))

    @host_only
    def set_prop_yaw(self, v, exact=False, props=None):
        """Gira caixas/paredes/pisos livremente (0-360) em torno do centro. Se bater em algo, volta."""
        props = [q for q in (props or [self.sel_prop]) if q is not None and q.kind in ROT_KINDS]
        if not props:
            return
        before = self.snap()
        old = [q.yaw for q in props]
        ang = (round(float(v), 1) if exact else round(float(v) / 5) * 5) % 360.0
        for q in props:
            q.yaw = ang
        if not self.scene._group_fits(props):
            for q, o in zip(props, old):
                q.yaw = o
            self.say("Não cabe girado: tem algo no caminho", 1.5)
            return
        self.commit(before, key=("yaw", id(props[0])))

    def texture_label(self, name):
        return textures.label(name)

    @host_only
    def cycle_texture(self):
        """Passa pra próxima textura (nenhuma, embutidas, importadas) nas peças selecionadas."""
        props = [q for q in self.props_selected() if q.kind in TEX_KINDS]
        if not props:
            return
        opts = textures.options()
        cur = props[0].tex
        nxt = opts[(opts.index(cur) + 1) % len(opts)] if cur in opts else opts[1]
        before = self.snap()
        for q in props:
            q.tex = nxt
        self.commit(before)
        self.say("Textura: " + textures.label(nxt), 1.5)

    @host_only
    def import_texture_dialog(self):
        if not self.editing:
            return
        if self.picker.start(tag=("tex", "image"), title="Imagem da textura (vira 256x256, repete no objeto)"):
            self.say("Escolha a imagem da textura na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    def import_texture_file(self, path):
        try:
            rel = textures.import_texture(path)
        except Exception as e:
            self.say(f"Não deu pra usar essa imagem: {e}", 5.0)
            return
        props = [q for q in self.props_selected() if q.kind in TEX_KINDS]
        before = self.snap()
        for q in props:
            q.tex = rel
        if props:
            self.commit(before)
        self.say("Textura guardada e aplicada" if props else "Textura guardada (use 'Textura' pra aplicar)", 3.0)

    @host_only
    def flip_model(self):
        p = self.sel_prop
        if p is None or p.kind != "model":
            return
        before = self.snap()
        p.flip = 1 - p.flip
        self.scene.fit_model(p)
        self.commit(before)

    @host_only
    def set_prop_color(self, i):
        props = self.props_selected()
        if not props:
            return
        before = self.snap()
        for p in props:
            pal = PROP_COLORS.get(p.kind, PROP_COLORS["default"])
            if len(props) > 1:
                pal = PROP_COLORS["default"] if p.kind not in ("plant", "light", "text") else pal
            if 0 <= i < len(pal):
                p.color = tuple(pal[i])
        self.commit(before)

    # --- seletor de cor (anel + triângulo + hex) e ferramentas Pincel / Balde / Área
    @staticmethod
    def color_state(rgb):
        rgb = colorpick.parse_hex(colorpick.to_hex(rgb))        # cor de 8 bits, igual ao que o hex mostra
        return {"hsv": colorpick.rgb_to_hsv(rgb), "name": colorpick.to_hex(rgb)}

    @staticmethod
    def color_rgb(st):
        return colorpick.parse_hex(st["name"]) or colorpick.hsv_to_rgb(st["hsv"])

    def color_wheel_changed(self, st, hsv):
        st["hsv"] = tuple(hsv)
        st["name"] = colorpick.to_hex(colorpick.hsv_to_rgb(hsv))

    def color_text_changed(self, st):
        rgb = colorpick.parse_hex(st["name"])
        if rgb is not None:
            st["hsv"] = colorpick.rgb_to_hsv(rgb, keep_hue=st["hsv"][0])

    def color_pick_swatch(self, st, rgb):
        st["hsv"] = colorpick.rgb_to_hsv(rgb, keep_hue=st["hsv"][0])
        st["name"] = colorpick.to_hex(rgb)

    def focus_hex(self):
        self.hex_focus = True
        self.numfield = None

    def hex_input(self, ch):
        """Digitou no campo hex do painel (o do diálogo usa o mesmo, mas pelo caminho da janela)."""
        ch = colorpick.clean_hex_char(ch)
        st = self.paint
        if ch and len(st["name"]) < TEXT_LIMITS["color"]:
            st["name"] += ch
            self.color_text_changed(st)

    def hex_key(self, win, key, mods):
        st = self.paint
        if key in (glfw.KEY_ESCAPE, glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            rgb = colorpick.parse_hex(st["name"])
            if rgb is not None:
                self.color_pick_swatch(st, rgb)             # normaliza (#abc -> #AABBCC)
            else:
                st["name"] = colorpick.to_hex(colorpick.hsv_to_rgb(st["hsv"]))
            self.hex_focus = False
        elif key == glfw.KEY_BACKSPACE:
            st["name"] = st["name"][:-1]
            self.color_text_changed(st)
        elif key == glfw.KEY_V and self._ctrl(mods):
            try:
                clip = glfw.get_clipboard_string(win) or b""
                clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
            except Exception:
                clip = ""
            st["name"] = "".join(colorpick.clean_hex_char(c) for c in clip.strip())[:TEXT_LIMITS["color"]]
            self.color_text_changed(st)

    @host_only
    def color_dialog_props(self):
        """"Cor livre...": a roda de cores pro(s) objeto(s) selecionado(s)."""
        props = self.props_selected()
        if not props:
            return
        st = self.color_state(props[0].color)
        self.hex_focus = False
        self.dialog = {"mode": "color", "name": st["name"], "hsv": st["hsv"], "target": "props",
                       "front": "", "back": "", "mini": "", "down": ""}

    def color_dialog_wheel(self, hsv):
        d = self.dialog
        if d is not None and d["mode"] == "color":
            self.color_wheel_changed(d, hsv)

    def paint_color(self):
        return self.color_rgb(self.paint)

    def apply_color(self, props, rgb, key=None):
        props = [p for p in props if p.kind != "image" and self.scene.is_pickable(p)]
        props = [p for p in props if any(abs(a - b) > 1e-6 for a, b in zip(p.color, rgb))]
        if not props:
            return 0
        before = self.snap()
        for p in props:
            p.color = tuple(rgb)
        self.commit(before)
        return len(props)

    def _brush_at(self, view, mx, my):
        st = self._paint
        tok, cell = self.pick(view, mx, my)
        prop = self.pick_prop(view, mx, my, cell) if tok is None else None
        if prop is None or prop.kind == "image" or id(prop) in st["seen"]:
            return
        st["seen"].add(id(prop))
        rgb = self.paint_color()
        if any(abs(a - b) > 1e-6 for a, b in zip(prop.color, rgb)):
            prop.color = tuple(rgb)
            st["count"] += 1

    def bucket_at(self, view, mx, my):
        tok, cell = self.pick(view, mx, my)
        prop = self.pick_prop(view, mx, my, cell) if tok is None else None
        if prop is None or prop.kind == "image":
            self.say("Clique num objeto do mapa pra pintar", 1.5)
            return 0
        rgb = self.paint_color()
        if all(abs(a - b) <= 1e-6 for a, b in zip(prop.color, rgb)):
            self.say("Já está dessa cor", 1.5)
            return 0
        group = self.scene.flood_group(prop)
        n = self.apply_color(group, rgb)
        self.say(f"{n} objeto(s) pintado(s)", 2.0)
        return n

    # --- ferramenta Área: arrasta um retângulo e aperta Enter pra construir
    def area_cells(self):
        if self.area is None:
            return 0
        return len(self._area_list())

    @host_only
    def build_area(self):
        """Enter com uma área marcada: coloca o tipo escolhido em todas as células de uma vez (um único Ctrl+Z)."""
        if self.area is None:
            return 0
        n = self.area_cells()
        if n > AREA_MAX:
            self.say(f"Área grande demais ({n} células). O limite é {AREA_MAX}", 4.0)
            return 0
        kind, _label, extra = BUILD_PALETTE.get(self.build_kind, (self.build_kind, "", {}))
        if kind == "text":
            self.say("Texto não vai em área: use a ferramenta Construir", 3.0)
            return 0
        x0, z0, x1, z1 = self.area
        before = self.snap()
        cells = self._area_list()
        if kind == "door":                                  # porta precisa olhar pro lado certo, célula a célula
            made = [p for p in (self.scene.add_prop(c, kind=kind, **dict(extra, orient=self.auto_orient(c)))
                                for c in cells) if p is not None]
        else:
            made = self.scene.add_props_bulk(cells, kind, **dict(extra))
            if kind == "model":
                for p in made:
                    self.scene.fit_model(p)
            if kind == "ceiling":
                for p in made:
                    p.elev = self.scene.ceiling_elev_at(p.cell, extra.get("elev", 2.2))
        self.commit(before)
        self.say(f"{len(made)} de {n} células construídas" if len(made) != n else f"{n} célula(s) construída(s)", 3.0)
        self.area = None
        return len(made)

    @host_only
    def build_room(self):
        """Sala completa na área marcada: parede no contorno, piso dentro e teto em cima (um único Ctrl+Z). Mínimo 3x3."""
        if self.area is None:
            return 0
        x0, z0, x1, z1 = self.area
        if x1 - x0 < 2 or z1 - z0 < 2:
            self.say("Sala precisa de pelo menos 3 x 3 células", 3.0)
            return 0
        if self.area_cells() > AREA_MAX:
            self.say(f"Área grande demais. O limite é {AREA_MAX}", 4.0)
            return 0
        before = self.snap()
        every = [(x, z) for x in range(x0, x1 + 1) for z in range(z0, z1 + 1)]
        rim = [c for c in every if c[0] in (x0, x1) or c[1] in (z0, z1)]
        floors = self.scene.add_props_bulk(every, "floor")
        walls = self.scene.add_props_bulk(rim, "wall")
        roof = self.scene.add_props_bulk(every, "ceiling")
        for p in roof:
            p.elev = self.scene.ceiling_elev_at(p.cell, 2.2)
        self.commit(before)
        self.say(f"Sala: {len(walls)} paredes, {len(floors)} pisos, {len(roof)} tetos", 3.0)
        self.area = None
        return len(walls) + len(floors) + len(roof)

    def _area_update(self, view, mx, my):
        d = self._area_drag
        _tok, cell = self.pick(view, mx, my)
        if cell is None:
            return
        a, b = d["a"], cell
        self.area = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))

    # --- prefabs e repetição
    scatter_on = False     # ferramenta 3D: arrastar espalha o objeto armado (árvores, pedras...)
    scatter_r = 2          # raio em casas em volta do cursor
    scatter_k = 2          # quantos por passo
    SCATTER_MAX = 400      # limite por arrastada

    def toggle_scatter(self):
        self.scatter_on = not self.scatter_on

    def set_scatter(self, key, delta):
        if key == "r":
            self.scatter_r = max(1, min(12, self.scatter_r + delta))
        else:
            self.scatter_k = max(1, min(10, self.scatter_k + delta))

    def _scatter_at(self, view, mx, my):
        st = self._paint
        if not 0 <= self.object_source < len(self.objects.items):
            return
        it = self.objects.items[self.object_source]
        if it.alive:
            return
        _tok, cell = self.pick(view, mx, my)
        if cell is None or cell == st["last"] or st["count"] >= self.SCATTER_MAX:
            return
        st["last"] = cell
        r = self.scatter_r
        for _ in range(self.scatter_k):
            c = (cell[0] + random.randint(-r, r), cell[1] + random.randint(-r, r))
            if (c[0] - cell[0]) ** 2 + (c[1] - cell[1]) ** 2 > r * r + 0.5 or c in st["seen"]:
                continue
            if self.scene.cell_blocked(c) or self.scene.prop_at(c) is not None:
                continue
            st["seen"].add(c)
            try:
                prop = self.scene.add_model(c, it.model, name=it.name)
                prop.mscale = it.mscale * random.uniform(0.8, 1.25)
                prop.yaw, prop.flip = random.choice((0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0)), it.flip
                self.scene.fit_model(prop)
            except (models3d.ModelError, OSError, ValueError) as e:
                self.say(f"{it.name}: {e}", 5.0)
                st["count"] = self.SCATTER_MAX
                return
            st["count"] += 1

    rep_n = 4          # cópias extras ao repetir
    rep_step = 3       # distância entre cópias (casas) ou raio do círculo

    @host_only
    def prefab_save_dialog(self):
        if not self.props_selected():
            self.say("Selecione as peças do prefab primeiro", 2.5)
            return
        self.dialog = {"mode": "folder", "name": "", "front": "", "back": "", "mini": "", "down": "",
                       "kind": "prefab", "target": None}

    @host_only
    def prefab_use(self, i):
        clip = self.prefabs.clip(i)
        if not clip:
            self.say("Prefab vazio ou ilegível", 2.5)
            return
        self.clipboard = clip
        self.start_paste()
        self.say("Clique pra colocar. R gira, Esc termina", 4.0)

    @host_only
    def prefab_delete(self, i):
        self.prefabs.remove(i)

    def rotate_clipboard(self):
        if self.clipboard:
            self.clipboard = rotate_clip(self.clipboard)

    def set_rep(self, key, delta):
        if key == "n":
            self.rep_n = max(1, min(40, self.rep_n + delta))
        else:
            self.rep_step = max(1, min(40, self.rep_step + delta))

    @host_only
    def repeat_selected(self, mode):
        props = self.props_selected()
        if not props or not self.editing:
            self.say("Selecione as peças que serão repetidas", 2.5)
            return
        before = self.snap()
        placed = self.scene.array_group(props, mode, self.rep_n, self.rep_step)
        if placed:
            self.select_props(list(props) + placed)
        self.commit(before)
        self.say(f"{len(placed)} peça(s) criada(s)" if placed else "Não coube nada (algo no caminho)", 3.0)

    # --- edição no modo Editar: copiar/colar, números, porta dupla
    @host_only
    def copy_selected(self):
        props = self.props_selected()
        if not props:
            self.say("Selecione objetos pra copiar", 1.5)
            return
        self.clipboard = self.scene.copy_group(props)
        self.say(f"{len(props)} copiado(s). Ctrl+V pra colar", 2.0)

    @host_only
    def start_paste(self):
        if not self.editing:
            return
        if not self.clipboard:
            self.say("Nada copiado ainda (Ctrl+C)", 1.5)
            return
        self.tool = "select"
        self.selected = None
        self.pasting = True
        self.say("Clique pra colar (vários cliques colam várias vezes). Esc termina", 3.0)

    @host_only
    def paste_at(self, cell):
        before = self.snap()
        placed = self.scene.paste_group(self.clipboard, cell)
        if not placed:
            self.say("Não cabe aí", 1.5)
            return
        self.select_props(placed)
        self.commit(before)

    @host_only
    def toggle_door_double(self):
        p = self.sel_prop
        if p is None or p.kind != "door":
            return
        before = self.snap()
        if not self.scene.set_door_double(p, not p.double):
            self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before)

    @host_only
    def cycle_swing(self):
        p = self.sel_prop
        if p is None or p.kind != "door":
            return
        before = self.snap()
        self.scene.cycle_door_swing(p)
        self.commit(before)

    # --- importar / exportar mapas
    @host_only
    def import_map_dialog(self):
        if not self.editing:
            return
        if self.picker.start(tag=("map", "image"), title="Escolha a imagem do mapa"):
            self.say("Escolha a imagem do mapa na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    @host_only
    def import_model_dialog(self, alive=False):
        if not self.editing:
            return
        if self.picker.start(tag=("map", "alive" if alive else "model"), kind="model", title="Modelo 3D (STL, OBJ, PLY, GLB)"):
            self.say("Escolha o modelo 3D na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    @host_only
    def import_model_file(self, path, to_library=False, alive=False):
        """Converte o modelo numa thread (arquivos grandes demoram) e depois coloca no meio da vista."""
        dest_dir = os.path.join(self.room.path, "models") if self.room is not None else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "models")
        box = {}

        def work():
            try:
                box["res"] = models3d.import_model(path, dest_dir)
            except models3d.ModelError as e:
                box["err"] = str(e)
            except Exception as e:                   # nada daqui pode matar o programa
                box["err"] = f"erro inesperado: {e}"

        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.bg_jobs.append((t, box, os.path.basename(path), to_library, alive))
        self.say(f"Lendo o modelo {os.path.basename(path)}...", 30.0)

    def _model_ready(self, dest, tris, name, alive=False):
        t = self.camera.target
        before = self.snap()
        try:
            prop = self.scene.add_model((int(math.floor(t[0])), int(math.floor(t[2]))), normalize_path(dest),
                                        alive=alive, name=pretty_name(name))
        except models3d.ModelError as e:
            self.say(f"{name}: {e}", 6.0)
            return
        self.select_props([prop])
        self.commit(before)
        self.say(f"Modelo colocado ({tris:,} triângulos). Ajuste tamanho e giro no cartão.".replace(",", "."), 6.0)
        if alive:
            self.ask_rider_token(prop)

    @host_only
    def import_dd2vtt_dialog(self):
        if not self.editing:
            return
        if self.picker.start(tag=("map", "dd2vtt"), kind="dd2vtt", title="Mapa Dungeondraft (.dd2vtt)"):
            self.say("Escolha o arquivo .dd2vtt na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    @host_only
    def import_dd2vtt(self, path):
        """Mapa do Dungeondraft: a imagem vai pro chão a partir da célula (0, 0), e as paredes, portas e luzes
        entram nos lugares certos (dá pra desfazer com Ctrl+Z)."""
        try:
            info = parse_dd2vtt(path)
        except ValueError as e:
            self.say(f"{os.path.basename(path)}: {e}", 6.0)
            return None
        dest_dir = os.path.join(self.room.path, "maps") if self.room is not None else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "maps")
        tmp = os.path.join(dest_dir, "_dd2vtt.tmp")
        try:
            os.makedirs(dest_dir, exist_ok=True)
            with open(tmp, "wb") as f:
                f.write(info["image"])
            base = os.path.splitext(os.path.basename(path))[0]
            named = os.path.join(dest_dir, base + ".src")
            os.replace(tmp, named)
            try:
                rel, w, h, factor, _g = import_image(named, dest_dir)
            finally:
                os.remove(named)
        except Exception as e:                       # imagem ruim, disco cheio...
            self.say(f"Não consegui importar a imagem do mapa: {e}", 6.0)
            return None
        before = self.snap()
        sc = self.scene
        img = sc.add_image((0, 0), rel, w, h, info["ppg"] * factor)
        doors = 0
        for d in info["doors"]:
            n = d["length"]
            size = (float(n), 1.4, 0.2)
            if sc.add_prop(d["cell"], kind="door", size=size, orient=d["orient"], open=d["open"]) is not None:
                doors += 1
        walls = sc.add_props_bulk(sorted(info["walls"]), kind="wall")
        lights = 0
        for l in info["lights"]:
            if sc.add_prop(l["cell"], kind="light", color=l["color"], radius=l["radius"]) is not None:
                lights += 1
        self.select_props([img])
        self.commit(before)
        self.say(f"Importado: {len(walls)} paredes, {doors} portas, {lights} luzes (Ctrl+Z desfaz)", 6.0)
        return img

    @host_only
    def import_scene_dialog(self):
        if not self.editing:
            return
        if self.picker.start(tag=("map", "json"), kind="json", title="Abrir cena (.json)"):
            self.say("Escolha o arquivo .json na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    def export_scene_dialog(self):
        start = self.room.path if self.room is not None else None
        if self.picker.start(tag=("map", "export"), kind="json", save=True, start_dir=start,
                             title="Salvar cena (.json)"):
            self.say("Escolha onde salvar na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    @host_only
    def import_map_image(self, path):
        """Copia a imagem pra pasta da sala e coloca no chão, no meio da vista, com a grade chutada."""
        dest_dir = os.path.join(self.room.path, "maps") if self.room is not None else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "maps")
        try:
            rel, w, h, factor, guess = import_image(path, dest_dir)
        except Exception as e:  # arquivo ruim, sem permissão...
            self.say(f"Não consegui importar: {e}", 5.0)
            return None
        ppc = guess or 50.0
        t = self.camera.target
        cell = (int(math.floor(t[0] - w / ppc / 2)), int(math.floor(t[2] - h / ppc / 2)))
        before = self.snap()
        prop = self.scene.add_image(cell, rel, w, h, ppc)
        self.select_props([prop])
        self.commit(before)
        self.say(("Grade detectada: %.0f px por célula. " % guess if guess else "Não achei a grade: ajuste os px por célula. ")
                 + "(a imagem é do tamanho em células abaixo)", 6.0)
        return prop

    @host_only
    def set_image_ppc(self, v):
        p = self.sel_prop
        if p is None or p.kind != "image":
            return
        before = self.snap()
        self.scene.set_image_ppc(p, round(float(v), 1))
        self.commit(before, key=("ppc", id(p)))

    @host_only
    def import_scene_file(self, path):
        """Troca o conteúdo da cena pelo de um .json (dá pra desfazer)."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            Scene().load_dict(data)   # só valida
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.say(f"Esse .json não é uma cena do VTT: {e}", 5.0)
            return False
        before = self.snap()
        self.scene.restore(data)
        self.selected = self.sel_prop = None
        self.sel_group = []
        self.commit(before)
        self.say(f"Cena importada de {os.path.basename(path)} (Ctrl+Z desfaz)", 4.0)
        return True

    def export_scene_file(self, path):
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            self.scene.save(path)
            self.say(f"Cena salva em {path}", 4.0)
        except OSError as e:
            self.say(f"Não consegui salvar: {e}", 5.0)

    def focus_num(self, fid):
        if self.numfield is not None and self.numfield["id"] != fid:
            self.num_apply()
        v = self.num_value(fid)
        if v is None:
            return
        self.numfield = {"id": fid, "text": f"{v:g}", "fresh": True}

    def num_value(self, fid):
        """Valor atual do campo numérico `fid` (None se não dá pra ler)."""
        p, t = self.sel_prop, self.selected
        kind, _, a = fid.partition(":")
        try:
            if kind == "size":
                return p.size[int(a)]
            if kind == "ppc":
                return p.ppc
            if kind == "pos":
                return p.cell[0 if a == "x" else 1]
            if kind in ("elev", "mscale", "yaw", "radius", "glow"):
                return getattr(p, kind)
            if kind in ("mw", "mh", "md"):
                return p.stretch[("mw", "mh", "md").index(kind)]
            if kind == "tok":
                return {"w": t.sx, "h": t.sy, "s2": t.s2, "walk": t.walk}[a]
            if kind == "gsize":
                vals = {round(q.size[int(a)], 2) for q in self.group_props()}
                return vals.pop() if len(vals) == 1 else 1.0
            if kind == "gelev":
                vals = {round(q.elev, 2) for q in self.props_selected() if q.kind not in ("image", "text")}
                return vals.pop() if len(vals) == 1 else 0.0
            if kind == "gscale":
                return 100.0
            if kind == "gyaw":
                vals = {round(q.yaw, 1) for q in self.props_selected() if q.kind in ROT_KINDS}
                return vals.pop() if len(vals) == 1 else 0.0
        except (AttributeError, IndexError, KeyError, ValueError):
            return None
        return None

    def num_char(self, ch):
        nf = self.numfield
        if nf is None or ch not in "0123456789.,-":
            return
        if nf.get("fresh"):
            nf["text"], nf["fresh"] = "", False
        if len(nf["text"]) < 8:
            nf["text"] += "." if ch == "," else ch

    def num_backspace(self):
        nf = self.numfield
        if nf is not None:
            nf["text"], nf["fresh"] = ("" if nf.get("fresh") else nf["text"][:-1]), False

    def num_apply(self):
        nf, self.numfield = self.numfield, None
        p = self.sel_prop
        if nf is None:
            return
        try:
            v = float(nf["text"])
        except ValueError:
            return
        kind, _, a = nf["id"].partition(":")
        if kind == "gsize":
            self.set_group_size(int(a), v)
            return
        if kind == "gelev":
            self.set_group_elev(v)
            return
        if kind == "gscale":
            self.set_group_scale(v)
            return
        if kind == "gyaw":
            self.set_prop_yaw(v, exact=True, props=self.props_selected())
            return
        if kind == "tok":
            if a == "walk":
                self.set_token_walk(v)
            else:
                self.set_token_scale(a, v, exact=True)
            return
        if p is None:
            return
        before = self.snap()
        if kind == "size":
            self.set_prop_size(int(a), v, snap=False)
            return
        if kind == "ppc":
            self.set_image_ppc(v)
            return
        if kind == "elev":
            self.set_prop_elev(v, exact=True)
            return
        if kind in ("mscale", "yaw", "mw", "mh", "md"):
            self.set_model_field(kind, v, exact=True)
            return
        if kind == "radius":
            self.set_prop_radius(v, exact=True)
            return
        if kind == "glow":
            self.set_prop_glow(v, exact=True)
            return
        x, z = p.cell
        target = (int(round(v)), z) if a == "x" else (x, int(round(v)))
        if not self.scene.move_group([p], [p.cell], target[0] - x, target[1] - z):
            self.say("Não cabe: tem algo no caminho", 1.5)
        self.commit(before)

    def auto_orient(self, cell):
        """Porta nova: acompanha a parede (vão ao longo de x se tem parede dos lados)."""
        x, z = cell

        def wall(c):
            return any(p.kind == "wall" and c in p.cells() for p in self.scene.props)

        along_x = wall((x - 1, z)) or wall((x + 1, z))
        along_z = wall((x, z - 1)) or wall((x, z + 1))
        return 1 if along_z and not along_x else 0

    # --- camadas do token selecionado
    @host_only
    def layer_toggle(self, i):
        if self.selected is not None:
            before = self.snap()
            self.selected.toggle(i)
            self.commit(before)

    @host_only
    def layer_solo(self, i):
        if self.selected is not None:
            before = self.snap()
            self.selected.solo(i)
            self.commit(before)

    @host_only
    def layer_remove(self, i):
        if self.selected is not None:
            before = self.snap()
            self.selected.remove_layer(i)
            self.commit(before)

    @host_only
    def layer_move(self, i, step):
        """Sobe (+1) ou desce (-1) a camada na pilha."""
        if self.selected is not None:
            before = self.snap()
            self.selected.move_layer(i, step)
            self.commit(before)

    @host_only
    def cycle_layers(self, step):
        if self.selected is not None and self.selected.layers:
            before = self.snap()
            self.selected.cycle(step)
            visible = self.selected.visible_layers()
            if visible:
                self.say(f"Camada: {visible[-1].name}", 1.5)
            self.commit(before)

    # --- régua, ping, cursores e desenho livre (valem no 2D e no 3D) ---------------------------
    @property
    def fxs(self):
        return self.net.fxs if self.net is not None else self._fx_local

    @property
    def my_name(self):
        return getattr(self.net, "name", None) or "Mestre"

    def _send_fx(self, k, **data):
        if self.net is not None:
            self.net.send_fx(k, **data)
        elif k == "ping":
            self._fx_local.add_ping(data["x"], data["z"], fx.color_for(self.my_name), "")

    def _share_cursor(self, view, mx, my):
        """Manda a posição do meu ponteiro pros outros (no máximo ~10 vezes por segundo)."""
        if self.net is None or view is None:
            return
        now = time.time()
        if now - self._cur_t < 0.1:
            return
        gp = self.ground_point(view, mx, my)
        if gp is not None:
            self._cur_t = now
            self.net.send_fx("cur", x=round(gp[0], 2), z=round(gp[1], 2))

    def set_ruler_rule(self, rule):
        if rule in dict(fx.RULES):
            self.ruler_rule = rule

    def _ruler_point(self, view, mx, my, free):
        gp = self.ground_point(view, mx, my)
        if gp is None:
            return None
        return gp if free else fx.snap_center(gp)

    def ruler_press(self, view, mx, my, mods):
        a = self._ruler_point(view, mx, my, bool(mods & glfw.MOD_ALT))
        if a is not None:
            self._ruler = {"view": view, "a": a, "b": a, "active": False, "p0": (mx, my),
                           "free": bool(mods & glfw.MOD_ALT)}

    def ruler_move(self, mx, my):
        r = self._ruler
        if r is None:
            return
        if not r["active"] and math.hypot(mx - r["p0"][0], my - r["p0"][1]) > CLICK_SLOP:
            r["active"] = True
        if r["active"]:
            b = self._ruler_point(r["view"], mx, my, r["free"])
            if b is not None and b != r["b"]:
                r["b"] = b
                self._send_fx("ruler", a=list(r["a"]), b=list(b), rule=self.ruler_rule)

    def ruler_release(self, mx, my):
        r, self._ruler = self._ruler, None
        if r is None:
            return
        if r["active"]:
            self._send_fx("ruler", off=True)
            return
        gp = self.ground_point(r["view"], mx, my)            # clique sem arrastar = ping
        if gp is not None:
            self._send_fx("ping", x=round(gp[0], 2), z=round(gp[1], 2))

    def draw_rgb(self):
        return fx.DRAW_COLORS[self.draw_color % len(fx.DRAW_COLORS)]

    def draw_press(self, view, mx, my):
        gp = self.ground_point(view, mx, my)
        if gp is not None:
            self._pen = {"view": view, "kind": self.draw_kind, "pts": [gp, gp]}

    def draw_move(self, mx, my):
        d = self._pen
        if d is None:
            return
        gp = self.ground_point(d["view"], mx, my)
        if gp is None:
            return
        if d["kind"] == "pen":
            if math.hypot(gp[0] - d["pts"][-1][0], gp[1] - d["pts"][-1][1]) >= 0.06 and len(d["pts"]) < fx.DRAW_PTS:
                d["pts"].append(gp)
        else:
            d["pts"] = [d["pts"][0], gp]

    def draw_pending(self):
        """Desenho em andamento como dict (ou None se ainda é só um clique)."""
        d = self._pen
        if d is None:
            return None
        pts = d["pts"] if d["kind"] == "pen" else d["pts"][:2]
        if d["kind"] != "pen" and math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) < 0.1:
            return None
        if d["kind"] == "pen":
            pts = fx.simplify(pts)
        return fx.clean_drawing({"k": d["kind"], "pts": pts, "c": self.draw_rgb(),
                                 "w": fx.DRAW_WIDTHS[self.draw_width % len(fx.DRAW_WIDTHS)]}, owner=self.my_name)

    def draw_release(self):
        d = self.draw_pending()
        self._pen = None
        if d is None:
            return
        if len(self.scene.drawings) >= fx.DRAW_MAX:
            self.say("O mapa já tem desenhos demais; apague alguns", 3.0)
            return
        if self.is_player:
            self.net.request_draw(d)
        else:
            before = self.snap()
            d["id"] = self.scene.new_draw_id()
            d["o"] = self.my_name
            self.scene.drawings.append(d)
            self.commit(before)

    def undo_my_drawing(self):
        mine = [d for d in self.scene.drawings if d["o"] == self.my_name]
        if not mine:
            self.say("Você não tem desenho pra apagar", 2.0)
            return
        if self.is_player:
            self.net.request_undraw(mine[-1]["id"])
        else:
            before = self.snap()
            self.scene.drawings.remove(mine[-1])
            self.commit(before)

    @host_only
    def clear_drawings(self):
        if self.scene.drawings:
            before = self.snap()
            self.scene.drawings.clear()
            self.commit(before)
            self.say("Desenhos apagados (Ctrl+Z desfaz)", 3.0)

    def set_draw_kind(self, k):
        if k in fx.DRAW_KINDS:
            self.draw_kind = k

    def set_draw_color(self, i):
        self.draw_color = int(i) % len(fx.DRAW_COLORS)

    def set_draw_width(self, i):
        self.draw_width = int(i) % len(fx.DRAW_WIDTHS)

    def build_fx_prims(self):
        """Tudo que vai por cima do mapa neste quadro: desenhos, pings, cursores, réguas e o que estou fazendo agora."""
        prims = fx.drawing_primitives(self.scene.drawings) + self.fxs.primitives()
        r = self._ruler
        if r is not None and r["active"]:
            prims += fx.ruler_primitives(r["a"], r["b"], fx.color_for(self.my_name), self.ruler_rule)
        d = self.draw_pending() if self._pen is not None else None
        if d is not None:
            prims += fx.drawing_primitives([d])
        return prims

    def cancel(self):
        """Esc / clique curto com o botão direito: desfaz o que estiver "armado"."""
        if self._target_wait:
            self._target_wait = False
        elif self._attach_wait:
            self._attach_wait = False
        elif self._ruler is not None or self._pen is not None:
            if self._ruler is not None and self._ruler["active"]:
                self._send_fx("ruler", off=True)
            self._ruler = self._pen = None
        elif self.numfield is not None:
            self.numfield = None
        elif self.pending_spawn is not None:
            self.pending_spawn = None
        elif self.pasting:
            self.pasting = False
        elif self.poly:
            self.poly = ()
        elif self.area is not None:
            self.area = None
        elif self._drag_item is not None:
            self._drag_item = None
            self.ghost = None
        elif self.has_selection:
            self.deselect()
        elif self.tool != "select":
            self.tool = "select"

    # --- links
    @host_only
    def link_dialog(self):
        t = self.target
        if t is None:
            return
        name = t.name if self.selected is not None else t.label
        self.dialog = {"mode": "link", "name": t.link, "front": "", "back": "", "mini": "", "target": t,
                       "title": name}

    def open_selected_link(self):
        t = self.target
        if t is not None:
            self.open_link_of(t)

    def open_link_of(self, t):
        if not getattr(t, "link", ""):
            self.say("Esse objeto não tem link", 1.5)
            return
        self.say(open_link(t.link), 3.0)

    # --- janelas (novo personagem / camada / texto / link)
    @host_only
    def rider_from_item(self, prop, it):
        """Ser vivo da biblioteca: se ele veio com personagem (arquivo .json com 2D e 3D), o token entra sozinho;
        senão pede o token."""
        ch = next((c for c in self.characters.items if it.char and c.name == it.char), None)
        if ch is None or not ch.layers:
            self.ask_rider_token(prop, it.name)
            return
        before = self.snap()
        cx, cz = prop.center()
        tok = self.scene.add_token((int(math.floor(cx)), int(math.floor(cz))), name=ch.name, color=(0.5, 0.5, 0.55),
                                   layers=ch.layers)
        if tok is None:
            self.ask_rider_token(prop, it.name)
            return
        if not tok.visible_layers():
            tok.solo(0)
        tok.sx, tok.sy = ch.sx, ch.sy
        self.commit(before)
        self.say(f"{ch.name}: modelo 3D e token colocados", 3.0)

    @host_only
    def ask_rider_token(self, prop, name=""):
        """Ser vivo recém-colocado: pede o token dele (mesma janela do personagem) e põe em cima do modelo."""
        if prop is None or prop.kind != "model" or not prop.alive or self.scene.rider_of(prop) is not None:
            return
        self.dialog = {"mode": "character", "name": name, "front": "", "back": "", "mini": "", "down": "",
                       "rider": prop}

    @host_only
    def new_character_dialog(self):
        self.dialog = {"mode": "character", "name": "", "front": "", "back": "", "mini": "", "down": ""}

    def player_token_dialog(self):
        """Jogador conectado: monta o token dele (mesma janela do personagem) e depois clica onde ele entra."""
        if self.is_player:
            self.dialog = {"mode": "character", "name": "", "front": "", "back": "", "mini": "", "down": ""}

    @host_only
    def new_layer_dialog(self):
        if self.selected is None:
            return
        n = len(self.selected.layers) + 1
        self.dialog = {"mode": "layer", "name": f"Forma {n}", "front": "", "back": "", "mini": "", "down": ""}

    @host_only
    def new_text_dialog(self, cell):
        self.dialog = {"mode": "text", "name": "", "front": "", "back": "", "mini": "", "cell": cell,
                       "target": None, "font": ""}

    @host_only
    def edit_text_dialog(self):
        p = self.sel_prop
        if p is not None and p.kind == "text":
            self.dialog = {"mode": "text", "name": p.text, "front": "", "back": "", "mini": "", "cell": p.cell,
                           "target": p, "font": p.font}

    def dialog_font(self, key):
        if self.dialog is not None:
            self.dialog["font"] = key

    @host_only
    def cycle_text_font(self):
        p = self.sel_prop
        if p is None or p.kind != "text":
            return
        before = self.snap()
        i = FONT_KEYS.index(p.font) if p.font in FONT_KEYS else 0
        p.font = FONT_KEYS[(i + 1) % len(FONT_KEYS)]
        self.commit(before)

    # --- personagem em arquivo (.json com as imagens dentro)
    def import_character_dialog(self):
        if self.picker.start(tag=("char", "import"), kind="json", multiple=True,
                             title="Abrir personagem(ns) (.json) — pode escolher vários"):
            self.say("Escolha o arquivo do personagem na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    def _export_source(self):
        """(nome, camadas, tamanhos) do que o botão Exportar leva: o token selecionado ou o personagem armado."""
        if self.selected is not None:
            t = self.selected
            return t.name, t.layers, (t.sx, t.sy, t.s2)
        kind, i = self.token_source
        if kind == "char" and 0 <= i < len(self.characters.items):
            ch = self.characters.items[i]
            return ch.name, ch.layers, (ch.sx, ch.sy, ch.s2)
        return None

    def export_character_dialog(self):
        src = self._export_source()
        if src is None:
            self.say("Selecione um token (ou escolha um personagem em Meus) pra exportar", 3.0)
            return
        self._export_src = src
        if self.picker.start(tag=("char", "export"), kind="json", save=True, title="Salvar personagem (.json)",
                             filename=(re.sub(r"[^\w\- ]+", "_", src[0]).strip() or "personagem") + ".json",
                             start_dir=self._last_export_dir()):
            self.say("Escolha onde salvar na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    def _last_export_dir(self):
        d = getattr(self, "_export_dir", "")
        return d if d and os.path.isdir(d) else os.path.expanduser("~")

    def export_character_file(self, path):
        src = getattr(self, "_export_src", None)
        if src is None:
            return False
        self._export_dir = os.path.dirname(os.path.abspath(path))
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            charfile.export_character(path, *src)
        except (ValueError, OSError) as e:
            self.say(f"Não consegui exportar: {e}", 6.0)
            return False
        self.say(f"{src[0]} salvo em {os.path.basename(path)}", 4.0)
        return True

    def export_all_characters(self):
        """Salva todos os personagens de Meus (e os tokens da mesa que não estão em Meus) em .json, na pasta
        personagens_exportados/, com as imagens dentro de cada arquivo."""
        out = os.path.join(ROOT, "personagens_exportados")
        os.makedirs(out, exist_ok=True)
        todos = [(c.name, c.layers, (c.sx, c.sy, c.s2), c.folder) for c in self.characters.items]
        nomes = {n for n, *_ in todos}
        todos += [(t.name, t.layers, (t.sx, t.sy, t.s2), "") for t in self.scene.tokens if t.name not in nomes and t.layers]
        ok, falhas = 0, []
        for name, layers, sizes, folder in todos:
            sub = os.path.join(out, *[p for p in re.split(r"[\\/]+", folder) if p and p not in (".", "..")]) if folder else out
            os.makedirs(sub, exist_ok=True)
            fname = re.sub(r"[^\w\- ]+", "_", name).strip() or "personagem"
            try:
                charfile.export_character(os.path.join(sub, fname + ".json"), name, layers, sizes)
                ok += 1
            except (ValueError, OSError) as e:
                falhas.append(f"{name} ({e})")
        msg = f"{ok} personagem(ns) salvo(s) em {out}"
        if falhas:
            msg += f"; sem imagem: {', '.join(falhas[:3])}" + ("..." if len(falhas) > 3 else "")
        self.say(msg, 9.0)
        return ok, falhas

    def import_character_file(self, path):
        """Lê o .json. Mestre: entra na lista Meus. Jogador: fica pronto pra clicar no tabuleiro e entrar."""
        try:
            data = charfile.import_character(path)
        except ValueError as e:
            self.say(f"Personagem não serve: {e}", 6.0)
            return False
        if self.settings is not None:
            self.settings.set("last_character", os.path.abspath(path))
        if self.is_player:
            layers = data["layers"]
            first = next((l for l in layers if l["visible"]), layers[0])
            rest = [l for l in layers if l is not first]
            self.pending_spawn = {"name": data["name"], "front": first["front"], "back": first["back"],
                                  "mini": first["mini"], "down": first.get("down", ""),
                                  "sizes": (data["sx"], data["sy"], data["s2"]),
                                  "layers": [{"name": l.get("name", "Forma"), "front": l["front"],
                                              "back": l.get("back", ""), "mini": l.get("mini", ""),
                                              "down": l.get("down", "")} for l in rest]}
            self.say(f"Clique no tabuleiro pra colocar {data['name']}", 5.0)
            return True
        self.characters.add_imported(data)
        self.tab = "chars"
        self.set_char(len(self.characters.items) - 1)
        m = data.get("model")
        if m:                                           # o arquivo traz o ser vivo em 3D: vai pra biblioteca de objetos
            self.objects.add_file(m["path"], name=data["name"], mscale=m["mscale"], yaw=m["yaw"], flip=m["flip"],
                                  alive=True, char=data["name"])
            self.say(f"{data['name']} importado, com o modelo 3D (Objetos > Seres vivos). Clique no tabuleiro pra colocar", 6.0)
        else:
            self.say(f"{data['name']} importado. Clique no tabuleiro pra colocar", 4.0)
        return True

    @staticmethod
    def expand_json_paths(paths, limit=2000):
        """Pastas viram a lista de .json dentro delas (recursivo); arquivos .json soltos entram como estão."""
        out = []
        for p in paths:
            if os.path.isdir(p):
                for root, _dirs, files in os.walk(p):
                    out += [os.path.join(root, f) for f in sorted(files) if f.lower().endswith(".json")]
            elif p.lower().endswith(".json"):
                out.append(p)
            if len(out) >= limit:
                break
        return out[:limit]

    @host_only
    def import_characters_bulk(self, paths):
        """Importa vários personagens de uma vez (pasta de pack de monstros ou vários .json). Resume no fim."""
        ok, bad = 0, []
        for path in self.expand_json_paths(paths):
            try:
                data = charfile.import_character(path)
            except ValueError as e:
                bad.append(f"{os.path.basename(path)}: {e}")
                continue
            self.characters.add_imported(data)
            m = data.get("model")
            if m:
                self.objects.add_file(m["path"], name=data["name"], mscale=m["mscale"], yaw=m["yaw"], flip=m["flip"],
                                      alive=True, char=data["name"])
            ok += 1
        if ok:
            self.tab = "chars"
            self.set_char(len(self.characters.items) - 1)
        if bad:
            print("[importar em lote] ignorados:\n  " + "\n  ".join(bad[:50]))
        self.say(f"{ok} personagem(ns) importado(s)" + (f", {len(bad)} ignorado(s) (veja o terminal)" if bad else ""), 6.0)
        return ok, bad

    def last_character_path(self):
        path = self.settings.get("last_character") if self.settings is not None else ""
        return path if path and os.path.isfile(path) else ""

    def import_last_character(self):
        path = self.last_character_path()
        if path:
            self.import_character_file(path)

    def media_async(self, path, then):
        """Imagem pronta pra usar, sem travar a tela: imagem comum vale na hora; vídeo (.webm, .mp4...) é convertido
        numa thread (com barra de progresso) e `then(caminho)` roda quando acabar. Erros viram aviso."""
        if not is_video(path):
            try:
                check_image(path)
            except ValueError as e:
                self.say(f"{os.path.basename(path)}: {e}", 6.0)
                return
            then(path)
            return
        self.video_queue.append((path, then))
        self._next_video()

    def _next_video(self):
        if self.video_job is None and self.video_queue:
            path, then = self.video_queue.pop(0)
            self.video_job = VideoJob(path, then)

    def cancel_video(self):
        if self.video_job is not None:
            self.video_job.cancel.set()
        self.video_queue.clear()

    def poll_video(self):
        for item in list(self.bg_jobs):
            t, box, name, to_library, alive = item
            if t.is_alive():
                continue
            self.bg_jobs.remove(item)
            if "err" in box:
                self.say(f"{name}: {box['err']}", 7.0)
            elif "res" in box:
                if to_library:
                    it = self.objects.add_file(box["res"][0], folder=self.obj_folder if self.obj_folder else "", alive=alive)
                    self.say(f"{it.name} guardado na biblioteca 3D ({box['res'][1]:,} triângulos)".replace(",", "."), 4.0)
                else:
                    self._model_ready(box["res"][0], box["res"][1], name, alive)
        job = self.video_job
        if job is None or not job.poll():
            return
        self.video_job = None
        if job.error:
            if job.error != "cancelado":
                self.say(f"{job.name}: {job.error}", 6.0)
        else:
            try:
                check_image(job.result)
                job.then(job.result)
            except ValueError as e:
                self.say(f"{job.name}: {e}", 6.0)
        self._next_video()

    def fill_dialog(self, paths):
        """Preenche os campos vazios, na ordem frente -> costas -> mini."""
        d = self.dialog
        if d is None or d["mode"] not in ("character", "layer"):
            return
        for p in paths:
            self.media_async(p, lambda path, p=p: self._fill_slot(path, p))

    def _fill_slot(self, path, orig):
        d = self.dialog
        if d is None or d["mode"] not in ("character", "layer"):
            return
        slot = next((k for k in ("front", "back", "mini", "down") if not d.get(k)), None)
        if slot is None:
            return
        d[slot] = normalize_path(path)
        if slot == "front" and d["mode"] == "character" and not d["name"].strip():
            d["name"] = pretty_name(orig)

    def dialog_pick(self, slot):
        titles = {"front": "Imagem de frente", "back": "Imagem de costas", "mini": "Mini visto de cima", "down": "Imagem do token caído"}
        if self.picker.start(tag=("dialog", slot), title=titles[slot]):
            self.say("Escolha a imagem na janela do sistema...", 5.0)
        else:
            self.say("Já tem um seletor de arquivo aberto")

    def dialog_clear(self, slot):
        if self.dialog is not None:
            self.dialog[slot] = ""

    def dialog_cancel(self):
        self.dialog = None

    def dialog_ready(self):
        d = self.dialog
        if d is None:
            return False
        if d["mode"] == "link":
            return True  # vazio = remove o link
        if d["mode"] == "color":
            return colorpick.parse_hex(d["name"]) is not None
        if d["mode"] in ("text", "folder"):
            return bool(d["name"].strip())
        return bool(d["name"].strip() and d["front"])

    def dialog_confirm(self):
        d = self.dialog
        if d is None or not self.dialog_ready():
            return
        name = d["name"].strip()
        mode = d["mode"]
        if mode == "color":
            rgb = colorpick.parse_hex(name)
            if d["target"] == "props":
                n = self.apply_color(self.props_selected(), rgb)
                self.say(f"{n} objeto(s) pintado(s)" if n else "Sem mudança", 2.0)
            else:
                self.color_pick_swatch(self.paint, rgb)
            self.dialog = None
            return
        if mode == "folder" and d.get("kind") == "prefab":
            used = self.prefabs.add(name, self.scene.copy_group(self.props_selected()))
            self.dialog = None
            self.say(f"Prefab salvo: {used}" if used else "Não consegui salvar o prefab", 3.0)
            return
        if mode == "folder":
            lib = self._lib(d["kind"])
            if d.get("target"):
                new = lib.rename_folder(d["target"], name)
            else:
                new = lib.add_folder(name)
            if new is None:
                self.say("Nome inválido ou já existe uma pasta com esse nome", 3.0)
                return
            self.set_view_folder(d["kind"], new)
            self.dialog = None
            return
        if mode == "character" and self.is_player:
            self.pending_spawn = {"name": name, "front": d["front"], "back": d["back"], "mini": d["mini"],
                                  "down": d.get("down", "")}
            self.say(f"Clique no tabuleiro pra colocar {name}", 5.0)
        elif mode == "character" and d.get("rider") is not None:
            host = d["rider"]
            ch = self.characters.add(name, d["front"], d["back"], d["mini"], down=d.get("down", ""))
            before = self.snap()
            cx, cz = host.center()
            tok = self.scene.add_token((int(math.floor(cx)), int(math.floor(cz))), name=name, color=(0.5, 0.5, 0.55),
                                       layers=ch.layers) if host in self.scene.props else None
            if tok is not None:
                if tok.layers and not tok.visible_layers():
                    tok.solo(0)
                tok.sx, tok.sy = ch.sx, ch.sy
                self.commit(before)
                self.say(f"Token de {name} colocado no modelo", 3.0)
            else:
                self.say("Não consegui pôr o token: o modelo sumiu ou já tem um", 4.0)
        elif mode == "character":
            ch = self.characters.add(name, d["front"], d["back"], d["mini"], down=d.get("down", ""))
            if self.char_folder:                          # criado olhando uma pasta: já entra nela
                ch.folder = self.char_folder
                self.characters.save()
            self.tab = "chars"
            self.set_char(len(self.characters.items) - 1)
            self.say(f"{name} criado. Clique no tabuleiro pra colocar", 4.0)
        elif mode == "layer":
            if self.selected is not None:
                before = self.snap()
                self.selected.add_layer(d["front"], name, d["back"], d["mini"], visible=True, down=d.get("down", ""))
                self.selected.solo(len(self.selected.layers) - 1)  # já mostra a camada nova
                self.commit(before)
                self.say(f"Camada {name} adicionada")
        elif mode == "text":
            before = self.snap()
            if d.get("target") is not None:
                d["target"].text = name
                d["target"].font = d.get("font", "")
                self.say("Texto alterado", 1.5)
            else:
                p = self.scene.add_prop(d["cell"], kind="text", text=name, font=d.get("font", ""))
                self.say("Texto colocado" if p else "Já tem um texto nessa célula", 2.0)
            self.commit(before)
        elif mode == "link":
            target = d.get("target")
            if target is not None:
                if name and normalize_link(name) is None:
                    self.say("Link inválido (use http://... ou um arquivo/pasta que exista)", 4.0)
                    return  # mantém a janela aberta pra corrigir
                before = self.snap()
                target.link = name
                self.commit(before)
                self.say("Link salvo (Ctrl+clique abre)" if name else "Link removido", 2.5)
        self.dialog = None

    # ------------------------------------------------------------ colocar tokens e objetos
    @host_only
    def place_item(self, cell, item):
        kind, i = item
        layers = None
        if kind == "preset":
            name, color = PRESETS[i]
        else:
            if not 0 <= i < len(self.characters.items):
                return None
            ch = self.characters.items[i]
            name, color, layers = ch.name, (0.5, 0.5, 0.55), ch.layers
        before = self.snap()
        n = sum(1 for t in self.scene.tokens if t.name == name or t.name.startswith(name + " "))
        label = name if n == 0 else f"{name} {n + 1}"
        tok = self.scene.add_token(cell, name=label, color=color, layers=layers)
        if tok is not None and tok.layers and not tok.visible_layers():
            tok.solo(0)
        if tok is not None and kind != "preset":
            tok.sx, tok.sy, tok.s2 = ch.sx, ch.sy, ch.s2
        self.say(f"{label} colocado" if tok else "Célula ocupada", 2.0)
        self.commit(before)
        return tok

    def _build_spec(self, cell, yaw=True):
        """(tipo, extras) do que a ferramenta Construir colocaria nesta célula (usado pra pôr e pra pré-visualizar)."""
        kind, _label, extra = BUILD_PALETTE.get(self.build_kind, (self.build_kind, "", {}))
        extra = dict(extra)
        if kind == "door":
            extra["orient"] = self.auto_orient(cell)
        if kind in STACKABLE and "elev" not in extra:   # em cima de relevo/escada: já nasce apoiado nele
            extra["elev"] = self.scene.ground_at(cell[0] + 0.5, cell[1] + 0.5)
        if kind == "ceiling":                            # teto vai no topo das paredes empilhadas
            extra["elev"] = self.scene.ceiling_elev_at(cell, extra.get("elev", 2.2))
        if yaw and kind in ROT_KINDS and self.build_yaw:
            extra["yaw"] = self.build_yaw
        return kind, extra

    @host_only
    def build_at(self, cell, quiet=False):
        kind, extra = self._build_spec(cell)
        if kind == "text":
            self.new_text_dialog(cell)
            return None
        p = self.scene.add_prop(cell, kind=kind, **extra)
        if p is None and not quiet:
            self.say("Célula ocupada", 1.5)
        elif p is not None and p.kind == "model" and p.model:
            self.scene.fit_model(p)                     # modelo da paleta (ex.: caixa de madeira): pegada exata
        return p

    def _build_preview(self, cell):
        """Retângulo e cor da prévia do que Construir colocaria em `cell` (verde cabe, vermelho não cabe)."""
        kind, extra = self._build_spec(cell)
        if kind == "text":
            return None
        extra = dict(extra)
        prop = Prop(cell=cell, size=tuple(extra.pop("size", None) or KINDS[kind]["size"]),
                    color=tuple(KINDS[kind]["color"]), kind=kind)
        for k, v in extra.items():
            setattr(prop, k, v)
        ok = not (prop.blocks and any(self.scene.cell_blocked(c, span=self.scene._span(prop)) for c in prop.cells()))
        if ok:
            self.scene._index()
            ok = not any(q.kind == kind and abs(q.elev - prop.elev) < 0.01 for q in self.scene._anchor.get(cell, ()))
        xs = [c[0] for c in prop.corners()]
        zs = [c[1] for c in prop.corners()]
        return (min(xs), min(zs), max(xs), max(zs)), ok

    def rotate_build(self, step=45.0):
        """R com a ferramenta Construir: gira o que vai ser colocado (paredes, caixas, chãos, lajes, tetos)."""
        self.build_yaw = (self.build_yaw + step) % 360.0
        self.say(f"Giro de construção: {self.build_yaw:.0f}°", 1.5)

    @host_only
    def toggle_area_hollow(self):
        self.area_hollow = not self.area_hollow

    # --- contorno: clica vários pontos, liga com parede (ou o tipo escolhido) e preenche piso/teto por dentro
    poly_on = False
    poly = ()          # pontos (células) clicados
    poly_floor = True
    poly_roof = False
    poly_open = False  # modo Caminho: linha aberta (estrada, rio) com largura, feita de chão na cor escolhida
    poly_w = 3

    def toggle_poly_open(self):
        self.poly_open = not self.poly_open

    def set_poly_w(self, delta):
        self.poly_w = max(1, min(15, self.poly_w + delta))

    @staticmethod
    def widen_cells(cells, w):
        """Engorda uma linha de células até a largura `w` (em casas), com pontas arredondadas."""
        r = w / 2.0
        k = int(r) + 1
        out, seen = [], set()
        for (x, z) in cells:
            for dx in range(-k, k + 1):
                for dz in range(-k, k + 1):
                    c = (x + dx, z + dz)
                    if c not in seen and dx * dx + dz * dz <= r * r:
                        seen.add(c)
                        out.append(c)
        return out

    def toggle_poly(self):
        self.poly_on = not self.poly_on
        self.poly = ()
        self.area = None
        if self.poly_on:
            self.say("Contorno: clique nos cantos, Enter fecha e constrói", 3.0)

    def toggle_poly_floor(self):
        self.poly_floor = not self.poly_floor

    def toggle_poly_roof(self):
        self.poly_roof = not self.poly_roof

    def poly_add(self, cell):
        if self.poly and self.poly[-1] == cell:
            return
        self.poly = tuple(self.poly) + (cell,)

    def poly_undo(self):
        self.poly = tuple(self.poly)[:-1]

    @classmethod
    def poly_outline(cls, pts, close=True):
        """Células da linha que liga os pontos em ordem (e o último ao primeiro se `close`), sem repetir."""
        pts = list(pts)
        if len(pts) == 1:
            return [pts[0]]
        pairs = list(zip(pts, pts[1:]))
        if close and len(pts) >= 3:
            pairs.append((pts[-1], pts[0]))
        out, seen = [], set()
        for a, b in pairs:
            for c in cls.line_cells(a, b):
                if c not in seen:
                    seen.add(c)
                    out.append(c)
        return out

    @classmethod
    def poly_inside(cls, pts):
        """Células dentro do contorno fechado (sem as do próprio contorno), pelo centro da célula (par-ímpar)."""
        pts = list(pts)
        if len(pts) < 3:
            return []
        edge = set(cls.poly_outline(pts, True))
        xs, zs = [c[0] for c in pts], [c[1] for c in pts]
        out = []
        for z in range(min(zs), max(zs) + 1):
            for x in range(min(xs), max(xs) + 1):
                if (x, z) in edge:
                    continue
                px, pz, hit = x + 0.5, z + 0.5, False
                j = len(pts) - 1
                for i in range(len(pts)):
                    xi, zi = pts[i][0] + 0.5, pts[i][1] + 0.5
                    xj, zj = pts[j][0] + 0.5, pts[j][1] + 0.5
                    if (zi > pz) != (zj > pz) and px < (xj - xi) * (pz - zi) / (zj - zi) + xi:
                        hit = not hit
                    j = i
                if hit:
                    out.append((x, z))
        return out

    @host_only
    def build_poly(self):
        """Enter no modo Contorno: liga os pontos (fechando o último no primeiro), enche o piso e o teto se marcados."""
        pts = list(self.poly)
        if len(pts) < 2:
            self.say("Marque pelo menos 2 pontos", 2.5)
            return 0
        if self.poly_open:
            cells = self.widen_cells(self.poly_outline(pts, False), self.poly_w)
            if len(cells) > AREA_MAX:
                self.say(f"Caminho grande demais. O limite é {AREA_MAX}", 4.0)
                return 0
            before = self.snap()
            made = self.scene.add_props_bulk(cells, "floor", color=tuple(self.paint_color()))
            self.commit(before)
            self.say(f"Caminho: {len(made)} célula(s) de chão", 3.0)
            self.poly = ()
            return len(made)
        close = len(pts) >= 3
        edge = self.poly_outline(pts, close)
        inside = self.poly_inside(pts) if close else []
        if len(edge) + 2 * len(inside) > AREA_MAX:
            self.say(f"Forma grande demais. O limite é {AREA_MAX}", 4.0)
            return 0
        kind, _label, extra = BUILD_PALETTE.get(self.build_kind, (self.build_kind, "", {}))
        if kind == "text":
            self.say("Texto não vai em contorno: use a ferramenta Construir", 3.0)
            return 0
        before = self.snap()
        n_floor = n_roof = 0
        if self.poly_floor and close:
            n_floor = len(self.scene.add_props_bulk(inside + [c for c in edge], "floor"))
        if kind == "door":
            made = [p for p in (self.scene.add_prop(c, kind=kind, **dict(extra, orient=self.auto_orient(c)))
                                for c in edge) if p is not None]
        else:
            made = self.scene.add_props_bulk(edge, kind, **dict(extra))
        if self.poly_roof and close:
            roof = self.scene.add_props_bulk(inside + list(edge), "ceiling")
            for q in roof:
                q.elev = self.scene.ceiling_elev_at(q.cell, 2.2)
            n_roof = len(roof)
        self.commit(before)
        self.say(f"Contorno: {len(made)} peça(s), {n_floor} piso(s), {n_roof} teto(s)", 3.0)
        self.poly = ()
        return len(made)

    area_line = 0      # 0 retângulo, 1 diagonal "\\" (canto sup. esq. -> inf. dir.), 2 diagonal "/"

    def cycle_area_line(self):
        self.area_line = (self.area_line + 1) % 3

    @staticmethod
    def line_cells(a, b):
        """Células de a até b em linha (Bresenham ligado por lados, pra parede diagonal não ter furo)."""
        (x, z), (x1, z1) = a, b
        dx, dz = abs(x1 - x), abs(z1 - z)
        sx, sz = (1 if x1 > x else -1), (1 if z1 > z else -1)
        out, err = [(x, z)], dx - dz
        while (x, z) != (x1, z1):
            e2 = 2 * err
            if e2 > -dz and (x, z) != (x1, z1) and e2 - 0 > -dz:
                err -= dz
                x += sx
                out.append((x, z))
                if (x, z) == (x1, z1):
                    break
            if 2 * err < dx:
                err += dx
                z += sz
                out.append((x, z))
        return out

    def _area_list(self):
        if self.area is None:
            return []
        x0, z0, x1, z1 = self.area
        if self.area_line == 1:
            return self.line_cells((x0, z0), (x1, z1))
        if self.area_line == 2:
            return self.line_cells((x0, z1), (x1, z0))
        if self.area_hollow and x1 - x0 >= 2 and z1 - z0 >= 2:
            return [(x, z) for x in range(x0, x1 + 1) for z in range(z0, z1 + 1)
                    if x in (x0, x1) or z in (z0, z1)]
        return [(x, z) for x in range(x0, x1 + 1) for z in range(z0, z1 + 1)]

    @host_only
    def erase_area(self):
        """Apaga todos os objetos que tocam a área marcada (um único Ctrl+Z)."""
        if self.area is None:
            return 0
        x0, z0, x1, z1 = self.area
        victims = [q for q in self.scene.props if self.scene.is_pickable(q)
                   and any(x0 <= c[0] <= x1 and z0 <= c[1] <= z1 for c in q.cells())]
        before = self.snap()
        for q in victims:
            self.scene._drop_prop(q)
        self.commit(before)
        self.say(f"{len(victims)} objeto(s) apagado(s) da área", 3.0)
        self.area = None
        return len(victims)

    @host_only
    def eyedrop(self):
        """I: pega o tipo do objeto sob o mouse e já deixa a ferramenta Construir pronta pra pôr outro igual."""
        if not self.editing or self.hover is None:
            return
        q = self.scene.prop_at(self.hover)
        if q is None:
            self.say("Nada aí pra copiar o tipo", 1.5)
            return
        for key, (kind, label, extra) in BUILD_PALETTE.items():
            if kind == q.kind and all(getattr(q, a, None) == v for a, v in extra.items() if a in ("win", "double")) \
                    and (kind not in ("wall", "door") or bool(getattr(q, "win", False)) == bool(extra.get("win"))
                         and bool(q.double) == bool(extra.get("double"))):
                self.set_build_kind(key)
                if q.kind in ROT_KINDS:
                    self.build_yaw = q.yaw % 360.0
                self.say(f"Tipo pego: {label}", 1.5)
                return
        self.say("Esse objeto não está na paleta de construção", 2.0)

    def set_level_cut(self, cut):
        """Cortar o prédio: mostra só o que está abaixo da laje `cut` (None = tudo). Vale só pra quem clicou:
        o jogador também escolhe o andar que quer ver, sem mudar nada pros outros."""
        self.scene.set_cut(cut)
        self.selected = self.selected if (self.selected is not None and self.scene.token_shown(self.selected)) else None
        self.sel_prop = self.sel_prop if (self.sel_prop is not None and self.scene.is_visible(self.sel_prop)) else None
        self.sel_group = [q for q in self.sel_group if self.scene.is_visible(q)]

    @host_only
    def set_prop_elev(self, v, exact=False):
        p = self.sel_prop
        if p is None or p.kind in ("image", "text"):
            return
        before = self.snap()
        p.elev = max(-8.0, min(ELEV_MAX, round(float(v), 2) if exact else round(float(v) * 20) / 20))
        self.commit(before, key=("elev", id(p)))

    # ------------------------------------------------------------ vistas e picking
    def view_rects(self, ww, wh):
        x0, x1 = (0, ww) if self.ui_hidden else (LEFT_W, ww - RIGHT_W)
        if self.view_mode == "3d":
            return {"3d": (x0, 0, x1 - x0, wh)}
        if self.view_mode == "2d":
            return {"2d": (x0, 0, x1 - x0, wh)}
        mid = (x0 + x1) / 2
        return {"3d": (x0, 0, mid - x0, wh), "2d": (mid, 0, x1 - mid, wh)}

    def win_size(self):
        return glfw.get_window_size(self.win)

    def view_at(self, mx, my):
        """Vista sob o cursor ("3d", "2d") ou None (painéis, janela aberta, fora do tabuleiro)."""
        if self.dialog is not None or self.ui.over_panel(mx, my):
            return None
        ww, wh = self.win_size()
        for name, (x, y, w, h) in self.view_rects(ww, wh).items():
            if x <= mx <= x + w and y <= my <= y + h:
                return name
        return None

    def pick(self, view, mx, my):
        """(token, célula) sob o cursor na vista dada."""
        ww, wh = self.win_size()
        rx, ry, rw, rh = self.view_rects(ww, wh)[view]
        if view == "3d":
            origin, d = self.camera.ray(mx - rx, my - ry, max(rw, 1), max(rh, 1))
            tok = self.scene.pick_token(origin, d)
            p = self.scene.ray_ground(origin, d)
            self._hit_y = None if p is None else float(p[1])
            cell = None if p is None else (int(np.floor(p[0])), int(np.floor(p[2])))
            return tok, cell
        wx, wz = self.cam2d.screen_to_world(mx - rx, my - ry, max(rw, 1), max(rh, 1))
        return self.scene.token_near(wx, wz), (int(np.floor(wx)), int(np.floor(wz)))

    def pick_prop(self, view, mx, my, cell):
        """Objeto do mapa sob o cursor: em 3D acerta a caixa do objeto; senão, o de cima na célula."""
        if view == "3d":
            ww, wh = self.win_size()
            rx, ry, rw, rh = self.view_rects(ww, wh)[view]
            origin, d = self.camera.ray(mx - rx, my - ry, max(rw, 1), max(rh, 1))
            p = self.scene.pick_prop(origin, d)
            if p is not None:
                return p
        return self.scene.prop_at(cell) if cell is not None else None

    def ground_point(self, view, mx, my):
        """Ponto (x, z) do chão sob o cursor."""
        ww, wh = self.win_size()
        rx, ry, rw, rh = self.view_rects(ww, wh)[view]
        if view == "3d":
            origin, d = self.camera.ray(mx - rx, my - ry, max(rw, 1), max(rh, 1))
            p = self.scene.ray_ground(origin, d)
            return None if p is None else (float(p[0]), float(p[2]))
        return self.cam2d.screen_to_world(mx - rx, my - ry, max(rw, 1), max(rh, 1))

    def toggle_chat(self):
        if getattr(self.net, "chat", None) is None:
            self.say("O chat funciona numa sala aberta pra jogadores", 3.0)
            return
        self.chat_open = not self.chat_open
        if self.chat_open:
            self.net.unread = 0

    def chat_send(self, img_path=""):
        text = self.chat_text.strip()
        if not (text or img_path) or getattr(self.net, "chat", None) is None:
            self.chat_open = False
            return
        try:
            self.net.post_chat(text, img_path)
        except ValueError as e:
            self.say(f"Imagem não serve: {e}", 4.0)
            return
        self.chat_text = ""
        self.chat_open = False

    def chat_send_image(self, path):
        self.media_async(path, self.chat_send)

    def chat_pick_image(self):
        if self.picker.start(tag=("chat", "image"), title="Imagem ou GIF pro chat"):
            self.say("Escolha a imagem na janela do sistema...", 5.0)

    def chat_key(self, win, key, mods):
        """Teclas com o chat aberto: só edição de texto."""
        if key == glfw.KEY_ESCAPE:
            self.chat_open = False
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            self.chat_send()
        elif key == glfw.KEY_BACKSPACE:
            self.chat_text = self.chat_text[:-1]
        elif key == glfw.KEY_V and self._ctrl(mods):
            try:
                clip = (glfw.get_clipboard_string(win) or b"")
                clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
            except Exception:
                clip = ""
            self.chat_text = (self.chat_text + clip.replace("\r", " ").replace("\n", " ").replace("\t", " "))[:300]

    @property
    def flying(self):
        return bool(getattr(getattr(self, "camera", None), "fly", False))

    def toggle_ui(self):
        if self.dialog is not None:
            return
        self.ui_hidden = not self.ui_hidden
        if self.ui_hidden:
            self.say("Visão limpa: F1 mostra os painéis de novo", 3.0)

    def toggle_fly(self):
        fly = self.camera.toggle_fly()
        self.say("Câmera livre: W/S/A/D voam, E sobe, Q desce, botão direito olha, Shift acelera  |  C volta" if fly
                 else "Câmera orbital", 4.0)

    def player_rotate(self, radians):
        """Jogador gira um token (o mestre aplica e todo mundo vê)."""
        tok = self.selected
        if not self.is_player or tok is None:
            return
        if self.net.my_lock:
            self.say("O mestre travou o movimento", 2.0)
            return
        tok.yaw = (tok.yaw + radians) % (2 * math.pi)
        self.net.request_turn(tok.uid, tok.yaw)

    def delete_my_token(self):
        """Jogador: apaga um token que ele mesmo colocou (o mestre confirma de verdade)."""
        t = self.selected
        if not self.is_player or t is None or not self.net.owns(t.uid):
            self.say("Só dá pra apagar os tokens que você colocou", 2.5)
            return
        self.net.request_delete(t.uid)
        self.selected = None
        self.say(f"{t.name} apagado", 2.0)

    def toggle_fullscreen(self):
        """F11: tela cheia / janela."""
        try:
            if glfw.get_window_monitor(self.win):
                x, y, w, h = getattr(self, "_win_geom", (100, 100, 1366, 768))
                glfw.set_window_monitor(self.win, None, x, y, w, h, 0)
            else:
                self._win_geom = (*glfw.get_window_pos(self.win), *glfw.get_window_size(self.win))
                mon = glfw.get_primary_monitor()
                vm = glfw.get_video_mode(mon)
                glfw.set_window_monitor(self.win, mon, 0, 0, vm.size.width, vm.size.height, vm.refresh_rate)
        except Exception as e:
            self.say(f"Não consegui trocar a tela cheia: {e}", 3.0)

    def move_token_group(self, targets, cell):
        """Leva o grupo mantendo as posições relativas (a âncora é o token selecionado)."""
        anchor = self.selected
        dx, dz = cell[0] - anchor.cell[0], cell[1] - anchor.cell[1]
        if not (dx or dz):
            return
        riders = [t for t in targets if t.ride]
        if riders:
            targets = [t for t in targets if not t.ride]
            if not targets:
                self.say("Esse token acompanha um modelo 3D: mova o modelo", 3.0)
                return
        order = sorted(targets, key=lambda t: -(dx * t.cell[0] + dz * t.cell[1]))   # quem vai na frente sai primeiro
        ok = 0
        for t in order:
            if self.scene.move_token(t, (t.cell[0] + dx, t.cell[1] + dz)):
                ok += 1
        self.say(f"{ok} de {len(targets)} tokens andaram" if ok < len(targets) else f"{ok} tokens andaram", 2.0)

    @host_only
    def toggle_fallen(self):
        """Deita/levanta o token (ou o grupo): no 3D ele fica deitado no chão."""
        targets = self.token_targets()
        if not targets:
            return
        before = self.snap()
        new = not all(t.fallen for t in targets)
        for t in targets:
            t.fallen = new
        self.commit(before)
        self.say("Caído" if new else "De pé", 1.5)

    @host_only
    def set_token_walk(self, v):
        """Segundos que o token (ou o grupo) leva pra andar até o destino; 0 = deslize rápido padrão."""
        targets = self.token_targets()
        if not targets:
            return
        before = self.snap()
        v = max(0.0, min(WALK_MAX, round(float(v) * 4) / 4))
        for t in targets:
            t.walk = v
        self.commit(before, key=("walk", id(targets[0])))

    @host_only
    def set_token_aura(self, v):
        """Raio da aura do token (ou do grupo), em casas; 0 apaga."""
        targets = self.token_targets()
        if not targets:
            return
        before = self.snap()
        v = max(0.0, min(fx.AURA_MAX, round(float(v) * 2) / 2))
        for t in targets:
            t.aura = v
        self.commit(before, key=("aura", id(targets[0])))

    @host_only
    def cycle_aura_color(self):
        targets = self.token_targets()
        if not targets:
            return
        before = self.snap()
        cols = fx.AURA_COLORS
        cur = next((i for i, c in enumerate(cols) if tuple(round(v, 2) for v in c) ==
                    tuple(round(v, 2) for v in targets[0].aura_color)), -1)
        col = cols[(cur + 1) % len(cols)]
        for t in targets:
            t.aura_color = col
        self.commit(before)

    @host_only
    def toggle_cond(self, cid):
        """Liga/desliga uma condição no token (ou em todo o grupo: se todos têm, tira; senão põe)."""
        targets = self.token_targets()
        if not targets or cid not in fx.COND_BY_ID:
            return
        before = self.snap()
        add = not all(cid in t.conds for t in targets)
        for t in targets:
            t.conds = fx.clean_conds(set(t.conds) | {cid} if add else set(t.conds) - {cid})
        self.commit(before)

    @host_only
    @host_only
    def set_top_color(self):
        """Pinta só a face de cima das peças selecionadas com a cor escolhida (grama sobre terra, telhado...)."""
        items = [q for q in self.props_selected() if q.kind in TOP_KINDS]
        if not items:
            self.say("Selecione caixa, parede, chão, laje, teto ou relevo", 3.0)
            return
        rgb = tuple(self.paint_color())
        before = self.snap()
        for q in items:
            q.top = rgb
        self.commit(before)
        self.say(f"Topo pintado em {len(items)} peça(s)", 2.0)

    @host_only
    def clear_top_color(self):
        items = [q for q in self.props_selected() if q.top]
        if not items:
            return
        before = self.snap()
        for q in items:
            q.top = ()
        self.commit(before)
        self.say("Topo voltou à cor normal", 2.0)

    @host_only
    def begin_target(self):
        """Objeto selecionado vira gatilho: o próximo clique numa célula escolhe o que ele controla."""
        if self.sel_prop is None or self.sel_prop.kind in ("floor", "ceiling", "image"):
            self.say("Selecione a alavanca/botão (uma caixa, modelo...) primeiro", 3.0)
            return
        self._target_wait = True
        self.say("Clique no objeto que ele controla: porta, luz, parede secreta... (Esc cancela)", 6.0)

    def _target_click(self, view, mx, my):
        self._target_wait = False
        cell = self.pick(view, mx, my)[1]
        p = self.sel_prop
        if cell is None or p is None:
            return
        if cell in p.cells():
            self.say("Escolha outra célula, não a do próprio gatilho", 3.0)
            return
        before = self.snap()
        p.target = f"{cell[0]},{cell[1]}"
        self.commit(before)
        self.say(f"Ligado à célula {cell[0]}, {cell[1]}. No modo Jogar, clicar nele aciona", 4.0)

    @host_only
    def clear_target(self):
        p = self.sel_prop
        if p is None or not p.target:
            return
        before = self.snap()
        p.target = ""
        self.commit(before)
        self.say("Ligação removida", 2.0)

    def use_trigger(self, prop):
        """Clicou num gatilho no modo Jogar (mestre age direto; jogador pede pro mestre)."""
        if self.is_player:
            self.net.request_use(prop.cell)
            return
        before = self.snap()
        what = self.scene.use_prop(prop)
        self.commit(before)
        if self.is_host:
            self.net.poke()
        self.say(f"Algo {what}" if what else "Nada aconteceu", 2.0)

    def begin_attach(self, sit=False):
        """Token selecionado vira carona: o próximo clique num token escolhe quem o carrega."""
        if self.selected is None:
            return
        self._attach_wait = True
        self._attach_sit = sit
        self.say("Clique no veículo/montaria (Esc cancela)." if sit else "Clique no token que vai carregar este (Esc cancela).", 5.0)

    def begin_sit(self):
        self.begin_attach(sit=True)

    def select_uid(self, uid):
        t = self.scene.token_by_uid(uid)
        if t is not None:
            self.selected = t

    @host_only
    def detach_all(self):
        t = self.selected
        if t is None:
            return
        before = self.snap()
        for c in list(self.scene.attached_to(t)):
            self.scene.detach_token(c)
        self.commit(before)

    @host_only
    def detach_selected(self):
        t = self.selected
        if t is not None and t.attach:
            before = self.snap()
            self.scene.detach_token(t)
            self.commit(before)

    @host_only
    def detach_uid(self, uid):
        t = self.scene.token_by_uid(uid)
        if t is not None and t.attach:
            before = self.snap()
            self.scene.detach_token(t)
            self.commit(before)

    def _attach_click(self, view, mx, my):
        self._attach_wait = False
        child = self.selected
        parent, cell = self.pick(view, mx, my)
        if child is not None and parent is None and self._attach_sit:
            prop = self.pick_prop(view, mx, my, cell)
            if prop is not None and prop.kind == "model":              # sentar numa cadeira/banco/trono (modelo 3D)
                self._attach_sit = False
                before = self.snap()
                self.scene.sit_on_prop(child, prop)
                self.commit(before)
                self.say(f"{child.name} sentou. Pra levantar, mova o token.", 3.0)
                return
        if child is None or parent is None or parent is child:
            return
        before = self.snap()
        sit, self._attach_sit = self._attach_sit, False
        if (self.scene.sit_token(child, parent) if sit else self.scene.attach_token(child, parent)):
            self.commit(before)
            self.say(f"{child.name} montou em {parent.name}." if sit else f"{child.name} agora anda junto com {parent.name}.", 3.0)
        else:
            self.say("Não dá pra colar aí (token já é carona, ou carrega outros).", 4.0)

    def player_cond(self, cid):
        t = self.selected
        if self.is_player and t is not None and self.net.owns(t.uid) and cid in fx.COND_BY_ID:
            t.conds = fx.clean_conds(set(t.conds) ^ {cid})
            self.net.request_cond(t.uid, cid)

    def player_fall(self):
        t = self.selected
        if self.is_player and t is not None and self.net.owns(t.uid):
            t.fallen = not t.fallen
            self.net.request_fall(t.uid, t.fallen)

    def player_layer_ok(self):
        t = self.selected
        return self.is_player and t is not None and self.net.owns(t.uid) and len(t.layers) > 1

    def player_layer(self, i):
        """Jogador troca a forma (camada) de um token dele."""
        if self.player_layer_ok():
            self.selected.solo(i)
            self.net.request_layer(self.selected.uid, "solo", i)

    def player_cycle_layers(self, step):
        if self.player_layer_ok():
            self.selected.cycle(step)
            self.net.request_layer(self.selected.uid, "cycle", step)

    def player_select_token(self, uid):
        t = next((t for t in self.scene.tokens if t.uid == uid), None)
        self.selected = None if t is self.selected else t

    def player_rotate_left(self):
        self.player_rotate(-math.pi / 4)

    def player_rotate_right(self):
        self.player_rotate(math.pi / 4)

    def turn_toward(self, view, mx, my, snap=False, final=False):
        """Vira o token selecionado pra onde o mouse aponta."""
        tok = self.selected
        gp = self.ground_point(view, mx, my)
        if tok is None or gp is None:
            return
        dx, dz = gp[0] - tok.pos[0], gp[1] - tok.pos[1]
        if math.hypot(dx, dz) < 0.2:
            return
        yaw = math.atan2(dx, dz)
        if snap:
            step = math.pi / 4
            yaw = round(yaw / step) * step
        tok.yaw = yaw % (2 * math.pi)
        if self.is_player:
            now = time.time()
            if final or now - self._turn_sent > 0.1:   # no máx. 10 pedidos por segundo enquanto arrasta
                self._turn_sent = now
                self.net.request_turn(tok.uid, tok.yaw)

    def player_click(self, view, mx, my, mods):
        """Jogador conectado: seleciona tokens e pede pro mestre mover. Mais nada."""
        tok, cell = self.pick(view, mx, my)
        if self.pending_spawn is not None:
            if cell is None:
                return
            if self.net.my_lock:
                self.say("O mestre travou o movimento", 2.0)
                return
            d = self.pending_spawn
            try:
                if "color" in d:
                    self.net.request_spawn_simple(d["name"], cell, d["color"])
                else:
                    self.net.request_spawn(d["name"], cell, d["front"], d["back"], d["mini"], d.get("sizes"),
                                           d.get("layers"), d.get("down", ""))
            except ValueError as e:
                self.say(f"Imagem não serve: {e}", 4.0)
            else:
                self.say(f"{d['name']} enviado pro mestre", 3.0)
            self.pending_spawn = None
            return
        prop = self.pick_prop(view, mx, my, cell) if tok is None else None
        if mods & glfw.MOD_CONTROL and (tok is not None or (prop is not None and prop.link)):
            self.open_link_of(tok if tok is not None else prop)
        elif tok is not None:
            self.selected = None if tok is self.selected else tok
        elif prop is not None and prop.target:
            self.use_trigger(prop)
        elif prop is not None and prop.link:
            # link de objeto: o 1º clique mostra o endereço, o 2º (em até 6 s) abre
            now = time.time()
            if self._link_ask[0] == prop.link and now - self._link_ask[1] < 6.0:
                self._link_ask = ("", 0.0)
                self.say(open_link(prop.link), 3.0)
            else:
                self._link_ask = (prop.link, now)
                self.say(f"Link: {prop.link}  |  clique de novo pra abrir", 6.0)
        elif self.selected is not None and cell is not None:
            if self.net.my_lock:
                self.say("O mestre travou o movimento", 2.0)
            else:
                self.net.request_move(self.selected.uid, cell)
        else:
            self.selected = None

    def on_board_click(self, view, mx, my, mods=0):
        if self.is_player:
            self.player_click(view, mx, my, mods)
            return
        tok, cell = self.pick(view, mx, my)
        if self.pasting:
            if cell is not None:
                self.paste_at(cell)
            return
        if self.tool == "select":
            prop = self.pick_prop(view, mx, my, cell)
            if mods & glfw.MOD_CONTROL and (tok is not None or prop is not None):
                self.open_link_of(tok if tok is not None else prop)
                return
            before = self.snap()
            if tok is not None and mods & glfw.MOD_SHIFT:
                self.sel_prop, self.sel_group = None, []
                cur = self.token_targets() if self.selected is not None else []
                cur = [t for t in cur if t is not tok] if tok in cur else cur + [tok]
                self.tok_group = cur if len(cur) > 1 else []
                self.selected = cur[0] if cur else None
                if len(cur) > 1:
                    self.say(f"{len(cur)} tokens selecionados: clique numa célula pra mover o grupo", 2.5)
            elif tok is not None:
                self.sel_prop, self.sel_group = None, []
                self.tok_group = []
                self.selected = None if tok is self.selected else tok  # clicar de novo desseleciona
            elif (self.selected is not None and cell is not None and not (prop is not None and prop.blocks)
                  and not (self.editing and prop is not None and prop.kind not in ("floor", "image", "ceiling")
                           and not mods & glfw.MOD_ALT)):
                # (editando, clicar num objeto sem parede seleciona o objeto; Alt+clique leva o token até lá)
                targets = self.token_targets()
                if len(targets) > 1:
                    self.move_token_group(targets, cell)
                elif self.scene.move_token(self.selected, cell, hint=self._hit_y if view == "3d" else None):
                    self.say(f"{self.selected.name} -> {cell}", 2.0)
                elif self.selected.ride:
                    self.say("Esse token acompanha um modelo 3D: mova o modelo", 3.0)
                else:
                    self.say("Célula ocupada", 2.0)
            elif not self.editing:
                # modo Jogar: o mapa não se seleciona; só dá pra abrir/fechar portas
                if prop is not None and prop.target:
                    self.use_trigger(prop)
                elif prop is not None and prop.kind == "door":
                    if not self.scene.toggle_door(prop):
                        self.say("Tem alguém no caminho da porta", 2.0)
                else:
                    self.selected = None
            elif prop is not None:
                self.selected = None
                if prop is self._just:
                    pass  # acabou de ser selecionado no clique (início do arraste)
                elif mods & glfw.MOD_SHIFT:
                    cur = self.props_selected()
                    self.select_props([q for q in cur if q is not prop] if prop in cur else cur + [prop])
                elif prop in self.sel_group:
                    self.select_props([prop])
                else:
                    self.sel_prop, self.sel_group = (None if prop is self.sel_prop else prop), []
            else:
                self.selected = self.sel_prop = None
                self.sel_group = []
            self._just = None
            self.commit(before)
        elif self.tool == "token":
            if cell is not None:
                self.place_item(cell, self.token_source)
        elif self.tool == "object":
            if cell is not None:
                self.place_object(cell)
        elif self.tool == "box":
            if cell is not None:
                before = self.snap()
                self.build_at(cell)
                self.commit(before)

    def _paint_at(self, view, mx, my):
        """Construir/Apagar arrastando: aplica uma vez em cada célula nova."""
        st = self._paint
        if self.tool == "brush":
            self._brush_at(view, mx, my)
            return
        if self.tool == "object":
            self._scatter_at(view, mx, my)
            return
        tok, cell = self.pick(view, mx, my)
        if cell is None or cell == st["last"]:
            return
        st["last"] = cell
        if self.tool == "box":
            self.build_at(cell, quiet=st["count"] > 0)
            st["count"] += 1
        else:
            if tok is not None:
                self.scene.remove_token(tok)
            else:
                self.scene.remove_prop_at(cell)

    # ------------------------------------------------------------ callbacks do GLFW
    def _left_down(self, view, mx, my, mods):
        if self._target_wait and not self.is_player:
            self._target_click(view, mx, my)
            return
        if self._attach_wait and not self.is_player:
            self._attach_click(view, mx, my)
            return
        if self.tool == "ruler":
            self.ruler_press(view, mx, my, mods)
            return
        if self.tool == "draw":
            self.draw_press(view, mx, my)
            return
        if (mods & glfw.MOD_CONTROL) and not self.is_player and not self.pasting:
            # Ctrl+clique abre o link do que estiver sob o mouse, em qualquer ferramenta (o mestre também)
            tok, cell = self.pick(view, mx, my)
            prop = self.pick_prop(view, mx, my, cell)
            t = tok if (tok is not None and tok.link) else (prop if (prop is not None and prop.link) else None)
            if t is not None:
                self._lpress = None
                self.open_link_of(t)
                return
        if self.is_player:
            self._lpress = (mx, my, view, mods)
            if self.selected is not None and self.pending_spawn is None:
                tok, _ = self.pick(view, mx, my)
                if tok is self.selected and not self.net.my_lock:   # arrastar o token selecionado gira
                    self._turn = {"view": view, "active": False, "before": None}
            return
        if self.tool == "bucket":
            self.bucket_at(view, mx, my)
            return
        if self.tool == "area":
            _tok, cell = self.pick(view, mx, my)
            if self.poly_on and self.editing and not self.is_player:
                if cell is not None:
                    self.poly_add(cell)
                return
            if cell is not None:
                self._area_drag = {"view": view, "a": cell}
                self.area = (cell[0], cell[1], cell[0], cell[1])
            return
        if self.tool == "terrain":
            self.terrain_start(view, mx, my, mods)
            return
        if self.tool == "object" and self.scatter_on and self.editing and not self.is_player:
            self._paint = {"view": view, "before": self.snap(), "last": None, "count": 0, "seen": set()}
            self._scatter_at(view, mx, my)
            return
        if self.tool in ("erase", "brush") or (self.tool == "box" and self.build_kind != "text"):
            self._paint = {"view": view, "before": self.snap(), "last": None, "count": 0, "seen": set()}
            self._paint_at(view, mx, my)
            return
        self._lpress = (mx, my, view, mods)
        self._just = None
        if self.tool == "select" and self.editing and not self.pasting:
            tok, cell = self.pick(view, mx, my)
            gp = self.ground_point(view, mx, my)
            shift = bool(mods & glfw.MOD_SHIFT)
            prop = self.pick_prop(view, mx, my, cell) if tok is None else None
            if shift and gp is not None:
                # Shift + arrastar: retângulo que ADICIONA à seleção, mesmo começando em cima de objeto/token (casas grandes
                # cobrem tudo o que tem dentro). Sem arrastar, vira o clique normal (Shift+clique soma/tira um).
                self._box = {"view": view, "a": gp, "sa": (mx, my), "cur": (mx, my), "active": False, "add": True}
                return
            soft = prop is not None and prop.kind in ("floor", "image") and prop not in self.props_selected()
            if soft and not shift and gp is not None and self.selected is None:
                # chão e mapa de fundo: arrastar numa área assim faz retângulo (clicar seleciona, depois arrasta pra mover)
                self._box = {"view": view, "a": gp, "sa": (mx, my), "cur": (mx, my), "active": False, "add": shift}
                return
            if prop is not None and not shift and gp is not None and self.selected is None:
                if prop not in self.props_selected():
                    self.select_props([prop])
                    self._just = prop
                items = self.props_selected()
                self._move = {"view": view, "active": False, "before": self.snap(), "items": items,
                              "origins": [q.cell for q in items], "start": (int(math.floor(gp[0])), int(math.floor(gp[1])))}
                return
            if prop is None and tok is None and self.selected is None and gp is not None:
                self._box = {"view": view, "a": gp, "sa": (mx, my), "cur": (mx, my), "active": False, "add": shift}
                return
        if self.tool == "select" and self.selected is not None:
            tok, _ = self.pick(view, mx, my)
            if tok is self.selected:  # arrastar o token selecionado gira ele
                self._turn = {"view": view, "active": False, "before": self.snap()}

    def on_button(self, win, button, action, mods):
        mx, my = glfw.get_cursor_pos(win)
        if self.screen == "start":
            if button == glfw.MOUSE_BUTTON_LEFT:
                if action == glfw.PRESS:
                    self.ui.press(mx, my)
                else:
                    self.ui.release(mx, my)
            return
        if button == glfw.MOUSE_BUTTON_LEFT:
            if action == glfw.PRESS:
                w = self.ui.press(mx, my)
                if self.dialog is not None:
                    return
                if self.numfield is not None and not (w is not None and w["id"].startswith("num:")):
                    self.num_apply()
                if self.hex_focus and not (w is not None and w["id"] == "hex:field"):
                    self.hex_key(win, glfw.KEY_ENTER, 0)
                if w is not None:
                    kind, _, idx = w["id"].partition(":")
                    if kind in ("preset", "char") and idx.isdigit():
                        self._drag_item = (kind, int(idx))
                        self._drag_from = (mx, my)
                elif not self.ui.over_panel(mx, my):
                    view = self.view_at(mx, my)
                    if view:
                        self._left_down(view, mx, my, mods)
            else:
                if self.mods is not None:
                    self.mods.on_release()
                self.ui.release(mx, my)
                if self._drag_item is not None:
                    item, self._drag_item, self.ghost = self._drag_item, None, None
                    if np.hypot(mx - self._drag_from[0], my - self._drag_from[1]) > CLICK_SLOP:
                        view = self.view_at(mx, my)
                        if view:
                            cell = self.pick(view, mx, my)[1]
                            if cell is not None:
                                self.place_item(cell, item)
                elif self._ruler is not None:
                    self.ruler_release(mx, my)
                elif self._pen is not None:
                    self.draw_move(mx, my)
                    self.draw_release()
                elif self._area_drag is not None:
                    self._area_update(self._area_drag["view"], mx, my)
                    self._area_drag = None
                    if self.area is not None:
                        n = self.area_cells()
                        self.say(f"Área {self.area[2] - self.area[0] + 1} x {self.area[3] - self.area[1] + 1}"
                                 f" ({n} células): Enter constrói, Esc cancela", 4.0)
                elif self._terr is not None:
                    self.terrain_end()
                elif self._paint is not None:
                    if self.tool == "object" and self._paint["count"]:
                        self.say(f"{self._paint['count']} objeto(s) espalhado(s)", 1.5)
                    if self.tool == "brush" and self._paint["count"]:
                        self.say(f"{self._paint['count']} objeto(s) pintado(s)", 1.5)
                    self.commit(self._paint["before"])
                    self._paint = None
                elif self._turn is not None and self._turn["active"]:
                    if self.is_player:
                        self.turn_toward(self._turn["view"], mx, my, snap=self._shift_down(), final=True)
                    else:
                        self.commit(self._turn["before"])
                    self._turn = self._lpress = None
                elif self._move is not None and self._move["active"]:
                    self.commit(self._move["before"])
                    self._move = self._lpress = None
                elif self._box is not None and self._box["active"]:
                    self._finish_box(mx, my)
                    self._box = self._lpress = None
                elif self._lpress is not None:
                    px, py, view, pmods = self._lpress
                    self._lpress = None
                    self._turn = None
                    if self.dialog is None and np.hypot(mx - px, my - py) <= CLICK_SLOP:
                        self.on_board_click(view, mx, my, pmods)
                self._turn = self._move = self._box = None
        elif button == glfw.MOUSE_BUTTON_RIGHT:
            if action == glfw.PRESS:
                view = self.view_at(mx, my)
                if view:
                    self._drag = "orbit" if view == "3d" else "pan2d"
                    self._rpress = (mx, my)
                    self._last = (mx, my)
            else:
                if self._rpress is not None and np.hypot(mx - self._rpress[0], my - self._rpress[1]) <= 4.0:
                    self.cancel()
                self._rpress = None
                self._drag = None
        elif button == glfw.MOUSE_BUTTON_MIDDLE:
            if action == glfw.PRESS:
                view = self.view_at(mx, my)
                if view:
                    self._drag = "pan3d" if view == "3d" else "pan2d"
                    self._last = (mx, my)
            else:
                self._drag = None

    def _finish_box(self, mx, my):
        box = self._box
        b = self.ground_point(box["view"], mx, my)
        if b is None:
            return
        found = self.scene.props_in_rect(box["a"][0], box["a"][1], b[0], b[1])
        x0, x1 = sorted((box["a"][0], b[0]))
        z0, z1 = sorted((box["a"][1], b[1]))
        toks = [t for t in self.scene.tokens if x0 <= t.cell[0] + 0.5 <= x1 and z0 <= t.cell[1] + 0.5 <= z1
                and self.scene.token_shown(t)]
        if toks and not found:                                   # só tokens no retângulo: seleciona o grupo
            self.sel_prop, self.sel_group = None, []
            self.tok_group = toks if len(toks) > 1 else []
            self.selected = toks[0]
            self.say(f"{len(toks)} token(s) selecionado(s)", 1.5)
            return
        if box["add"]:
            found = self.props_selected() + [q for q in found if q not in self.props_selected()]
        if found:
            self.select_props(found)
            self.say(f"{len(found)} selecionado(s)", 1.5)
        else:
            self.deselect()

    def _shift_down(self):
        try:
            return glfw.get_key(self.win, glfw.KEY_LEFT_SHIFT) == glfw.PRESS or \
                glfw.get_key(self.win, glfw.KEY_RIGHT_SHIFT) == glfw.PRESS
        except Exception:
            return False

    def on_cursor(self, win, x, y):
        if self.screen == "start":
            return
        if self.mods is not None and self.mods.on_cursor(x, y):
            return
        if self.ui.drag(x, y):
            return
        if not self.ui.over_panel(x, y):
            self._share_cursor(self.view_at(x, y), x, y)
        if self._ruler is not None:
            self.ruler_move(x, y)
        if self._pen is not None:
            self.draw_move(x, y)
        if self._paint is not None:
            self._paint_at(self._paint["view"], x, y)
        if self._area_drag is not None:
            self._area_update(self._area_drag["view"], x, y)
        if self._lpress is not None and self._move is not None:
            m = self._move
            if not m["active"] and np.hypot(x - self._lpress[0], y - self._lpress[1]) > CLICK_SLOP:
                m["active"] = True
            gp = self.ground_point(m["view"], x, y) if m["active"] else None
            if gp is not None:
                dx = int(math.floor(gp[0])) - m["start"][0]
                dz = int(math.floor(gp[1])) - m["start"][1]
                self.scene.move_group(m["items"], m["origins"], dx, dz)
        if self._lpress is not None and self._box is not None:
            bx = self._box
            bx["cur"] = (x, y)
            if not bx["active"] and np.hypot(x - bx["sa"][0], y - bx["sa"][1]) > CLICK_SLOP:
                bx["active"] = True
        if self._turn is not None and self._lpress is not None:
            px, py = self._lpress[0], self._lpress[1]
            if not self._turn["active"] and np.hypot(x - px, y - py) > CLICK_SLOP:
                self._turn["active"] = True
            if self._turn["active"]:
                self.turn_toward(self._turn["view"], x, y, snap=self._shift_down())
        if self._drag_item is not None:
            far = np.hypot(x - self._drag_from[0], y - self._drag_from[1]) > CLICK_SLOP
            kind, i = self._drag_item
            if not far:
                self.ghost = None
            elif kind == "preset":
                self.ghost = PRESETS[i][1]
            elif 0 <= i < len(self.characters.items):
                self.ghost = self.characters.items[i].preview or (0.5, 0.5, 0.55)
        dx, dy = x - self._last[0], y - self._last[1]
        self._last = (x, y)
        if self._drag == "orbit":
            self.camera.orbit(dx, dy)
        elif self._drag == "pan3d":
            k = self.camera.distance * 0.0016
            self.camera.pan(-dx * k, dy * k)
        elif self._drag == "pan2d":
            self.cam2d.pan(dx, dy)

    def on_scroll(self, win, dx, dy):
        mx, my = glfw.get_cursor_pos(win)
        if self.screen == "start":
            if self.start.page == "open":
                self.start.scroll_by(-int(np.sign(dy)))
            return
        if self.mods is not None and self.mods.on_scroll(dy, bool(glfw.get_key(win, glfw.KEY_LEFT_CONTROL) or glfw.get_key(win, glfw.KEY_RIGHT_CONTROL))):
            return
        if self.dialog is not None:
            return
        r = self.drawer_rect
        if r is not None and not self.ui_hidden and r[0] <= mx <= r[0] + r[2] and r[1] <= my <= r[1] + r[3]:
            if self.drawer in ("chars", "objs"):
                self.lib_scroll -= int(np.sign(dy))
            else:
                self.left_scroll = int(min(max(self.left_scroll - dy * 48, 0), self.left_max_scroll))
            return
        if not self.ui_hidden and self.ui.over_panel(mx, my):
            return                                       # sobre a barra/cartões: não mexe na câmera
        view = self.view_at(mx, my)
        ext = self.scene.extent()
        if view == "3d":
            self.camera.fit_limits(0.5 * math.hypot(ext[2] - ext[0], ext[3] - ext[1]))
            self.camera.zoom(dy)
        elif view == "2d":
            ww, wh = self.win_size()
            rx, ry, rw, rh = self.view_rects(ww, wh)["2d"]
            self.cam2d.fit_limits(ext, rw, rh)
            self.cam2d.zoom(dy, mx - rx, my - ry, rw, rh)

    def on_char(self, win, codepoint):
        if self.screen == "start":
            self.start.on_char(chr(codepoint))
            return
        if self.mods is not None and self.mods.on_char(chr(codepoint)):
            return
        if self.hex_focus and self.dialog is None:
            self.hex_input(chr(codepoint))
            return
        if self.chat_open and self.dialog is None:
            ch = chr(codepoint)
            if ch.isprintable() and len(self.chat_text) < 300:
                self.chat_text += ch
            return
        if self.numfield is not None:
            self.num_char(chr(codepoint))
            return
        if self.dialog is not None:
            ch = chr(codepoint)
            limit = TEXT_LIMITS.get(self.dialog["mode"], 32)
            if self.dialog["mode"] == "color":
                ch = colorpick.clean_hex_char(ch)
            if ch and ch.isprintable() and len(self.dialog["name"]) < limit:
                self.dialog["name"] += ch
                if self.dialog["mode"] == "color":
                    self.color_text_changed(self.dialog)

    def on_drop(self, win, paths):
        if self.screen == "start":
            return
        if self.mods is not None and self.mods.on_drop(paths):
            return
        if self.chat_open and paths and self.dialog is None:
            self.chat_send_image(paths[0])
            return
        if self.is_player:
            imgs = [p for p in paths if is_image(p) or is_video(p)]
            if imgs:
                if self.dialog is None:
                    self.player_token_dialog()
                self.fill_dialog(imgs)
            return
        if self.dialog is not None and self.dialog["mode"] in ("text", "link"):
            if self.dialog["mode"] == "link" and paths:
                self.dialog["name"] = paths[0][:TEXT_LIMITS["link"]]  # soltar um arquivo vira o link
            return
        if self.editing and paths and models3d.is_model(paths[0]):
            self.import_model_file(paths[0])
            return
        if self.editing and paths and paths[0].lower().endswith((".dd2vtt", ".df2vtt", ".uvtt")):
            self.import_dd2vtt(paths[0])
            return
        jsons = self.expand_json_paths(paths)
        if self.editing and (any(os.path.isdir(p) for p in paths) or len(jsons) > 1):
            self.import_characters_bulk(paths)      # pasta de pack ou vários .json: personagens em lote
            return
        if self.editing and paths and paths[0].lower().endswith(".json"):
            self.import_scene_file(paths[0])
            return
        imgs = [p for p in paths if is_image(p) or is_video(p)]
        if imgs and self.editing and self.tab == "map" and self.dialog is None:
            self.media_async(imgs[0], self.import_map_image)   # com a aba Mapa aberta, imagem solta vira mapa (não personagem)
            return
        if not imgs:
            self.say("Isso não parece uma imagem (png, jpg, webp...)")
            return
        if self.dialog is None:
            if self.selected is not None:
                self.new_layer_dialog()
            else:
                self.new_character_dialog()
        self.fill_dialog(imgs)

    def _start_key(self, win, key, mods, action):
        st = self.start
        if key == glfw.KEY_BACKSPACE:
            st.backspace()
        elif action != glfw.PRESS:
            return
        elif key == glfw.KEY_ESCAPE:
            st.back()
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
            st.confirm(self)
        elif key == glfw.KEY_TAB:
            st.tab()
        elif key == glfw.KEY_UP:
            st.move_sel(-1)
        elif key == glfw.KEY_DOWN:
            st.move_sel(+1)
        elif key == glfw.KEY_V and self._ctrl(mods):
            try:
                clip = glfw.get_clipboard_string(win) or b""
                clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
            except Exception:
                clip = ""
            st.paste(clip)

    def _ctrl(self, mods):
        return bool(mods & glfw.MOD_CONTROL)

    def _nudge_block_reason(self):
        """Por que Alt/Ctrl + seta não moveria nada agora (frase pra mostrar na tela), ou None se vai mover."""
        if self.screen == "start":
            return "estou na tela inicial, entre numa sala"
        act = self.mods.active() if self.mods is not None else None
        if act is not None:
            return f"o mod '{getattr(act[0], 'id', '?')}' está com o teclado (feche o painel dele)"
        if self.dialog is not None or self.hex_focus or self.chat_open or self.numfield is not None:
            return "tem uma janela/campo de texto aberto (aperte Esc)"
        if self.is_player:
            return "só o mestre move objetos"
        if self.sel_prop is None and not self.sel_group:
            return None if self.selected is not None else "nada selecionado (clique num objeto ou token)"
        if not self.editing:
            return "não está no modo editar"
        return None

    def on_key(self, win, key, sc, action, mods):
        if action == glfw.RELEASE:
            return
        if action == glfw.PRESS and mods & (glfw.MOD_ALT | glfw.MOD_CONTROL) and key in (
                glfw.KEY_LEFT, glfw.KEY_RIGHT, glfw.KEY_UP, glfw.KEY_DOWN, glfw.KEY_PAGE_UP, glfw.KEY_PAGE_DOWN):
            why = self._nudge_block_reason()
            if why:
                self.say(f"Mover com teclado: {why}", 4.0)
        if self.screen == "start":
            self._start_key(win, key, mods, action)
            return
        if self.mods is not None and self.mods.active() is not None:
            if action in (glfw.PRESS, glfw.REPEAT):
                self.mods.on_key(key, mods, win)
            return
        if self.dialog is not None:  # janela aberta: só edição de texto
            if key == glfw.KEY_ESCAPE and action == glfw.PRESS:
                self.dialog_cancel()
            elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER) and action == glfw.PRESS:
                self.dialog_confirm()
            elif key == glfw.KEY_BACKSPACE:
                self.dialog["name"] = self.dialog["name"][:-1]
                if self.dialog["mode"] == "color":
                    self.color_text_changed(self.dialog)
            elif key == glfw.KEY_V and self._ctrl(mods):  # colar (útil pro link)
                try:
                    clip = (glfw.get_clipboard_string(win) or b"")
                    clip = clip.decode("utf-8", "ignore") if isinstance(clip, bytes) else str(clip)
                except Exception:
                    clip = ""
                clip = clip.replace("\r", " ").replace("\n", " ").replace("\t", " ")
                limit = TEXT_LIMITS.get(self.dialog["mode"], 32)
                if self.dialog["mode"] == "color":
                    clip = "".join(colorpick.clean_hex_char(c) for c in clip.strip())
                    self.dialog["name"] = clip[:limit]
                    self.color_text_changed(self.dialog)
                else:
                    self.dialog["name"] = (self.dialog["name"] + clip)[:limit]
            return

        if self.hex_focus:                      # digitando no campo hex do painel: nenhuma tecla vira atalho
            if action in (glfw.PRESS, glfw.REPEAT):
                self.hex_key(win, key, mods)
            return
        if self.chat_open:
            self.chat_key(win, key, mods)
            return
        if key == glfw.KEY_BACKSPACE and action == glfw.PRESS and self.tool == "area" and self.poly \
                and self.editing and not self.is_player:
            self.poly_undo()
            return
        if key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER) and action == glfw.PRESS and self.numfield is None:
            if self.tool == "area" and self.poly_on and self.poly and self.editing and not self.is_player:
                self.build_poly()
                return
            if self.tool == "area" and self.area is not None and self.editing and not self.is_player:
                self.build_area()
                return
            self.toggle_chat()
            return
        if action == glfw.PRESS and key == glfw.KEY_F3:
            self.toggle_fps()
            return
        if action == glfw.PRESS and key == glfw.KEY_F4:
            self.toggle_msgs()
            return
        if action == glfw.PRESS and key == glfw.KEY_F11:
            self.toggle_fullscreen()
            return
        if self.is_player and action == glfw.PRESS and key in (glfw.KEY_C, glfw.KEY_F1):
            self.toggle_fly() if key == glfw.KEY_C else self.toggle_ui()
            return
        if self.is_player and action == glfw.PRESS and key == glfw.KEY_R:
            self.player_rotate(-math.pi / 4 if mods & glfw.MOD_SHIFT else math.pi / 4)
            return
        if self.is_player and action == glfw.PRESS and key in (glfw.KEY_Q, glfw.KEY_E) and not self.flying:
            self.player_cycle_layers(-1 if key == glfw.KEY_Q else 1)
            return
        if self.is_player and action == glfw.PRESS and key not in (glfw.KEY_TAB, glfw.KEY_ESCAPE):
            return  # jogador: troca de vista, gira com R e solta a seleção
        if self.is_player and action != glfw.PRESS:
            return
        if self.numfield is not None:  # digitando um número: só edição
            if key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER, glfw.KEY_TAB):
                self.num_apply()
            elif key == glfw.KEY_ESCAPE:
                self.numfield = None
            elif key == glfw.KEY_BACKSPACE:
                self.num_backspace()
            return

        # desfazer/refazer repetem enquanto segura a tecla
        if self._ctrl(mods) and key == glfw.KEY_Z:
            if mods & glfw.MOD_SHIFT:
                self.redo()
            else:
                self.undo()
            return
        if self._ctrl(mods) and key == glfw.KEY_Y:
            self.redo()
            return

        step = 2.0 if mods & glfw.MOD_SHIFT else 0.5
        if key == glfw.KEY_LEFT_BRACKET:
            self.scene.hour = (self.scene.hour - step) % 24
        elif key == glfw.KEY_RIGHT_BRACKET:
            self.scene.hour = (self.scene.hour + step) % 24
        if self.selected is not None and not self._ctrl(mods) and key in (glfw.KEY_PAGE_UP, glfw.KEY_PAGE_DOWN):
            self.nudge_token_scale((0.1 if key == glfw.KEY_PAGE_UP else -0.1) * (5 if mods & glfw.MOD_SHIFT else 1))  # tamanho do token (repete)
            return
        # mover o objeto selecionado com Alt + setas / PgUp / PgDn (repete ao segurar)
        tok_mode = self.sel_prop is None and not self.sel_group and self.selected is not None
        if (((self.sel_prop is not None or self.sel_group) and self.editing) or tok_mode) \
                and mods & (glfw.MOD_ALT | glfw.MOD_CONTROL) and not self.is_player and action != glfw.RELEASE:
            n = 5 if mods & glfw.MOD_SHIFT else 1
            moves = {glfw.KEY_RIGHT: (n, 0, 0), glfw.KEY_LEFT: (-n, 0, 0), glfw.KEY_UP: (0, n, 0),
                     glfw.KEY_DOWN: (0, -n, 0), glfw.KEY_PAGE_UP: (0, 0, 0.25 * n), glfw.KEY_PAGE_DOWN: (0, 0, -0.25 * n)}
            if key in moves:
                self.nudge_selected(*moves[key])
                return
        # redimensionar o objeto selecionado (repete ao segurar)
        if self.sel_prop is not None and not self._ctrl(mods):
            k = 0.5 if mods & glfw.MOD_SHIFT else 0.25
            sizes = {
                glfw.KEY_RIGHT: (k, 0, 0), glfw.KEY_LEFT: (-k, 0, 0),
                glfw.KEY_UP: (0, 0, k), glfw.KEY_DOWN: (0, 0, -k),
                glfw.KEY_PAGE_UP: (0, 0.1 * (5 if mods & glfw.MOD_SHIFT else 1), 0),
                glfw.KEY_PAGE_DOWN: (0, -0.1 * (5 if mods & glfw.MOD_SHIFT else 1), 0),
            }
            if key in sizes:
                self.resize_selected(*sizes[key])
                return
        if action != glfw.PRESS:
            return
        if self._ctrl(mods):
            if key == glfw.KEY_D:
                self.duplicate_selected()
            elif key == glfw.KEY_C and self.editing:
                self.copy_selected()
            elif key == glfw.KEY_V and self.editing:
                self.start_paste()
            elif key == glfw.KEY_A and self.editing:
                self.select_props([q for q in self.scene.props if self.scene.is_pickable(q)])
            return
        if key == glfw.KEY_ESCAPE:
            self.cancel()
        elif key == glfw.KEY_TAB:
            self.cycle_view()
        elif key == glfw.KEY_M:
            self.toggle_mode()
        elif key == glfw.KEY_H:
            self.toggle_hidden()
        elif key == glfw.KEY_V:
            self.set_tool("select")
        elif key == glfw.KEY_T:
            self.set_tool("token")
        elif key == glfw.KEY_B:
            self.set_tool("box")
        elif key == glfw.KEY_X:
            self.set_tool("erase")
        elif key == glfw.KEY_P:
            self.set_tool("brush")
        elif key == glfw.KEY_G:
            self.set_tool("bucket")
        elif key == glfw.KEY_K:
            self.set_tool("area")
        elif key == glfw.KEY_N:
            self.set_tool("terrain")
        elif key == glfw.KEY_U:
            self.set_tool("ruler")
        elif key == glfw.KEY_L:
            self.set_tool("draw")
        elif glfw.KEY_1 <= key <= glfw.KEY_9 and key - glfw.KEY_1 < len(WEATHERS):
            self.set_weather(WEATHERS[key - glfw.KEY_1][0])
        elif key == glfw.KEY_0 and len(WEATHERS) >= 10:
            self.set_weather(WEATHERS[9][0])
        elif key == glfw.KEY_R and self.pasting and self.clipboard:
            self.rotate_clipboard()
        elif key == glfw.KEY_R and self.tool == "box" and self.editing and self.sel_prop is None \
                and self.selected is None:
            self.rotate_build(-45.0 if mods & glfw.MOD_SHIFT else 45.0)
        elif key == glfw.KEY_I:
            self.eyedrop()
        elif key == glfw.KEY_R:
            self.rotate_selected(-math.pi / 4 if mods & glfw.MOD_SHIFT else math.pi / 4)
        elif key == glfw.KEY_F:
            self.flip_selected()
        elif key == glfw.KEY_O:
            self.toggle_prop_state()
        elif key == glfw.KEY_Q and not self.flying:
            self.cycle_layers(-1)
        elif key == glfw.KEY_E and not self.flying:
            self.cycle_layers(+1)
        elif key == glfw.KEY_C:
            self.toggle_fly()
        elif key == glfw.KEY_F1:
            self.toggle_ui()
        elif key == glfw.KEY_SPACE:
            self.toggle_auto()
        elif key == glfw.KEY_DELETE:
            if self.tool == "area" and self.area is not None and not self.is_player:
                self.erase_area()
            else:
                self.remove_selected()
        elif key == glfw.KEY_F5:
            self.save_room()
        elif key == glfw.KEY_F9:
            self.reload_room()

    @host_only
    def reload_room(self):
        """F9: volta ao último salvo (dá pra desfazer com Ctrl+Z)."""
        if self.room is None or not os.path.exists(self.room.scene_path):
            self.say("Não tem versão salva dessa sala ainda (F5 salva)")
            return
        before = self.snap()
        self.scene.restore(self.store.load_scene(self.room).snapshot())
        self.selected = self.sel_prop = None
        self.commit(before)
        self.say("Voltou ao último salvo (Ctrl+Z desfaz)")

    # ------------------------------------------------------------ loop
    def poll_movement(self, dt, rects):
        if self.dialog is not None or self.chat_open:
            return
        if glfw.get_key(self.win, glfw.KEY_LEFT_CONTROL) == glfw.PRESS or \
                glfw.get_key(self.win, glfw.KEY_RIGHT_CONTROL) == glfw.PRESS:
            return  # Ctrl+D, Ctrl+Z... não mexem a câmera
        f = r = 0.0
        for key, df, dr in ((glfw.KEY_W, 1, 0), (glfw.KEY_S, -1, 0), (glfw.KEY_D, 0, 1), (glfw.KEY_A, 0, -1)):
            if glfw.get_key(self.win, key) == glfw.PRESS:
                f += df
                r += dr
        if self.camera.fly and "3d" in rects:
            up = 0.0
            if glfw.get_key(self.win, glfw.KEY_E) == glfw.PRESS:
                up += 1.0
            if glfw.get_key(self.win, glfw.KEY_Q) == glfw.PRESS:
                up -= 1.0
            if f or r or up:
                boost = 3.0 if (glfw.get_key(self.win, glfw.KEY_LEFT_SHIFT) == glfw.PRESS) else 1.0
                sp = 8.0 * boost * dt
                self.camera.fly_move(r * sp, f * sp, up * sp)
            if "2d" not in rects:
                return
        if not (f or r):
            return
        if "3d" in rects and not self.camera.fly:
            sp = self.camera.distance * 0.9 * dt
            self.camera.pan(r * sp, f * sp)
        if "2d" in rects:
            sp = 560.0 / self.cam2d.ppc * dt
            self.cam2d.cx += r * sp
            self.cam2d.cz -= f * sp

    def poll_picker(self):
        res = self.picker.poll()
        if res is None:
            return
        tag, paths = res
        if tag and tag[0] == "map" and paths and self.screen == "room":
            if tag[1] == "image":
                self.import_map_image(paths[0])
            elif tag[1] == "json":
                self.import_scene_file(paths[0])
            elif tag[1] in ("model", "alive"):
                self.import_model_file(paths[0], alive=tag[1] == "alive")
            elif tag[1] == "dd2vtt":
                self.import_dd2vtt(paths[0])
            elif tag[1] == "export":
                self.export_scene_file(paths[0])
            return
        if tag and tag[0] == "tex" and paths and self.screen == "room":
            self.import_texture_file(paths[0])
            return
        if tag and tag[0] == "lib" and paths and self.screen == "room":
            self.import_model_file(paths[0], to_library=True, alive=tag[1] == "alive")
            return
        if tag and tag[0] == "char" and paths:
            if tag[1] == "import":
                if len(paths) > 1:
                    self.import_characters_bulk(paths)
                else:
                    self.import_character_file(paths[0])
            elif tag[1] == "export":
                self.export_character_file(paths[0])
            return
        if tag and tag[0] == "mod" and paths and self.mods is not None:
            self.mods.picked(tag[1], paths[0])
            return
        if tag and tag[0] == "chat" and paths and getattr(self.net, "chat", None) is not None:
            self.chat_send_image(paths[0])
            return
        if tag and tag[0] == "dialog" and self.dialog is not None and paths:
            slot = tag[1]
            def put(path, orig=paths[0], slot=slot):
                d = self.dialog
                if d is None:
                    return
                d[slot] = normalize_path(path)
                if slot == "front" and d["mode"] == "character" and not d["name"].strip():
                    d["name"] = pretty_name(orig)
            self.media_async(paths[0], put)

    def draw_labels_2d(self, rects):
        """Nomes embaixo dos minis e textos do mapa no tabuleiro 2D."""
        if "2d" not in rects:
            return
        rx, ry, rw, rh = rects["2d"]
        ui = self.ui
        for tok in self.scene.tokens:
            sx, sy = self.cam2d.world_to_screen(tok.pos[0], tok.pos[1] + 0.58, rw, rh)
            tw = ui.text_width(tok.name)
            x, y = rx + sx - tw / 2, ry + sy
            if x < rx or x + tw > rx + rw or y < ry or y + ui.line_h > ry + rh:
                continue
            ui.rect(x - 4, y - 1, tw + 8, ui.line_h + 2, (0.03, 0.035, 0.05, 0.78))
            ui.text(x, y, tok.name, (0.93, 0.94, 0.97, 1.0))
        for p in self.scene.props:
            if self.board2d.texts is not None:          # com o cache ligado, o próprio tabuleiro desenha o texto (com a fonte)
                break
            if p.kind != "text" or not p.text.strip() or not self.scene.is_visible(p):
                continue
            cx, cz = p.center()
            sx, sy = self.cam2d.world_to_screen(cx, cz, rw, rh)
            label = ui.fit_text(p.text, 260)
            tw = ui.text_width(label)
            x, y = rx + sx - tw / 2, ry + sy - ui.line_h / 2
            if x < rx or x + tw > rx + rw or y < ry or y + ui.line_h > ry + rh:
                continue
            ui.rect(x - 5, y - 2, tw + 10, ui.line_h + 4, (0.03, 0.035, 0.05, 0.62))
            ui.text(x, y, label, (*p.color, 1.0))

    def run(self):
        last = time.time()
        while not glfw.window_should_close(self.win):
            glfw.poll_events()
            if self.single is not None and self.single.poll():     # outro Tifão tentou abrir: mostra esta janela
                try:
                    glfw.restore_window(self.win)
                    glfw.focus_window(self.win)
                except glfw.GLFWError:
                    pass
            now = time.time()
            raw_dt = now - last
            dt = min(raw_dt, 0.1)
            last = now
            if raw_dt > 0:
                self.fps = 1.0 / raw_dt if self.fps == 0.0 else self.fps * 0.9 + (1.0 / raw_dt) * 0.1

            fw, fh = glfw.get_framebuffer_size(self.win)
            ww, wh = glfw.get_window_size(self.win)
            if fw == 0 or fh == 0 or ww == 0 or wh == 0:
                continue
            if self.status and now > self._status_until:
                self.status = ""
            self.net_update(dt)
            if self.screen == "start":
                mx, my = glfw.get_cursor_pos(self.win)
                self.draw_frame(fw, fh, ww, wh, mx, my, dt)
                glfw.swap_buffers(self.win)
                continue
            rects = self.view_rects(ww, wh)
            if self.room is not None and now > self._autosave_at:
                self._autosave_at = now + AUTOSAVE_SECS
                if self.scene.snapshot() != self._saved_snapshot:
                    self.save_room(quiet=True)

            self.poll_picker()
            self.poll_video()
            self.poll_terrain(dt)
            self.poll_movement(dt, rects)
            if self.auto_time:
                self.scene.hour = (self.scene.hour + dt * 0.25) % 24
            self.scene.update(dt)

            r = self.renderer
            for name in WEATHER_FX:
                cur = getattr(r, name)
                target = self.intensity if self.weather == name else 0.0
                setattr(r, name, cur + (target - cur) * min(1.0, dt * 2.0))

            mx, my = glfw.get_cursor_pos(self.win)
            self.draw_frame(fw, fh, ww, wh, mx, my, dt)
            glfw.swap_buffers(self.win)
        if self.screen == "room":
            self.save_room(quiet=True)
        self.stop_net()
        glfw.terminate()

    def _draw_start(self, fw, fh, ww, wh, mx, my, dt):
        """Tela inicial: a taverna de exemplo girando devagar ao fundo, escurecida, com o menu por cima."""
        self.ctx.viewport = (0, 0, fw, fh)
        self.ctx.clear(0.04, 0.04, 0.055, 1.0)
        cam = self.menu_cam
        cam.yaw += dt * 0.07
        cam.aspect = ww / max(wh, 1)
        self.renderer.render(self.menu_scene, cam, environment(self.menu_scene.hour), None, None, dt,
                             rect=(0, 0, fw, fh))
        self.ctx.viewport = (0, 0, fw, fh)
        self.ui.begin(ww, wh, (mx, my))
        self.start.draw(self.ui, self, ww, wh)
        self.ui.end()

    def edit_marks(self):
        """Contornos extras no tabuleiro: grupo selecionado, prévia da colagem, o que o retângulo vai pegar."""
        marks = [(q.rect(), (0.3, 1.0, 0.45)) for q in self.sel_group]
        if self.selected is not None:
            for t in self.token_targets()[1:] if len(self.token_targets()) > 1 else []:
                marks.append(((t.cell[0], t.cell[1], t.cell[0] + 1, t.cell[1] + 1), (0.3, 1.0, 0.45)))
        if self.pasting and self.clipboard and self.hover is not None:
            for q, ok in self.scene.paste_spots(self.clipboard, self.hover):
                marks.append((q.rect(), (0.3, 1.0, 0.45) if ok else (1.0, 0.35, 0.3)))
        sp = self.sel_prop
        if sp is not None and sp.target and self.editing and not self.is_player:
            tx, tz = (int(v) for v in sp.target.split(","))
            marks.append(((tx, tz, tx + 1, tz + 1), (1.0, 0.55, 0.9)))
        if self.poly and self.tool == "area":
            pts = list(self.poly)
            show = pts + ([self.hover] if self.hover is not None and self.hover != pts[-1] else [])
            line = self.poly_outline(show, close=False)
            if self.poly_open:
                line = self.widen_cells(line, self.poly_w)
            for c in line[:AREA_MAX]:
                marks.append(((c[0], c[1], c[0] + 1, c[1] + 1), (0.35, 0.8, 1.0)))
            for c in pts:
                marks.append(((c[0], c[1], c[0] + 1, c[1] + 1), (1.0, 0.9, 0.35)))
        if self.area is not None:
            x0, z0, x1, z1 = self.area
            marks.append(((x0, z0, x1 + 1, z1 + 1), (0.35, 0.8, 1.0)))
            if self.area_hollow:
                for c in self._area_list():
                    marks.append(((c[0], c[1], c[0] + 1, c[1] + 1), (0.35, 0.8, 1.0)))
        if self.editing and not self.is_player and self.hover is not None and self._paint is None:
            if self.tool == "box":
                pv = self._build_preview(self.hover)
                if pv is not None:
                    marks.append((pv[0], (0.3, 1.0, 0.45) if pv[1] else (1.0, 0.35, 0.3)))
            elif self.tool == "erase":
                q = self.scene.prop_at(self.hover)
                if q is not None:
                    marks.append((q.rect(), (1.0, 0.35, 0.3)))
        bx = self._box
        if bx is not None and bx["active"]:
            gp = self.ground_point(bx["view"], *bx["cur"])
            if gp is not None:
                for q in self.scene.props_in_rect(bx["a"][0], bx["a"][1], gp[0], gp[1]):
                    marks.append((q.rect(), (1.0, 0.9, 0.35)))
        return marks

    def draw_frame(self, fw, fh, ww, wh, mx, my, dt):
        """Desenha tudo: vistas 3D/2D nos seus retângulos e a interface por cima.
        fw/fh = pixels do framebuffer; ww/wh = tamanho da janela (unidades do mouse)."""
        if self.screen == "start":
            self._draw_start(fw, fh, ww, wh, mx, my, dt)
            return
        rects = self.view_rects(ww, wh)
        r = self.renderer
        self.scene.sig_cache = self.scene.signature()      # uma vez por quadro (3D e 2D usam a mesma)
        self.scene.begin_frame()
        self.scene.fx_prims = self.build_fx_prims()
        view = self.view_at(mx, my)
        self.hover = None
        if view is not None and self.ui.pressed is None:
            self.hover = self.pick(view, mx, my)[1]

        sx, sy = fw / ww, fh / wh

        def fbrect(rc):
            x, y, w, h = rc
            return (round(x * sx), round(fh - (y + h) * sy), round(w * sx), round(h * sy))

        marks = self.edit_marks()
        self.ctx.viewport = (0, 0, fw, fh)
        self.ctx.clear(0.04, 0.04, 0.055, 1.0)
        if "3d" in rects:
            rc = rects["3d"]
            self.camera.aspect = rc[2] / max(rc[3], 1)
            r.tick(dt)
            fx = {name: getattr(r, name) for name in WEATHER_FX}
            env = apply_weather(environment(self.scene.hour), flash=r.flash, **fx)
            r.editing = bool(self.editing and not self.is_player)
            if self.render_scale < 0.99:
                r.render_scaled(self.render_scale, fbrect(rc), self.scene, self.camera, env, self.hover, self.selected,
                                dt, sel_prop=self.sel_prop, marks=marks)
            else:
                r.render(self.scene, self.camera, env, self.hover, self.selected, dt, rect=fbrect(rc),
                         sel_prop=self.sel_prop, marks=marks)
        self._pip_rc = None
        if self.pip is not None and "3d" in rects:
            rc = rects["3d"]
            pw, ph = self.PIP_W, self.PIP_H
            self._pip_rc = (rc[0] + rc[2] - pw - 14, rc[1] + 144, pw, ph)            # canto de cima, à direita (px da janela)
            self._pip_n += 1
            r.editing = False
            r.render_pip(fbrect(self._pip_rc), self._pip_camera(), self.scene, env,
                         refresh=(self._pip_n % 6 == 1))                            # ~10 quadros/s: não pesa
            r.editing = bool(self.editing and not self.is_player)
        if "2d" in rects:
            rc = rects["2d"]
            self.board2d.show_terrain = self.show_terrain_2d
            self.board2d.render(fbrect(rc), (rc[2], rc[3]), self.cam2d, self.scene, self.hover, self.selected,
                                sel_prop=self.sel_prop, outline_marks=marks, show_ceilings=self.editing)

        self.scene.end_frame()      # a interface pode mexer na cena (cliques): daqui pra baixo sem cache
        # interface por cima (os nomes dos minis entram antes dos painéis, que ficam por cima)
        self.ctx.viewport = (0, 0, fw, fh)
        self.ui.begin(ww, wh, (mx, my))
        self.draw_labels_2d(rects)
        if self._box is not None and self._box["active"]:
            (x0, y0), (x1, y1) = self._box["sa"], self._box["cur"]
            x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
            col = (0.3, 1.0, 0.45)
            self.ui.rect(x0, y0, x1 - x0, y1 - y0, (*col, 0.12))
            for rx, ry, rw_, rh_ in ((x0, y0, x1 - x0, 2), (x0, y1 - 2, x1 - x0, 2),
                                     (x0, y0, 2, y1 - y0), (x1 - 2, y0, 2, y1 - y0)):
                self.ui.rect(rx, ry, rw_, rh_, (*col, 0.9))
        if self._pip_rc is not None:
            px, py, pw, ph = self._pip_rc
            bc = (0.1, 0.11, 0.16, 0.95)                 # só a barra de cima e a moldura: a imagem do 3D fica à vista
            self.ui.rect(px - 2, py - 24, pw + 4, 24, bc)
            self.ui.rect(px - 2, py, 2, ph + 2, bc)
            self.ui.rect(px + pw, py, 2, ph + 2, bc)
            self.ui.rect(px - 2, py + ph, pw + 4, 2, bc)
            self.ui.text(px + 4, py - 21, self.ui.fit_text(f"AO VIVO  {self.pip['name']}", pw - 90), (0.95, 0.95, 1.0, 1.0))
            self.ui.button("pip:x", px + pw - 76, py - 22, 74, 20, "Fechar", center=True, on_click=self.close_pip)
        if not self.ui_hidden:
            draw_panels(self.ui, self, ww, wh)
        elif self.dialog is None:
            draw_clean_button(self.ui, self, ww, wh)
        if self.dialog is None:
            draw_chat(self.ui, self, ww, wh)
        draw_video_progress(self.ui, self, ww, wh)
        self.scene.sig_cache = None
        if self.show_fps:
            txt = f"{self.fps:.0f} FPS  |  imagens {self.images.bytes / 1048576:.0f} MB  |  limite {images.side_limit}px"
            tw = self.ui.text_width(txt) if hasattr(self.ui, "text_width") else 70
            self.ui.rect(ww - tw - 22, 6, tw + 14, self.ui.line_h + 6, (0.03, 0.035, 0.05, 0.7))
            self.ui.text(ww - tw - 15, 9, txt, (0.6, 1.0, 0.7, 1.0))
        self.ui.end()


if __name__ == "__main__":
    guard = None
    if not single.wanted_multi():
        guard = single.acquire()
        if guard is None:                       # já tem um Tifão aberto: traz ele pra frente e sai
            single.wake_existing()
            sys.exit(0)
    app = App()
    app.single = guard
    app.run()
