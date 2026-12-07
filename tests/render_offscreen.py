"""Renderiza frames sem janela (EGL) usando o mesmo App.draw_frame da janela real, e salva PNGs."""
import math
import os
import sys
import tempfile

import moderngl
import numpy as np
from PIL import Image

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

import main as appmod  # noqa: E402
from vtt.board2d import Board2D, Camera2D  # noqa: E402
from vtt.camera import OrbitCamera  # noqa: E402
from vtt.characters import CharacterLibrary  # noqa: E402
from vtt.images import ImageCache  # noqa: E402
from vtt.renderer import Renderer  # noqa: E402
from vtt.scene import Scene  # noqa: E402
from vtt.ui import UI  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "."
W, H = 1366, 768

try:
    ctx = moderngl.create_standalone_context(backend="egl", require=330)
except Exception as e:
    print("sem contexto EGL:", e)
    ctx = moderngl.create_standalone_context(require=330)
print("GL:", ctx.info["GL_RENDERER"], "|", ctx.info["GL_VERSION"])
fbo = ctx.framebuffer(ctx.renderbuffer((W, H)), ctx.depth_renderbuffer((W, H)))
fbo.use()

images = ImageCache(ctx)
app = object.__new__(appmod.App)
app.ctx = ctx
app.images = images
app.renderer = Renderer(ctx, images)
app.board2d = Board2D(ctx, images)
app.ui = UI(ctx, 1.0, images)
app.camera = OrbitCamera()
app.cam2d = Camera2D()
app.scene = Scene.demo()
app.characters = CharacterLibrary(os.path.join(tempfile.mkdtemp(), "c.json"), seed=True)
app.tool, app.tab, app.token_source = "select", "tokens", ("preset", 0)
app.view_mode, app.weather, app.intensity = "3d", "clear", 0.8
app.selected, app.ghost, app.status, app.lib_scroll, app.dialog = None, None, "", 0, None
app.auto_time = False
app.build_kind, app.sel_prop = "box", None
app.history, app.redo_stack, app._coalesce = [], [], (None, 0.0)
app.win_size = lambda: (W, H)

# faces diferentes pra dar pra ver qual está sendo usada em cada vista
aventureira = app.scene.tokens[0]
aventureira.layers[0].back = "tokens/mago.webp"
aventureira.layers[0].mini = "tokens/mago_arcano.webp"
app.cam2d.cx, app.cam2d.cz = 0.5, 0.0


def shot(name, mouse=(-1, -1)):
    app.draw_frame(W, H, W, H, mouse[0], mouse[1], 0.5)
    img = Image.frombytes("RGB", (W, H), fbo.read(components=3)).transpose(Image.FLIP_TOP_BOTTOM)
    img.save(os.path.join(out, f"frame_{name}.png"))
    a = np.asarray(img)
    print(f"{name:14s} média RGB {a.reshape(-1, 3).mean(0).round(1)}")




def fx(**kw):
    """Liga só os climas dados (0..1) e zera o resto."""
    from vtt.environment import WEATHER_FX
    for n in WEATHER_FX:
        setattr(app.renderer, n, kw.get(n, 0.0))


# 1) 3D de dia, token selecionado (seta de direção)
app.selected = aventureira
shot("3d_frente")
app.camera.yaw += math.pi
shot("3d_costas")
app.camera.yaw -= math.pi

# 2) noite com luzes (tochas), porta e sombras
app.scene.hour = 22.0
app.selected = None
shot("noite_luzes")

# 3) objeto selecionado (parede) + dividido
app.sel_prop = app.scene.props[-9]
app.view_mode = "split"
shot("dividido_noite", mouse=(900, 400))
app.sel_prop = None

# 4) 2D com luzes e portas
app.view_mode = "2d"
shot("2d")
app.view_mode = "3d"

# 5) climas
app.scene.hour = 15.0
fx(storm=1.0)
app.renderer.flash = 0.9
shot("clima_tempestade")
app.renderer.flash = 0.0
fx(sand=0.9)
shot("clima_areia")
fx(ash=0.9)
app.scene.hour = 20.0
shot("clima_cinzas")
fx(fireflies=1.0)
app.scene.hour = 23.0
shot("clima_vagalumes")
fx(aurora=1.0)
app.camera.pitch = 0.35
shot("clima_aurora")
app.camera.pitch = math.radians(42)
fx()
app.scene.hour = 15.0

# 6) painéis: token selecionado com camadas; objeto selecionado com sliders
app.selected = aventureira
app.weather = "storm"
shot("painel_token", mouse=(80, 330))
app.selected = None
app.sel_prop = app.scene.props[-9]
shot("painel_objeto")
app.sel_prop = app.scene.props[-3]
app.tab = "map"
shot("painel_luz")

# 7) janelas
app.sel_prop, app.tab = None, "tokens"
app.selected = aventureira
app.dialog = {"mode": "character", "name": "Minha heroina", "front": "tokens/aventureira.webp",
              "back": "tokens/mago.webp", "mini": ""}
shot("janela_novo")
app.dialog = {"mode": "link", "name": "https://www.nexustabletop.com.br", "front": "", "back": "", "mini": "",
              "target": aventureira, "title": "Aventureira"}
shot("janela_link")


# 8) tela inicial (3 páginas) e dentro da sala de testes
import tempfile as _tf
from vtt.rooms import RoomStore
from vtt.start import StartScreen

store = RoomStore(_tf.mkdtemp())
store.create("Campanha das Cinzas", "tavern")
store.create("Mapa de testes", "test")
app.store, app.start = store, StartScreen(store)
app.menu_scene = Scene.demo()
app.menu_scene.hour = 17.5
app.menu_cam = OrbitCamera()
app.menu_cam.distance = 17.0
app.screen, app.room = "start", None
shot("inicio_menu")
app.start.go("new")
app.start.name = "Minha campanha"
app.start.template = "test"
shot("inicio_nova")
app.start.go("open")
shot("inicio_abrir")
app.start.go("join")
app.start.ip, app.start.code = "100.64.0.12", "K7QP"
shot("inicio_entrar")
app.say = lambda *a, **k: None
app.open_room(store.list()[0])
app.view_mode = "3d"
app.camera.target[:] = (-1.0, 0.0, 1.0)
app.camera.distance = 30.0
shot("sala_testes")
app.camera.target[:] = (-9.0, 0.0, -3.0)
app.camera.distance = 16.0
shot("sala_testes_portas")

# ---- modo Jogar x Editar, porta dupla, seleção em grupo, colagem
app.mode = "play"
shot("modo_jogar")
app.mode = "edit"
dd = next(p for p in app.scene.props if p.kind == "door" and p.double)
dd.open, dd.swing = True, 2
app.sel_prop = dd
shot("porta_dupla_aberta_cada_lado")
dd.swing = 0
shot("porta_dupla_aberta_frente")
app.sel_prop = None
app.select_props(app.scene.props_in_rect(-13, -6, -6, 0))
app.clipboard = app.scene.copy_group(app.sel_group[:4])
app.pasting, app.hover = True, (-4, 6)
shot("grupo_e_colagem")

app.view_mode = "split"
shot("dividido_grupo")
app.view_mode = "2d"
shot("tabuleiro2d_grupo")

# ---- mapa importado (masmorra) com a grade do VTT por cima
from vtt.mapimport import import_image  # noqa: E402
rel, iw, ih, _f, guess = import_image(os.path.join(ROOT, "tests", "data", "masmorra.png"),
                                      os.path.join(tempfile.mkdtemp(), "maps"))
app.scene = Scene.blank()
app.sel_group, app.pasting, app.mode = [], False, "edit"
img = app.scene.add_image((-30, -30), rel, iw, ih, guess)
app.scene.add_token((-5, -6), "Guerreiro", (0.85, 0.25, 0.25))
app.sel_prop, app.selected = img, None
app.camera.target[:] = (-12.0, 0.0, -14.0)
app.camera.distance = 26.0
app.view_mode = "3d"
shot("mapa_importado_3d")
app.view_mode = "split"
shot("mapa_importado_dividido")

# ---- rede: tela inicial com LAN, painel do mestre, visão do jogador, escondido esmaecido
app.screen, app.room = "start", None
app.start.go("open")
app.start.sel = 0
app.start.lan, app.start.lan_code, app.start.lan_ips = True, "K7QP", [("192.168.0.23", "rede local"), ("100.64.0.12", "VPN")]
shot("inicio_abrir_lan")
app.start.go("join")
app.start.ip, app.start.code, app.start.pname, app.start.status = "100.64.0.12", "K7QP", "Ana", "Conectando..."
shot("inicio_entrar_rede")
app.start.status = ""
app.screen, app.room = "room", store.list()[0]
app.scene = Scene.demo()
app.scene.tokens[1].hidden = True
app.scene.props[3].hidden = True
app.selected, app.sel_prop, app.sel_group = app.scene.tokens[1], None, []
app.mode, app.view_mode = "play", "3d"
app.camera = OrbitCamera()
from vtt.session import HostSession  # noqa: E402
hs = HostSession("K7QP", lambda: app.scene, lambda: ("clear", 0.8))
class _P:
    def __init__(self, pid, name, locked): self.pid, self.name, self.locked = pid, name, locked
hs.players = lambda: [_P(1, "Ana", False), _P(2, "Bruno", True)]
hs.host.port = 47800
app.net, app.net_ips = hs, [("192.168.0.23", "rede local")]
shot("mestre_online")
class _C:
    role, my_lock, name = "client", True, "Ana"
app.net, app.selected = _C(), app.scene.tokens[0]
shot("visao_jogador")
