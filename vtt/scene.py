"""Dados da cena: tokens (com camadas e direção), props (caixas) e hora do dia. Sem OpenGL aqui."""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

import numpy as np

from . import fx
from .images import ROOT, clean_font, normalize_path, pretty_name
from .mathx import ray_aabb, ray_sphere

PALETTE = [
    (0.85, 0.25, 0.25),
    (0.25, 0.55, 0.90),
    (0.30, 0.75, 0.35),
    (0.90, 0.75, 0.20),
    (0.70, 0.40, 0.85),
    (0.95, 0.55, 0.20),
    (0.30, 0.80, 0.80),
]


def _cell(c):
    return (int(c[0]), int(c[1]))


@dataclass
class Layer:
    """Uma forma do personagem. `back` e `mini` são opcionais (cai na frente se vazios)."""
    name: str
    front: str
    back: str = ""
    mini: str = ""
    visible: bool = True
    down: str = ""     # imagem do token caído (deitado no chão); vazio = usa a da frente

    def copy(self):
        return Layer(self.name, self.front, self.back, self.mini, self.visible, self.down)

    @property
    def down_image(self):
        return self.down or self.front

    def image_for(self, show_front):
        return self.front if show_front else (self.back or self.front)

    @property
    def mini_image(self):
        return self.mini or self.front


@dataclass
class Token:
    name: str
    color: tuple
    cell: tuple
    layers: list = field(default_factory=list)  # de baixo pra cima (ordem de desenho)
    yaw: float = 0.0  # direção que o token encara: (sin yaw, cos yaw) no plano x/z; 0 = +z
    pos: np.ndarray = field(default=None, repr=False)  # posição exibida (x, z); anima até a célula
    link: str = ""  # URL ou caminho que abre com "Abrir link"
    sx: float = 1.0  # escala da largura (1 = tamanho normal)
    sy: float = 1.0  # escala da altura (3D)
    s2: float = 1.0  # tamanho no tabuleiro 2D (quantas casas ocupa), independente do 3D
    h: float = 0.0   # altura em que pisa (andar/relevo onde está)
    uid: int = 0     # identidade estável (a rede usa pra saber quem é quem)
    hidden: bool = False  # escondido dos jogadores (o mestre vê esmaecido)
    ride: bool = False    # token que acompanha um modelo 3D vivo: não bloqueia nem é bloqueado, anda com o modelo
    fallen: bool = False  # caído: deitado no chão em 3D
    walk: float = 0.0     # segundos que leva pra andar até a célula de destino (0 = deslize rápido padrão)
    aura: float = 0.0     # raio da aura em casas (0 = sem aura)
    aura_color: tuple = (0.95, 0.75, 0.25)
    conds: list = field(default_factory=list)   # condições (ids de fx.CONDITIONS), visíveis a todos
    attach: int = 0       # uid do token a que este está colado (0 = solto): anda junto, não bloqueia
    attach_sz: list = field(default_factory=list)   # [s2, sx, sy] de antes de colar, pra restaurar ao soltar
    seat: list = field(default_factory=list)        # passageiro: [dx, dz, altura] em casas a partir do centro do veículo
    _from: object = field(default=None, repr=False, compare=False)
    _el: float = field(default=0.0, repr=False, compare=False)

    def start_walk(self):
        """Chamado quando a célula de destino muda: a caminhada começa de onde o token está agora."""
        if self.walk > 0:
            self._from = np.array(self.pos, dtype=np.float64)
            self._el = 0.0
        else:
            self._from = None

    def __post_init__(self):
        if self.pos is None:
            self.pos = np.array([self.cell[0] + 0.5, self.cell[1] + 0.5], dtype=np.float64)

    @property
    def target(self):
        return np.array([self.cell[0] + 0.5, self.cell[1] + 0.5], dtype=np.float64)

    # --- direção ---------------------------------------------------------
    @property
    def facing(self):
        return math.sin(self.yaw), math.cos(self.yaw)

    def set_scale(self, sx=None, sy=None):
        self.sx = _clamp(float(self.sx if sx is None else sx), *TOKEN_SCALE)
        self.sy = _clamp(float(self.sy if sy is None else sy), *TOKEN_SCALE)

    def set_size2d(self, v):
        self.s2 = _clamp(float(v), *TOKEN_SCALE)

    def scale_all(self, k):
        """Muda largura e altura juntas (mantém a proporção)."""
        lo, hi = TOKEN_SCALE
        k = _clamp(k, lo / min(self.sx, self.sy), hi / max(self.sx, self.sy))
        self.sx, self.sy = self.sx * k, self.sy * k

    def rotate(self, radians):
        self.yaw = (self.yaw + radians) % (2 * math.pi)

    def flip(self):
        self.rotate(math.pi)

    def shows_front(self, cam_pos):
        """True se a câmera vê o token pela frente (ele está virado pro lado da câmera)."""
        fx, fz = self.facing
        cx, cz = cam_pos[0] - self.pos[0], cam_pos[2] - self.pos[1]
        n = math.hypot(cx, cz)
        if n < 1e-6:
            return True
        return (fx * cx + fz * cz) / n >= 0.0

    # --- camadas ---------------------------------------------------------
    def add_layer(self, front, name=None, back="", mini="", visible=True, down=""):
        layer = Layer(
            name or pretty_name(front),
            normalize_path(front),
            normalize_path(back) if back else "",
            normalize_path(mini) if mini else "",
            visible,
            normalize_path(down) if down else "",
        )
        self.layers.append(layer)
        return layer

    def solo(self, i):
        """Mostra só a camada i (troca de imagem instantânea)."""
        if 0 <= i < len(self.layers):
            for j, layer in enumerate(self.layers):
                layer.visible = j == i

    def toggle(self, i):
        if 0 <= i < len(self.layers):
            self.layers[i].visible = not self.layers[i].visible

    def remove_layer(self, i):
        if 0 <= i < len(self.layers):
            del self.layers[i]

    def move_layer(self, i, step):
        """Sobe (step=+1, desenha por cima) ou desce (step=-1) a camada i. Devolve o novo índice."""
        j = i + step
        if not (0 <= i < len(self.layers) and 0 <= j < len(self.layers)):
            return i
        self.layers[i], self.layers[j] = self.layers[j], self.layers[i]
        return j

    def cycle(self, step=1):
        """Passa pra próxima/anterior camada (mostrando só ela)."""
        n = len(self.layers)
        if n == 0:
            return
        visible = [i for i, layer in enumerate(self.layers) if layer.visible]
        cur = visible[-1] if visible else (-1 if step > 0 else 0)
        self.solo((cur + step) % n)

    def visible_layers(self):
        return [layer for layer in self.layers if layer.visible]


# Camadas do mapa (cada tipo de objeto pertence a uma e pode ser escondida)
MAP_LAYERS = [
    ("floor", "Chão"),
    ("walls", "Paredes e portas"),
    ("objects", "Objetos"),
    ("plants", "Plantas"),
    ("lights", "Luzes"),
    ("text", "Textos"),
    ("ceilings", "Tetos"),
]

KINDS = {
    "box": {"label": "Caixa", "layer": "objects", "size": (1.0, 1.0, 1.0), "color": (0.55, 0.38, 0.22)},
    "floor": {"label": "Chão", "layer": "floor", "size": (1.0, 0.05, 1.0), "color": (0.50, 0.44, 0.36)},
    "wall": {"label": "Parede", "layer": "walls", "size": (1.0, 1.6, 1.0), "color": (0.50, 0.48, 0.45)},
    "door": {"label": "Porta", "layer": "walls", "size": (1.0, 1.4, 0.2), "color": (0.45, 0.28, 0.14)},
    "plant": {"label": "Planta", "layer": "plants", "size": (0.9, 1.2, 0.9), "color": (0.22, 0.55, 0.25)},
    "light": {"label": "Luz", "layer": "lights", "size": (1.0, 1.0, 1.0), "color": (1.0, 0.70, 0.35)},
    "text": {"label": "Texto", "layer": "text", "size": (1.0, 1.0, 1.0), "color": (1.0, 1.0, 1.0)},
    "relief": {"label": "Relevo", "layer": "floor", "size": (1.0, 0.5, 1.0), "color": (0.40, 0.45, 0.30)},
    "stairs": {"label": "Escada", "layer": "floor", "size": (1.0, 1.0, 2.0), "color": (0.56, 0.53, 0.48)},
    "ramp": {"label": "Rampa", "layer": "floor", "size": (1.0, 1.0, 2.0), "color": (0.46, 0.40, 0.30)},
    "slab": {"label": "Andar (laje)", "layer": "floor", "size": (1.0, 0.15, 1.0), "color": (0.52, 0.44, 0.34)},
    "ceiling": {"label": "Teto", "layer": "ceilings", "size": (1.0, 0.15, 1.0), "color": (0.36, 0.29, 0.23)},
    "model": {"label": "Modelo 3D", "layer": "objects", "size": (1.0, 1.0, 1.0), "color": (0.7, 0.7, 0.72)},
    "image": {"label": "Mapa (imagem)", "layer": "floor", "size": (10.0, 0.02, 10.0), "color": (1.0, 1.0, 1.0)},
}
WALKABLE = ("relief", "stairs", "ramp", "slab")   # superfícies onde o token sobe (não bloqueiam)
BLOCK_CELLS = ("model", "box", "wall", "floor", "image", "relief", "stairs", "ramp", "ceiling", "slab")   # ocupam células pela largura x profundidade
STACKABLE = ("model", "box", "wall", "door", "plant", "light", "text", "floor")   # ficam em cima do relevo (altura base automática)
STEP_DEPTH = 0.25        # profundidade de cada degrau
ELEV_MAX = 200.0
MODEL_STEP = 1.0        # degrau máximo que o token sobe sozinho num piso/escada que vem do desenho de um modelo
STEP_UP = 1.25           # o quanto um token sobe/desce de uma célula pra outra sem ajuda (escadas inclusive)
BODY_LO, BODY_HI = 0.05, 1.0   # faixa de altura (acima dos pés) que um token ocupa pra bater em paredes
TERRAIN_RANGE = (-8.0, 16.0)      # altura mínima/máxima do terreno
TERRAIN_CHUNK = 16
TERRAIN_MAX_VERTS = 600_000
MODEL_SCALE = (0.1, 40.0)   # tamanho do modelo 3D em células (maior lado)
IMAGE_PPC = (8.0, 400.0)  # pixels por célula aceitos num mapa importado
# o que a aba Mapa oferece: chave -> (tipo, rótulo, ajustes extras)
BUILD_PALETTE = {
    "crate": ("model", "Caixa", {"model": "vtt/builtin/caixa_de_madeira.lmesh", "mscale": 1.0}),   # caixa de madeira 3D
    "box": ("box", "Bloco", {}),
    "wall": ("wall", "Parede", {}),
    "window": ("wall", "Janela", {"win": True}),
    "door": ("door", "Porta", {}),
    "door2": ("door", "Porta dupla", {"double": True, "size": (2.0, 1.4, 0.2)}),
    "floor": ("floor", "Chão", {}),
    "plant": ("plant", "Planta", {}),
    "light": ("light", "Luz", {}),
    "text": ("text", "Texto", {}),
    "relief": ("relief", "Relevo", {}),
    "stairs": ("stairs", "Escada", {}),
    "ramp": ("ramp", "Rampa", {}),
    "slab": ("slab", "Andar (laje)", {"elev": 2.4}),
    "ceiling": ("ceiling", "Teto", {"elev": 2.2}),
}
BUILD_ORDER = [k for k in BUILD_PALETTE if k != "relief"]   # o relevo agora é a ferramenta Terreno
TOKEN_SCALE = (0.3, 60.0)
WALK_MAX = 30.0   # segundos: tempo máximo que um token leva pra andar até o destino
SIZE_LIMITS = {"x": (0.25, 40.0), "y": (0.05, 200.0), "z": (0.25, 40.0)}
LIGHT_HEIGHT = 1.25
TEXT_HEIGHT = 1.9  # altura em que o texto flutua


TOP_KINDS = ("box", "wall", "floor", "slab", "ceiling", "relief")   # peças de caixa que aceitam cor do topo


def _clean_top(v):
    try:
        c = tuple(_clamp(float(x), 0.0, 1.0) for x in v)
    except (TypeError, ValueError):
        return ()
    return c if len(c) == 3 else ()


def _clean_stretch(v):
    try:
        c = tuple(_clamp(float(x), 0.1, 10.0) for x in v)
    except (TypeError, ValueError):
        return (1.0, 1.0, 1.0)
    return c if len(c) == 3 else (1.0, 1.0, 1.0)


def _clean_target(v):
    """Gatilho válido ("x,z" com dois inteiros) ou "" (sem ligação)."""
    try:
        x, z = str(v).split(",")
        return f"{int(x)},{int(z)}"
    except (ValueError, TypeError):
        return ""


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


MERGE_KINDS = ("wall", "box")
ROT_KINDS = ("box", "wall", "floor", "slab", "ceiling")                       # giram livremente (0-360) em torno do centro
TEX_KINDS = ROT_KINDS + ("relief", "stairs", "door")                          # aceitam textura


def merge_boxes(props):
    """Une paredes/caixas vizinhas do mesmo tipo, cor, altura e andar em retângulos grandes (sem emendas).
    Devolve ([(chave, (x0, z0, x1, z1))], resto): `resto` são os objetos que não encaixam na grade (medidas quebradas)."""
    groups, rest = {}, []
    for p in props:
        if p.kind in MERGE_KINDS and not p.win and abs(p.size[0] - round(p.size[0])) < 1e-6 and abs(p.size[2] - round(p.size[2])) < 1e-6 \
                and p.size[0] >= 1 and p.size[2] >= 1 and abs(p.yaw) < 1e-6 and not p.top:
            groups.setdefault((p.kind, tuple(p.color), round(p.elev, 3), round(p.size[1], 3), p.hidden, p.tex), set()).update(p.cells())
        else:
            rest.append(p)
    out = []
    for key, cells in groups.items():
        left = set(cells)
        for (cx, cz) in sorted(cells, key=lambda c: (c[1], c[0])):
            if (cx, cz) not in left:
                continue
            x1 = cx
            while (x1 + 1, cz) in left:
                x1 += 1
            z1 = cz
            while all((x, z1 + 1) in left for x in range(cx, x1 + 1)):
                z1 += 1
            for x in range(cx, x1 + 1):
                for z in range(cz, z1 + 1):
                    left.discard((x, z))
            out.append((key, (float(cx), float(cz), float(x1 + 1), float(z1 + 1))))
    return out, rest


_GEO_FIELDS = frozenset(("cell", "size", "yaw", "orient", "kind", "solid", "stretch", "mscale", "floors"))


_FOOT = {}


def _model_tris(prop):
    from .images import resolve
    from . import models
    try:
        v = models.vertices(resolve(prop.model), prop.flip, prop.mscale, prop.yaw, prop.size[0] / 2, 0.0, prop.size[2] / 2,
                            stretch=tuple(prop.stretch))
    except (OSError, ValueError):
        return None, None
    return v[:, 0:3].reshape(-1, 3, 3), v[:, 3:6].reshape(-1, 3, 3)[:, 0]


def _sample(t, step=0.2):
    """Pontos de uma grade de ~20 cm dentro do triângulo t (3x3)."""
    n = max(1, int(math.ceil(float(max(np.linalg.norm(t[1] - t[0]), np.linalg.norm(t[2] - t[1]),
                                       np.linalg.norm(t[0] - t[2]))) / step)))
    i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
    m = (i + j) <= n
    a_, b_ = i[m] / n, j[m] / n
    return t[0][None, :] * (1 - a_ - b_)[:, None] + t[1][None, :] * a_[:, None] + t[2][None, :] * b_[:, None]


def _model_key(prop):
    return (prop.model, prop.flip, round(prop.mscale, 3), round(prop.yaw % 360, 2), tuple(round(v, 3) for v in prop.stretch),
            tuple(round(v, 2) for v in prop.size))


def model_walls(prop):
    """{(i, j): [(y0, y1), ...]}: em cada célula (relativa ao canto do objeto), as faixas de altura onde o modelo tem parede.
    Faixas de 25 cm; só conta parede de verdade: pelo menos 75 cm de altura numa coluna de 25 cm, e não a lateral de um
    degrau/plataforma (quando o topo dela é um piso largo, 75 cm ou mais pra dentro). Uma pontinha de parede (menos de
    3 colunas no chão da célula) não conta, e é isso que deixa a porta passar."""
    key = ("w",) + _model_key(prop)
    hit = _FOOT.get(key)
    if hit is not None:
        return hit
    tri, nrm = _model_tris(prop)
    out = {}
    if tri is not None:
        keep = np.abs(nrm[:, 1]) <= 0.6
        pts, axs = [], []
        for t, n in zip(tri[keep], nrm[keep]):
            q = _sample(t)
            pts.append(q)
            axs.append(np.full(len(q), 0 if abs(n[0]) >= abs(n[2]) else 1, dtype=np.int64))
        if pts:
            q = np.concatenate(pts)
            ax = np.concatenate(axs)
            bx = np.floor(q[:, 0] * 4).astype(np.int64)
            bz = np.floor(q[:, 2] * 4).astype(np.int64)
            by = np.floor(q[:, 1] * 4).astype(np.int64)
            keyarr = np.stack([bx, bz, ax, by], axis=1)
            order = np.lexsort((by, ax, bz, bx))
            ks, ys = keyarr[order], q[order, 1]
            first = np.concatenate([[True], np.any(ks[1:] != ks[:-1], axis=1)])
            idx = np.flatnonzero(first)
            ymax = np.maximum.reduceat(ys, idx)
            u = ks[idx]
            fl = model_floors(prop)
            cols = {}
            for row, ym in zip(u, ymax):
                if row[3] >= 0:
                    cols.setdefault((int(row[0]), int(row[1]), int(row[2])), []).append((int(row[3]), float(ym)))

            def platform(x_, z_, a_, top):
                for sgn in (1, -1):
                    n_ = 0
                    for k in range(1, 5):
                        c = (x_ + sgn * k * (a_ == 0), z_ + sgn * k * (a_ == 1))
                        if any(abs(y - top) <= 0.1 for y in fl.get(c, ())):
                            n_ += 1
                        else:
                            break
                    if n_ >= 3:
                        return True
                return False

            cnt = {}
            for (x_, z_, a_), lst in cols.items():
                lst.sort()
                run = []
                for item in lst + [None]:
                    if run and (item is None or item[0] != run[-1][0] + 1):
                        if len(run) >= 3 and not platform(x_, z_, a_, max(r[1] for r in run)):
                            for yb, _ in run:
                                k = (x_ // 4, z_ // 4, yb)
                                cnt.setdefault(k, set()).add((x_, z_))
                        run = []
                    if item is not None:
                        run.append(item)
            w, d = max(1, int(math.ceil(prop.size[0] - 1e-6))), max(1, int(math.ceil(prop.size[2] - 1e-6)))
            bands = {}
            for (ci, cj, yb), colset in cnt.items():
                if len(colset) >= 3 and 0 <= ci < w and 0 <= cj < d and yb >= 0:
                    bands.setdefault((ci, cj), []).append(yb)
            for c, yl in bands.items():
                yl.sort()
                spans = []
                for yb in yl:
                    if spans and yb <= spans[-1][1]:
                        spans[-1][1] = yb + 1
                    else:
                        spans.append([yb, yb + 1])
                out[c] = [(a / 4.0, b / 4.0) for a, b in spans]
    if len(_FOOT) > 200:
        _FOOT.clear()
    _FOOT[key] = out
    return out


def model_footprint(prop):
    """Células (relativas ao canto) em que o modelo tem parede em alguma altura."""
    return sorted(model_walls(prop))


def model_floors(prop):
    """{(bx, bz): [alturas]}: o que dá pra pisar no modelo (faces viradas pra cima), em colunas de 25 cm, relativas ao canto."""
    key = ("f",) + _model_key(prop)
    hit = _FOOT.get(key)
    if hit is not None:
        return hit
    tri, nrm = _model_tris(prop)
    out = {}
    if tri is not None:
        keep = nrm[:, 1] >= 0.85
        pts = [_sample(t, 0.12) for t in tri[keep]]
        if pts:
            q = np.concatenate(pts)
            u = np.unique(np.stack([np.floor(q[:, 0] * 4), np.floor(q[:, 2] * 4), np.round(q[:, 1] * 20)], axis=1).astype(np.int64), axis=0)
            for bx, bz, y in u:
                out.setdefault((int(bx), int(bz)), []).append(float(y) / 20.0)
    if len(_FOOT) > 200:
        _FOOT.clear()
    _FOOT[key] = out
    return out


@dataclass
class Prop:
    _geo_ver = 0     # sobe quando a geometria de um objeto já indexado muda (invalida o índice por célula da cena)

    _rev = 0         # sobe a cada mudança em qualquer peça (a assinatura do mapa só é refeita quando isso muda)

    def __setattr__(self, name, value):
        if name in _GEO_FIELDS and self.__dict__.get("_ix"):
            Prop._geo_ver += 1
        Prop._rev += 1
        object.__setattr__(self, name, value)

    cell: tuple
    size: tuple = (1.0, 1.0, 1.0)  # largura x, altura y, profundidade z
    color: tuple = (0.55, 0.50, 0.45)
    kind: str = "box"
    orient: int = 0         # porta: 0 = vão ao longo de x, 1 = ao longo de z
    open: bool = False      # porta aberta
    text: str = ""          # kind "text"
    link: str = ""
    radius: float = 6.0     # kind "light": alcance em células
    on: bool = True         # kind "light": ligada
    flicker: bool = True    # kind "light": chama tremulando
    double: bool = False    # porta de duas folhas
    swing: int = 0          # porta: 0 abre pra frente, 1 pra trás, 2 (dupla) cada folha pro seu lado
    hidden: bool = False    # escondido dos jogadores
    image: str = ""         # kind "image": mapa importado (caminho relativo ao programa)
    ppc: float = 50.0       # kind "image": pixels da imagem por célula
    px_w: int = 0           # kind "image": tamanho da imagem em pixels
    px_h: int = 0
    elev: float = 0.0       # altura da base (em cima de relevo, ou a altura do teto)
    model: str = ""         # kind "model": arquivo .lmesh (modelo 3D já convertido)
    mscale: float = 1.0     # kind "model": tamanho em células do maior lado horizontal
    yaw: float = 0.0        # kind "model": giro em graus
    flip: int = 0           # kind "model": 1 = deita o modelo (troca Y e Z)
    glow: float = 0.0       # qualquer objeto (menos luz/texto/imagem): alcance da luz que ele emite (0 = não emite)
    glow_color: tuple = (1.0, 0.70, 0.35)
    font: str = ""          # kind "text": chave da fonte (images.TEXT_FONTS); vazio = padrão
    tex: str = ""           # textura ("@tijolo" = embutida, ou caminho de imagem importada); vazio = cor lisa
    alive: bool = False     # kind "model": ser vivo (ganha um token que acompanha o modelo)
    tok_uid: int = 0        # kind "model" vivo: uid do token que o acompanha
    win: bool = False       # kind "wall": janela (parede com um vão no meio; bloqueia como parede)
    bare: bool = False      # kind "light": só a luz, sem tocha (o mestre vê um ponto no modo de construção)
    top: tuple = ()         # cor só da face de cima (grama em cima da terra, telhado numa parede...); () = mesma cor do resto
    stretch: tuple = (1.0, 1.0, 1.0)   # kind "model": largura, altura e profundidade (multiplicam o tamanho)
    solid: bool = False     # kind "model": colisão pelo desenho do modelo (as paredes de uma casa bloqueiam, o vão da porta não)
    target: str = ""        # gatilho ("x,z"): quem clicar neste objeto abre/fecha, liga/desliga ou revela/esconde o que está nessa célula
    floors: bool = False    # kind "model": os pisos e escadas do desenho do modelo viram chão (andares)

    @property
    def info(self):
        return KINDS.get(self.kind, KINDS["box"])

    @property
    def layer(self):
        return self.info["layer"]

    @property
    def label(self):
        if self.kind == "text" and self.text:
            return self.text
        return self.info["label"]

    @property
    def blocks(self):
        if self.kind in ("box", "wall"):
            return True
        if self.kind == "model" and self.solid:
            return True
        if self.kind == "door":
            return not self.open
        return False

    def cells(self):
        """Células cobertas (a partir de `cell`, crescendo pra +x/+z)."""
        cx, cz = self.cell
        if self.kind in ROT_KINDS and self.yaw % 360.0 > 1e-6:
            return self._rot_cells()
        if self.kind == "model" and self.solid:
            fp = model_footprint(self)
            if fp:
                return [(cx + i, cz + j) for i, j in fp]
        if self.kind == "door":
            n = max(1, int(math.ceil(self.size[0] - 1e-6)))
            return [(cx + i, cz) if self.orient == 0 else (cx, cz + i) for i in range(n)]
        if self.kind in BLOCK_CELLS:
            nx = max(1, int(math.ceil(self.size[0] - 1e-6)))
            nz = max(1, int(math.ceil(self.size[2] - 1e-6)))
            return [(cx + i, cz + j) for i in range(nx) for j in range(nz)]
        return [(cx, cz)]

    def corners(self):
        """Cantos da pegada no chão já girada (4 pontos x/z). Sem giro = o retângulo normal."""
        x0, z0, x1, z1 = self.rect()
        if self.kind not in ROT_KINDS or self.yaw % 360.0 < 1e-6:
            return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
        cx, cz = self.center()
        a = math.radians(self.yaw)
        c, s = math.cos(a), math.sin(a)
        hx, hz = (x1 - x0) / 2, (z1 - z0) / 2
        return [(cx + lx * c + lz * s, cz - lx * s + lz * c) for lx, lz in ((-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz))]

    def to_local(self, x, z):
        """Ponto do mundo -> coordenadas locais da peça (desfaz o giro), em torno do centro."""
        px, pz = self.center()
        rx0, rz0, rx1, rz1 = self.rect()
        cx, cz = (rx0 + rx1) / 2, (rz0 + rz1) / 2
        a = math.radians(self.yaw)
        c, s = math.cos(a), math.sin(a)
        dx, dz = x - px, z - pz
        return cx + dx * c - dz * s, cz + dx * s + dz * c

    def _rot_cells(self):
        """Células tocadas pela peça girada: conta a célula se pelo menos 3 de 9 pontos dela caem dentro."""
        x0, z0, x1, z1 = self.rect()
        pts = self.corners()
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        out = []
        for gx in range(int(math.floor(min(xs))), int(math.ceil(max(xs)))):
            for gz in range(int(math.floor(min(zs))), int(math.ceil(max(zs)))):
                n = 0
                for i in (1, 3, 5):
                    for j in (1, 3, 5):
                        lx, lz = self.to_local(gx + i / 6, gz + j / 6)
                        if x0 <= lx <= x1 and z0 <= lz <= z1:
                            n += 1
                if n >= 3:
                    out.append((gx, gz))
        return out or [self.cell]

    def leaf_rects(self):
        """Folhas da porta como retângulos (x0, z0, x1, z1). Fechada: uma tira fina no vão; aberta: gira 90 graus
        em volta da dobradiça (nas pontas do vão), pro lado escolhido em `swing`."""
        cx, cz = self.cell
        L, t = self.size[0], self.size[2]
        base, c = (cx, cz + 0.5) if self.orient == 0 else (cz, cx + 0.5)
        a0 = base + (0.5 - L / 2 if L <= 1 else 0.0)
        leaves = [(a0, 1, L / 2), (a0 + L, -1, L / 2)] if self.double else [(a0, 1, L)]
        out = []
        for i, (h, d, ln) in enumerate(leaves):
            if not self.open:
                a_lo, a_hi = sorted((h, h + d * ln))
                p_lo, p_hi = c - t / 2, c + t / 2
            else:
                side = (1 if self.swing == 0 else -1) if self.swing != 2 else (1 if i == 0 else -1)
                a_lo, a_hi = sorted((h, h + d * t))
                p_lo, p_hi = sorted((c, c + side * ln))
            out.append((a_lo, p_lo, a_hi, p_hi) if self.orient == 0 else (p_lo, a_lo, p_hi, a_hi))
        return out

    def rect(self):
        """Pegada no chão (x0, z0, x1, z1). Porta: caixa que envolve as folhas."""
        cx, cz = self.cell
        if self.kind == "door":
            rs = self.leaf_rects()
            return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))
        if self.kind in ("plant", "light", "text"):
            return (cx + 0.5 - 0.3, cz + 0.5 - 0.3, cx + 0.5 + 0.3, cz + 0.5 + 0.3)
        sx, sz = self.size[0], self.size[2]
        x0 = cx if sx >= 1 else cx + 0.5 - sx / 2
        z0 = cz if sz >= 1 else cz + 0.5 - sz / 2
        return (x0, z0, x0 + sx, z0 + sz)

    def center(self):
        """Centro da peça. Peça de lados inteiros que gira 90/270° e muda de 'par' pra 'ímpar' (ex.: parede 4x1 que
        vira 1x4) ganha meia casinha de deslocamento, pra cair exatamente nas casinhas da grade e não no meio delas."""
        x0, z0, x1, z1 = self.rect()
        cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
        if self.kind in ROT_KINDS and abs(self.yaw % 180.0 - 90.0) < 1e-6:
            sx, sz = x1 - x0, z1 - z0
            if abs(sx - round(sx)) < 1e-6 and abs(sz - round(sz)) < 1e-6 and sx >= 1 and sz >= 1 \
                    and (int(round(sx)) - int(round(sz))) % 2 == 1:
                return cx + 0.5, cz + 0.5
        return cx, cz

    def ascent(self):
        """Escada/rampa: vetor unitário (x, z) pra onde se sobe. orient 0 = +z, 1 = -x, 2 = -z, 3 = +x."""
        return ((0.0, 1.0), (-1.0, 0.0), (0.0, -1.0), (1.0, 0.0))[self.orient % 4]

    def steps(self):
        x0, z0, x1, z1 = self.rect()
        length = abs(self.ascent()[0]) * (x1 - x0) + abs(self.ascent()[1]) * (z1 - z0)
        return max(2, int(round(length / STEP_DEPTH)))

    def wall_spans(self, cell):
        """Faixas de altura absolutas (y0, y1) em que um modelo sólido tem parede nesta célula."""
        i, j = cell[0] - self.cell[0], cell[1] - self.cell[1]
        return [(self.elev + a, self.elev + b) for a, b in model_walls(self).get((i, j), ())]

    def model_floor_at(self, x, z):
        """Alturas pisáveis do desenho do modelo (andares, escadas) neste ponto."""
        if self.kind != "model" or not self.floors:
            return []
        bx, bz = int(math.floor((x - self.cell[0]) * 4)), int(math.floor((z - self.cell[1]) * 4))
        return [self.elev + y for y in model_floors(self).get((bx, bz), ())]

    def surface_at(self, x, z):
        """Altura do chão andável neste ponto (relevo, escada, rampa) ou None se o ponto está fora."""
        if self.kind not in WALKABLE:
            return None
        x0, z0, x1, z1 = self.rect()
        if self.kind in ROT_KINDS and self.yaw % 360.0 > 1e-6:
            x, z = self.to_local(x, z)
        if not (x0 <= x < x1 and z0 <= z < z1):
            return None
        h = self.size[1]
        if self.kind in ("relief", "slab"):
            return self.elev + h
        dx, dz = self.ascent()
        if dx == 0:
            t = (z - z0) / (z1 - z0) if dz > 0 else (z1 - z) / (z1 - z0)
        else:
            t = (x - x0) / (x1 - x0) if dx > 0 else (x1 - x) / (x1 - x0)
        t = min(max(t, 0.0), 0.999999)
        if self.kind == "ramp":
            return self.elev + h * t
        n = self.steps()
        return self.elev + h * (int(t * n) + 1) / n

    def aabb(self):
        """Caixa (min, max) usada pra clicar no objeto em 3D."""
        x0, z0, x1, z1 = self.rect()
        if self.kind == "plant":
            r = self.size[0] / 2
            cx, cz = self.center()
            return (np.array([cx - r, self.elev, cz - r]), np.array([cx + r, self.elev + self.size[1], cz + r]))
        if self.kind == "light":
            cx, cz = self.center()
            return (np.array([cx - 0.3, self.elev, cz - 0.3]), np.array([cx + 0.3, self.elev + 1.5, cz + 0.3]))
        if self.kind == "text":
            cx, cz = self.center()
            k = self.size[0]
            hw = max(0.4, 0.085 * len(self.text) * k)
            return (np.array([cx - hw, self.elev + TEXT_HEIGHT - 0.35 * k, cz - 0.3]),
                    np.array([cx + hw, self.elev + TEXT_HEIGHT + 0.35 * k, cz + 0.3]))
        if self.kind in ROT_KINDS and self.yaw % 360.0 > 1e-6:
            pts = self.corners()
            x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
            z0, z1 = min(q[1] for q in pts), max(q[1] for q in pts)
        return (np.array([x0, self.elev, z0]), np.array([x1, self.elev + self.size[1], z1]))

    def copy(self):
        return Prop(self.cell, tuple(self.size), tuple(self.color), self.kind, self.orient, self.open,
                    self.text, self.link, self.radius, self.on, self.flicker, self.double, self.swing,
                    self.hidden, self.image, self.ppc, self.px_w, self.px_h, self.elev, self.model, self.mscale,
                    self.yaw, self.flip, self.glow, tuple(self.glow_color), self.font, self.tex, self.alive, win=self.win, bare=self.bare, target=self.target, top=tuple(self.top))

    def to_dict(self):
        return {
            "type": self.kind, "cell": list(self.cell), "size": list(self.size), "color": list(self.color),
            "orient": self.orient, "open": self.open, "text": self.text, "link": self.link,
            "radius": self.radius, "on": self.on, "flicker": self.flicker,
            "double": self.double, "swing": self.swing,
            "image": self.image, "ppc": self.ppc, "px_w": self.px_w, "px_h": self.px_h,
            "hidden": self.hidden, "elev": self.elev,
            "model": self.model, "mscale": self.mscale, "yaw": self.yaw, "flip": self.flip,
            "font": self.font, "tex": self.tex, "glow": self.glow, "glow_color": list(self.glow_color),
            "alive": self.alive, "tok_uid": self.tok_uid, "win": self.win, "bare": self.bare,
            "target": self.target, "top": list(self.top),
            "stretch": list(self.stretch), "solid": self.solid, "floors": self.floors,
        }

    @staticmethod
    def from_dict(d):
        kind = d.get("type", "box")
        if kind not in KINDS:
            kind = "box"
        info = KINDS[kind]
        return Prop(
            cell=_cell(d["cell"]),
            size=tuple(d.get("size", info["size"])),
            color=tuple(d.get("color", info["color"])),
            kind=kind,
            orient=int(d.get("orient", 0)),
            open=bool(d.get("open", False)),
            text=str(d.get("text", "")),
            link=str(d.get("link", "")),
            radius=float(d.get("radius", 6.0)),
            on=bool(d.get("on", True)),
            flicker=bool(d.get("flicker", True)),
            double=bool(d.get("double", False)),
            swing=int(d.get("swing", 0)),
            image=str(d.get("image", "")),
            ppc=float(d.get("ppc", 50.0)),
            px_w=int(d.get("px_w", 0)),
            px_h=int(d.get("px_h", 0)),
            elev=_clamp(float(d.get("elev", 0.0)), -8.0, ELEV_MAX),
            hidden=bool(d.get("hidden", False)),
            model=str(d.get("model", "")),
            mscale=_clamp(float(d.get("mscale", 1.0)), MODEL_SCALE[0], MODEL_SCALE[1]),
            yaw=float(d.get("yaw", 0.0)) % 360.0,
            flip=1 if int(d.get("flip", 0)) else 0,
            font=clean_font(str(d.get("font", ""))),
            tex=str(d.get("tex", ""))[:200],
            glow=_clamp(float(d.get("glow", 0.0) or 0.0), 0.0, 40.0),
            glow_color=tuple(float(c) for c in d.get("glow_color", (1.0, 0.70, 0.35))[:3]),
            alive=bool(d.get("alive", False)) and kind == "model",
            tok_uid=int(d.get("tok_uid", 0) or 0),
            win=bool(d.get("win", False)) and kind == "wall",
            bare=bool(d.get("bare", False)) and kind == "light",
            target=_clean_target(d.get("target", "")),
            top=_clean_top(d.get("top", ())) if kind in TOP_KINDS else (),
            stretch=_clean_stretch(d.get("stretch", ())) if kind == "model" else (1.0, 1.0, 1.0),
            solid=bool(d.get("solid", False)) and kind == "model",
            floors=bool(d.get("floors", False)) and kind == "model",
        )


class Scene:
    def __init__(self):
        self.tokens: list[Token] = []
        self.props: list[Prop] = []
        self.hour = 15.0
        self.lights_night = False        # luzes só acendem de noite (hora < 6 ou >= 18)
        self.drawings: list[dict] = []   # desenhos livres no mapa (fx.clean_drawing), valem no 2D e no 3D
        self.fx_prims = ()               # o que o App manda desenhar por cima neste quadro (não é salvo)
        self.cut = float("inf")   # só aparece o que tem base abaixo disso (cortar andares)
        self.terrain = {}         # (x, z) de um canto da grade -> altura (ausente = 0): planaltos e depressões
        self.terrain_color = (0.42, 0.38, 0.31)
        self.terrain_rev = 0
        self.terrain_epoch = 0     # sobe quando o terreno inteiro é trocado (carregar, desfazer, zerar)
        self.terrain_crev = {}     # bloco -> versão (sobe quando o pincel mexe nele)
        self.terrain_dirty = None  # blocos (16x16) que mudaram desde o último desenho; None = todos
        self.terrain_painting = False   # pincel em uso: a rede espera o fim da pincelada pra mandar o terreno
        self._tchunks = {}         # bloco -> {(x, z): altura}: índice pra não varrer o terreno todo
        self._tpayload = (-1, [])
        self.layers_visible = {k: True for k, _ in MAP_LAYERS}
        self.layers_locked = {k: False for k, _ in MAP_LAYERS}   # travada: continua visível, mas não seleciona nem apaga
        self._counter = 0
        self._uid = 0

    def new_uid(self):
        self._uid += 1
        return self._uid

    # --- consultas -------------------------------------------------------
    def cell_blocked(self, cell, ignore=None, ignore_prop=None, ignore_ids=None, h=None, span=None):
        """Célula ocupada? Sem h/span: vale pra qualquer altura. `h` = um token com os pés nessa altura;
        `span` = (baixo, alto) de um objeto sólido sendo colocado. Assim o prédio de cima não bloqueia o de baixo."""
        if span is None and h is not None:
            span = (h + BODY_LO, h + BODY_HI)
        for p in self._index().get(cell, ()):
            if p is ignore_prop or (ignore_ids and id(p) in ignore_ids):
                continue
            if p.blocks:
                if span is None:
                    return True
                if p.kind == "model":
                    if any(a < span[1] and b > span[0] for a, b in p.wall_spans(cell)):
                        return True
                elif p.elev < span[1] and p.elev + p.size[1] > span[0]:
                    return True
        for t in self.tokens:
            if t is ignore or t.ride or t.attach or t.cell != cell:
                continue
            if span is None or span[0] - 0.7 < t.h < span[1]:
                return True
        return False

    _idx = None
    _anchor = {}

    def _index(self):
        """Célula -> objetos que a cobrem (na ordem da lista). Reconstruído só quando a lista ou a geometria muda."""
        if (self._idx is not None and self._idx_list is self.props and self._idx_n == len(self.props)
                and self._idx_ver == Prop._geo_ver):
            return self._idx
        ix, an = {}, {}
        for p in self.props:
            object.__setattr__(p, "_ix", True)
            an.setdefault(p.cell, []).append(p)
            for c in p.cells():
                ix.setdefault(c, []).append(p)
        self._anchor = an
        self._idx, self._idx_list, self._idx_n, self._idx_ver = ix, self.props, len(self.props), Prop._geo_ver
        return ix

    def _index_add(self, prop):
        """Objeto acabou de entrar no fim da lista: atualiza o índice sem refazer (pintar arrastando fica leve)."""
        if (self._idx is None or self._idx_list is not self.props or self._idx_n != len(self.props) - 1
                or self._idx_ver != Prop._geo_ver):
            return
        object.__setattr__(prop, "_ix", True)
        self._anchor.setdefault(prop.cell, []).append(prop)
        for c in prop.cells():
            self._idx.setdefault(c, []).append(prop)
        self._idx_n += 1

    def _drop_prop(self, prop):
        """Tira da lista por identidade (o == do dataclass compara campo a campo e é lento) e do índice."""
        for i, q in enumerate(self.props):
            if q is prop:
                del self.props[i]
                break
        else:
            return False
        if (self._idx is not None and self._idx_list is self.props and self._idx_n == len(self.props) + 1
                and self._idx_ver == Prop._geo_ver):
            for c in prop.cells():
                lst = self._idx.get(c)
                if lst:
                    lst[:] = [q for q in lst if q is not prop]
            self._anchor[prop.cell] = [q for q in self._anchor.get(prop.cell, ()) if q is not prop]
            self._idx_n -= 1
        return True

    def is_visible(self, prop):
        return self.layers_visible.get(prop.layer, True) and prop.elev < self.cut - 1e-6

    def extent(self):
        """Retângulo (x0, z0, x1, z1) que cobre tudo no mapa (objetos e tokens); no mínimo 24x24 em volta da origem."""
        x0 = z0 = -12.0
        x1 = z1 = 12.0
        for p in self.props:
            a, b, c, d = p.rect()
            x0, z0, x1, z1 = min(x0, a), min(z0, b), max(x1, c), max(z1, d)
        for t in self.tokens:
            x0, z0 = min(x0, t.pos[0] - 1), min(z0, t.pos[1] - 1)
            x1, z1 = max(x1, t.pos[0] + 1), max(z1, t.pos[1] + 1)
        return x0, z0, x1, z1

    def is_locked(self, prop):
        return self.layers_locked.get(prop.layer, False)

    def is_pickable(self, prop):
        """Visível e com a camada destravada: só esses podem ser selecionados, movidos ou apagados."""
        return self.is_visible(prop) and not self.is_locked(prop)

    def token_shown(self, tok):
        return tok.h < self.cut - 1e-6

    def set_cut(self, value):
        self.cut = float("inf") if value is None else float(value)

    def levels(self):
        """Alturas dos andares (as lajes), do mais baixo pro mais alto."""
        return sorted({round(p.elev, 3) for p in self.props if p.kind == "slab"})

    # --- alturas: relevo, escadas, andares --------------------------------
    frame_cache = None      # durante o desenho de um quadro: {"walk": [props pisáveis], "tg": {id(token): altura}}

    def begin_frame(self):
        """Props não mudam no meio do desenho: guarda a lista de pisáveis e a altura do chão de cada token."""
        self.frame_cache = {"walk": [p for p in self.props if p.kind in WALKABLE], "tg": {},
                            "mwalk": [p for p in self.props if p.kind == "model" and p.floors],
                            "special": [p for p in self.props if p.kind in ("light", "plant", "text") or p.glow > 0 or p.link]}

    def special_props(self):
        """Só o que o desenho precisa varrer a cada quadro (luzes, plantas, textos, brilhos, links)."""
        fc = self.frame_cache
        return fc["special"] if fc is not None else self.props

    def end_frame(self):
        self.frame_cache = None

    def surfaces_at(self, x, z):
        """Alturas pisáveis (sem contar o chão em 0) neste ponto, só do que está visível."""
        out = []
        fc = self.frame_cache
        for p in (fc["walk"] if fc is not None else self.props):
            if p.kind in WALKABLE and self.is_visible(p):
                h = p.surface_at(x, z)
                if h is not None:
                    out.append(h)
        out.sort()
        return out

    def model_surfaces_at(self, x, z):
        """Alturas pisáveis que vêm do desenho de modelos com 'andares' ligado (só os visíveis)."""
        fc = self.frame_cache
        out = []
        for p in (fc["mwalk"] if fc is not None else [q for q in self.props if q.kind == "model" and q.floors]):
            if self.is_visible(p):
                out.extend(p.model_floor_at(x, z))
        return out

    def _reach(self, x, z, ref):
        """Alturas onde dá pra ficar em (x, z) vindo de `ref`: chão, relevo/escadas (STEP_UP) e pisos de modelo (degrau pequeno)."""
        cand = [self.terrain_h(x, z)] + self.surfaces_at(x, z)
        cand = [v for v in cand if v <= ref + STEP_UP + 1e-6]
        cand += [v for v in self.model_surfaces_at(x, z) if v <= ref + MODEL_STEP + 1e-6]
        return cand

    def settle_height(self, x, z, ref=0.0, hint=None):
        """Altura onde um token fica em (x, z). Com `hint` (o que o mestre clicou): a superfície mais perto dela.
        Senão: a mais alta que ele alcança a partir de `ref` (STEP_UP) — escada sobe, laje acima não."""
        if hint is not None:
            cand = [self.terrain_h(x, z)] + self.surfaces_at(x, z) + self.model_surfaces_at(x, z)
            return min(cand, key=lambda v: abs(v - hint))
        return max(self._reach(x, z, ref) or [min([self.terrain_h(x, z)] + self.surfaces_at(x, z))])

    def token_ground(self, tok):
        """Altura (y) do chão sob o token agora, mesmo no meio do deslize entre células."""
        fc = self.frame_cache
        if fc is not None:
            v = fc["tg"].get(id(tok))
            if v is not None:
                return v
        v = max(self._reach(tok.pos[0], tok.pos[1], tok.h)
                or [min([self.terrain_h(tok.pos[0], tok.pos[1])] + self.surfaces_at(tok.pos[0], tok.pos[1]))])
        if tok.attach and len(tok.seat) == 3:          # sentado: sobe até a altura do assento
            v += max(0.0, min(tok.seat[2], 4.0))
        if fc is not None:
            fc["tg"][id(tok)] = v
        return v

    def toggle_map_layer(self, key):
        self.layers_visible[key] = not self.layers_visible.get(key, True)

    def toggle_map_lock(self, key):
        if key in self.layers_locked:
            self.layers_locked[key] = not self.layers_locked[key]

    # --- terreno (relevo modelado) -------------------------------------------
    def terrain_h(self, x, z, terrain=None):
        """Altura do terreno em (x, z): triângulos entre os 4 cantos da célula (mesma divisão do desenho)."""
        t = self.terrain if terrain is None else terrain
        if not t:
            return 0.0
        ix, iz = int(math.floor(x)), int(math.floor(z))
        fx, fz = x - ix, z - iz
        h00, h10 = t.get((ix, iz), 0.0), t.get((ix + 1, iz), 0.0)
        h01, h11 = t.get((ix, iz + 1), 0.0), t.get((ix + 1, iz + 1), 0.0)
        if fx + fz <= 1.0:                       # triângulo (0,0) (1,0) (0,1)
            return h00 + (h10 - h00) * fx + (h01 - h00) * fz
        return h11 + (h01 - h11) * (1.0 - fx) + (h10 - h11) * (1.0 - fz)

    def _mark_terrain(self, x0, z0, x1, z1):
        """Marca os blocos tocados por vértices de [x0..x1] x [z0..z1] (e vizinhos, por causa das normais)."""
        self.terrain_rev += 1
        n = TERRAIN_CHUNK
        for cx in range((x0 - 1) // n, (x1 + 1) // n + 1):
            for cz in range((z0 - 1) // n, (z1 + 1) // n + 1):
                self.terrain_crev[(cx, cz)] = self.terrain_crev.get((cx, cz), 0) + 1
                if self.terrain_dirty is not None:
                    self.terrain_dirty.add((cx, cz))

    def terrain_dirty_all(self):
        self.terrain_rev += 1
        self.terrain_epoch += 1
        self.terrain_dirty = None
        n = TERRAIN_CHUNK
        ch = {}
        for (x, z), h in self.terrain.items():
            ch.setdefault((x // n, z // n), {})[(x, z)] = h
        self._tchunks = ch

    def terrain_stamp(self, x0, z0, x1, z1):
        """Muda sempre que o terreno sob o retângulo (em células) muda: serve de chave de cache."""
        n = TERRAIN_CHUNK
        tot = 0
        for cx in range(int(x0) // n - 1, int(x1) // n + 2):
            for cz in range(int(z0) // n - 1, int(z1) // n + 2):
                tot += self.terrain_crev.get((cx, cz), 0)
        return (self.terrain_epoch, tot)

    def terrain_payload(self):
        """Lista [x, z, h, x, z, h, ...] pra rede (guardada enquanto o terreno não muda)."""
        if self._tpayload[0] != self.terrain_rev:
            flat = []
            for (x, z), h in self.terrain.items():
                flat += (x, z, h)
            self._tpayload = (self.terrain_rev, flat)
        return self._tpayload[1]

    def set_terrain_payload(self, flat, color=None):
        t = {}
        try:
            for i in range(0, min(len(flat), TERRAIN_MAX_VERTS * 3) - 2, 3):
                h = _clamp(float(flat[i + 2]), *TERRAIN_RANGE)
                if abs(h) > 1e-4:
                    t[(int(flat[i]), int(flat[i + 1]))] = h
        except (TypeError, ValueError):
            t = {}
        self.terrain = t
        if color is not None:
            self.terrain_color = tuple(color)
        self.terrain_dirty_all()

    def paint_terrain(self, wx, wz, radius, mode, amount, target=0.0):
        """Pincel de terreno em (wx, wz) do mundo. mode: "up", "down", "level" (vai pra `target`, com borda suave),
        "smooth". `amount` = quanto sobe/desce (ou a força de nivelar/suavizar, 0..1). Devolve quantos cantos mudaram."""
        r = max(float(radius), 0.5)
        x0, x1 = int(math.floor(wx - r)), int(math.ceil(wx + r))
        z0, z1 = int(math.floor(wz - r)), int(math.ceil(wz + r))
        lo, hi = TERRAIN_RANGE
        t = self.terrain
        new = {}
        for ix in range(x0, x1 + 1):
            for iz in range(z0, z1 + 1):
                d = math.hypot(ix - wx, iz - wz)
                if d > r:
                    continue
                u = d / r
                w = 0.5 + 0.5 * math.cos(math.pi * u)             # 1 no centro, 0 na borda
                h = t.get((ix, iz), 0.0)
                if mode == "up":
                    h += amount * w
                elif mode == "down":
                    h -= amount * w
                elif mode == "level":
                    ww = 1.0 if u < 0.6 else 0.5 + 0.5 * math.cos(math.pi * (u - 0.6) / 0.4)   # platô com borda suave
                    h += (target - h) * min(1.0, amount) * ww
                elif mode == "smooth":
                    nb = [t.get((ix + a, iz + b), 0.0) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]
                    h += (sum(nb) / 4.0 - h) * min(1.0, amount) * w
                h = round(min(max(h, lo), hi), 3)
                if abs(h - t.get((ix, iz), 0.0)) > 1e-6:
                    new[(ix, iz)] = h
        if not new:
            return 0
        if len(t) + len(new) > TERRAIN_MAX_VERTS:
            return 0
        n = TERRAIN_CHUNK
        for k, v in new.items():
            ck = (k[0] // n, k[1] // n)
            if abs(v) < 1e-4:
                t.pop(k, None)
                self._tchunks.get(ck, {}).pop(k, None)
            else:
                t[k] = v
                self._tchunks.setdefault(ck, {})[k] = v
        self._mark_terrain(x0, z0, x1, z1)
        return len(new)

    def clear_terrain(self):
        self.terrain = {}
        self.terrain_dirty_all()

    def terrain_follow(self, old):
        """Depois de modelar: objetos que ficam em cima do chão e tokens sobem/descem junto com o terreno."""
        if old == self.terrain:
            return
        for p in self.props:
            if p.kind in STACKABLE:
                x, z = p.center()
                dh = self.terrain_h(x, z) - self.terrain_h(x, z, old)
                if abs(dh) > 1e-6:
                    p.elev = round(_clamp(p.elev + dh, -8.0, ELEV_MAX), 3)
        for tok in self.tokens:
            dh = self.terrain_h(tok.pos[0], tok.pos[1]) - self.terrain_h(tok.pos[0], tok.pos[1], old)
            if abs(dh) > 1e-6:
                tok.h = round(tok.h + dh, 3)

    def terrain_mask(self, origin, n):
        """Grade (n x n) de células cobertas pelo terreno (algum canto fora de zero)."""
        grid = np.zeros((n, n), dtype=np.uint8)
        ox, oz = origin
        for (x, z) in self.terrain:
            for cx, cz in ((x - 1, z - 1), (x, z - 1), (x - 1, z), (x, z)):
                i, j = cx - ox, cz - oz
                if 0 <= i < n and 0 <= j < n:
                    grid[j, i] = 255
        return grid

    def ground_at(self, x, z, walk=None):
        """Altura do chão em (x, z): o terreno, ou o topo do relevo/escada/rampa mais alto ali (só camadas visíveis).
        `walk` = lista já filtrada de objetos pisáveis (o raio do mouse chama isso centenas de vezes por quadro)."""
        best = self.terrain_h(x, z)
        if walk is None:
            walk = [p for p in self.props if p.kind in WALKABLE and self.is_visible(p)]
        if isinstance(walk, dict):                       # índice por célula (o raio do mouse usa)
            walk = walk.get((int(math.floor(x)), int(math.floor(z))), ())
        for p in walk:
            h = p.surface_at(x, z)
            if h is not None and h > best:
                best = h
        return best

    @staticmethod
    def _walk_index(walk):
        """célula -> peças pisáveis que podem cobri-la (com folga pras giradas)."""
        idx = {}
        for p in walk:
            x0, z0, x1, z1 = p.rect()
            m = 0
            if p.kind in ROT_KINDS and p.yaw % 360.0 > 1e-6:
                m = int(math.ceil(max(x1 - x0, z1 - z0)))
            for cx in range(int(math.floor(x0)) - m, int(math.ceil(x1)) + m):
                for cz in range(int(math.floor(z0)) - m, int(math.ceil(z1)) + m):
                    idx.setdefault((cx, cz), []).append(p)
        return idx

    def ray_ground(self, origin, direction):
        """Ponto (x, y, z) onde o raio do mouse toca o chão (relevo, escadas, andares) OU uma parede/caixa na frente
        dele: o que está escondido atrás de uma parede não é clicável. Numa parede, devolve o ponto logo em frente a
        ela, na altura da base (a célula livre ao lado); no topo, a própria célula dela (que está ocupada).
        None se não toca nada."""
        origin = np.asarray(origin, dtype=float)
        d = np.asarray(direction, dtype=float)
        g = self._ray_ground(origin, d)
        t_g = float("inf") if g is None else float(np.dot(g - origin, d))
        best, best_p = None, None
        end = g if g is not None else origin + d * 300.0
        mnx, mxx = min(origin[0], end[0]) - 1.5, max(origin[0], end[0]) + 1.5      # caixa do trecho do raio: filtra barato
        mnz, mxz = min(origin[2], end[2]) - 1.5, max(origin[2], end[2]) + 1.5
        mny = min(origin[1], end[1]) - 0.01
        for p in self.props:
            x0, z0, x1, z1 = p.rect()
            if x1 < mnx or x0 > mxx or z1 < mnz or z0 > mxz or p.elev + p.size[1] < mny:
                continue
            if not p.blocks or not self.is_visible(p):
                continue
            lo, hi = p.aabb()
            t = ray_aabb(origin, d, lo, hi)
            if t is not None and t < t_g - 1e-6 and (best is None or t < best):
                best, best_p = t, p
        if best is None:
            return g
        q = origin + d * best
        lo, hi = best_p.aabb()
        if q[1] >= hi[1] - 1e-4:                         # entrou pelo topo: a célula do próprio objeto
            return q
        q = origin + d * (best - 0.03)                   # entrou pela lateral: um passo antes, na altura da base
        q[1] = float(lo[1])
        return q

    def _ray_ground(self, origin, d):
        walk = [p for p in self.props if p.kind in WALKABLE and self.is_visible(p)]
        if not self.terrain and not walk:
            if d[1] >= -1e-9:
                return None
            t = -origin[1] / d[1]
            return None if t < 0 else origin + d * t
        # tem relevo: avança até o raio passar de "acima" pra "abaixo" da superfície e refina
        walk = self._walk_index(walk)
        prev_t, t, step = 0.0, 0.0, 0.1
        while t < 250.0:
            q = origin + d * t
            if q[1] <= self.ground_at(q[0], q[2], walk):
                lo, hi = prev_t, t
                for _ in range(14):
                    mid = (lo + hi) / 2
                    m = origin + d * mid
                    if m[1] <= self.ground_at(m[0], m[2], walk):
                        hi = mid
                    else:
                        lo = mid
                return origin + d * hi
            prev_t, t = t, t + step
            step = min(step * 1.01, 0.5)
            if q[1] < -2.0 and d[1] < 0:
                break
        if d[1] < -1e-9:
            t = -origin[1] / d[1]
            return origin + d * t if t >= 0 else None
        return None

    def pick_token(self, origin, direction):
        """Token acertado por um raio 3D (esfera em volta do token)."""
        best, best_t = None, None
        for tok in self.tokens:
            if tok.ride or not self.token_shown(tok):      # token de ser vivo 3D: no 3D quem se clica é o modelo
                continue
            if tok.fallen:        # deitado: a esfera fica rente ao chão
                center = np.array([tok.pos[0], self.token_ground(tok) + 0.12, tok.pos[1]])
                t = ray_sphere(origin, direction, center, 0.55 * max(tok.sx, tok.sy))
            else:
                center = np.array([tok.pos[0], self.token_ground(tok) + 0.55 * tok.sy, tok.pos[1]])
                t = ray_sphere(origin, direction, center, 0.55 * max(tok.sx, tok.sy))
            if t is not None and (best_t is None or t < best_t):
                best, best_t = tok, t
        return best

    def pick_prop(self, origin, direction):
        """Objeto (não-chão) mais próximo acertado por um raio 3D, só entre as camadas visíveis."""
        best, best_t = None, None
        for p in self.props:
            if p.kind in ("floor", "image") or not self.is_pickable(p):
                continue
            if p.kind == "ceiling" and origin[1] >= p.elev:   # teto só existe pra quem olha de baixo dele
                continue
            lo, hi = p.aabb()
            t = ray_aabb(origin, direction, lo, hi)
            if t is not None and (best_t is None or t < best_t):
                best, best_t = p, t
        return best

    def prop_at(self, cell):
        """Objeto no chão de uma célula (o de cima primeiro; chão por último). Só camadas visíveis."""
        found = [p for p in self._index().get(cell, ()) if self.is_pickable(p)]
        if not found:
            return None
        non_floor = [p for p in found if p.kind not in ("floor", "image", "ceiling")]
        if non_floor:
            return non_floor[-1]
        ground = sorted((p for p in found if p.kind in ("floor", "image")), key=lambda p: p.kind != "image")
        if ground:
            return ground[-1]            # chão por cima da imagem de fundo
        return found[-1]                 # sobrou só teto

    @staticmethod
    def _hit_cells(p):
        return p.cells()

    def token_near(self, x, z, radius=0.55):
        """Token mais próximo de um ponto do chão (usado pelo tabuleiro 2D)."""
        best, best_d = None, 1e9
        for tok in self.tokens:
            d = math.hypot(tok.pos[0] - x, tok.pos[1] - z)
            if d <= max(radius, 0.5 * tok.s2) and d < best_d:
                best, best_d = tok, d
        return best

    def is_night(self):
        return self.hour < 6.0 or self.hour >= 18.0

    def light_on(self, p):
        """Luz ligada de verdade: está ligada e (se o mapa usa luzes só à noite) é de noite."""
        return p.on and (not self.lights_night or self.is_night())

    def lights(self):
        return [p for p in self.props if p.kind == "light" and self.light_on(p) and self.is_visible(p)]

    def emitters(self):
        """Todas as fontes de luz: objetos Luz + qualquer objeto com brilho. [(prop, x, y, z, alcance, cor)]"""
        out = []
        for p in self.special_props():
            if not self.light_on(p) or not self.is_visible(p):
                continue
            if p.kind == "light":
                cx, cz = p.center()
                out.append((p, cx, p.elev + LIGHT_HEIGHT, cz, p.radius, p.color))
            elif p.glow > 0 and p.kind not in ("text", "image"):
                lo, hi = p.aabb()
                cx, cz = p.center()
                out.append((p, cx, float(lo[1] + 0.7 * (hi[1] - lo[1])), cz, p.glow, p.glow_color))
        return out

    def occupancy(self, origin=(-48, -48), n=96):
        """Mapa (n x n) de células que bloqueiam luz: caixas, paredes, portas fechadas."""
        grid = np.zeros((n, n), dtype=np.uint8)
        for p in self.props:
            if not p.blocks or (p.glow > 0 and p.on):      # o objeto que brilha não tampa a própria luz
                continue
            for (cx, cz) in p.cells():
                i, j = cx - origin[0], cz - origin[1]
                if 0 <= i < n and 0 <= j < n:
                    grid[j, i] = 255
        return grid

    _sig_memo = None

    def signature(self):
        """Muda sempre que algo estático do mapa muda (usado pra reconstruir geometria). Guardada enquanto nada mudar."""
        key = (Prop._rev, len(self.props), id(self.props), self.cut)
        memo = self._sig_memo
        if memo is not None and memo[0] == key:
            return memo[1]
        sig = self._signature()
        self._sig_memo = (key, sig)
        return sig

    def _signature(self):
        return (self.cut,) + tuple(
            (p.kind, p.cell, p.size, p.color, p.orient, p.open, p.double, p.swing, p.hidden, p.elev, p.glow > 0 and p.on, p.yaw, p.tex, p.bare, p.top)
            + ((p.model, p.mscale, p.yaw, p.flip) if p.model else ()) for p in self.props)

    sig_cache = None        # o App guarda aqui a assinatura do quadro: calculada uma vez só por quadro (cenas grandes)

    def current_signature(self):
        return self.sig_cache if self.sig_cache is not None else self.signature()

    # --- edição ----------------------------------------------------------
    @staticmethod
    def _span(prop):
        return (prop.elev + 0.001, prop.elev + prop.size[1])

    def add_token(self, cell, name=None, color=None, image=None, layers=None, hint=1e9):
        """hint = altura onde pôr (por padrão a superfície mais alta que está à vista na célula)."""
        cell = _cell(cell)
        h = self.settle_height(cell[0] + 0.5, cell[1] + 0.5, hint=hint)
        if self.cell_blocked(cell, h=h):
            return None
        self._counter += 1
        tok = Token(
            name=name or f"Token {self._counter}",
            color=tuple(color) if color else PALETTE[(self._counter - 1) % len(PALETTE)],
            cell=cell,
            uid=self.new_uid(),
            h=h,
        )
        for layer in layers or []:
            tok.layers.append(layer.copy())
        if image:
            tok.add_layer(image)
        self.tokens.append(tok)
        host = self.living_at(cell)
        if host is not None:          # posto em cima de um modelo vivo: passa a ser o token dele
            tok.ride = True
            host.tok_uid = tok.uid
            self.sync_alive(host)
        return tok

    def remove_token(self, tok):
        if tok in self.tokens:
            self.tokens.remove(tok)
            if tok.ride:      # apagar o token do modelo vivo só solta o vínculo: dá pra pôr outro
                for p in self.props:
                    if p.tok_uid == tok.uid:
                        p.tok_uid = 0
            for c in self.attached_to(tok):
                self.detach_token(c)

    ATTACH_K = 0.5
    _ATT_OFF = ((0.30, -0.30), (-0.30, -0.30), (0.30, 0.30), (-0.30, 0.30))

    def token_by_uid(self, uid):
        for t in self.tokens:
            if uid and t.uid == uid:
                return t
        return None

    def attached_to(self, parent):
        return [t for t in self.tokens if t.attach and t.attach == parent.uid]

    def attach_token(self, child, parent, seat=None):
        """Cola `child` em `parent`. Sem `seat`, encolhe pela metade e fica num canto; com `seat` ([dx, dz, altura] em
        casas) vira passageiro: mantém o tamanho e fica sentado naquele lugar. Não cola em si mesmo, em ride, nem em quem
        já está colado."""
        if child is parent or not parent.uid or child.ride or parent.ride or parent.attach or child.uid == parent.attach:
            return False
        if self.attached_to(child):          # quem carrega outros não pode ser carona
            return False
        if child.attach:
            self.detach_token(child)
        if seat is not None:
            child.attach_sz = []
            child.seat = [float(min(max(v, -8.0), 8.0)) for v in list(seat)[:3]]
            child.seat += [0.0] * (3 - len(child.seat))
        else:
            child.attach_sz = [child.s2, child.sx, child.sy]
            child.s2 = max(TOKEN_SCALE[0], child.s2 * self.ATTACH_K)
            child.sx = max(TOKEN_SCALE[0], child.sx * self.ATTACH_K)
            child.sy = max(TOKEN_SCALE[0], child.sy * self.ATTACH_K)
            child.seat = []
        child.attach = parent.uid
        self._follow(child, parent)
        return True

    def seat_for(self, parent):
        """Próximo lugar livre do veículo `parent`: grade de 2 colunas que cresce com o tamanho dele. Devolve [dx, dz, altura]."""
        taken = [tuple(t.seat[:2]) for t in self.attached_to(parent) if len(t.seat) == 3]
        k = max(1.0, parent.s2)
        for i in range(64):
            col, row = i % 2, i // 2
            pos = ((col - 0.5) * 0.6 * k, (row - 0.5) * 0.6 * k)
            pos = (round(pos[0], 3), round(pos[1], 3))
            if pos not in taken:
                return [pos[0], pos[1], 0.4]
        return [0.0, 0.0, 0.4]

    def sit_on_prop(self, tok, prop):
        """Senta o token num objeto 3D (cadeira, banco, trono): vai pro meio dele, na altura do assento (metade da altura
        do móvel, ou o topo se for baixo, tipo banquinho). Mover o token depois levanta ele."""
        if tok.attach:
            self.detach_token(tok)
        cx, cz = prop.center()
        h = prop.size[1]
        tok.cell = (int(math.floor(cx)), int(math.floor(cz)))
        tok.h = prop.elev + (h * 0.5 if h > 0.6 else h)
        tok.start_walk()

    def sit_token(self, child, parent):
        return self.attach_token(child, parent, seat=self.seat_for(parent))

    def detach_token(self, child):
        if not child.attach:
            return False
        if len(child.attach_sz) == 3:
            child.s2, child.sx, child.sy = child.attach_sz
        child.attach, child.attach_sz, child.seat = 0, [], []
        return True

    def _follow(self, child, parent):
        if len(child.seat) == 3:                       # passageiro: lugar definido, sem encolher
            ox, oz, k = child.seat[0], child.seat[1], 1.0
        else:
            sibs = [t for t in self.tokens if t.attach == parent.uid and len(t.seat) != 3]
            i = sibs.index(child) if child in sibs else 0
            ox, oz = self._ATT_OFF[i % 4]
            k = max(1.0, parent.s2)
        child.cell, child.h = parent.cell, parent.h
        child.pos = np.array([parent.pos[0] + ox * k, parent.pos[1] + oz * k], dtype=np.float64)
        child._from = None

    def prune_attached(self):
        """Solta quem ficou colado num token que não existe mais (ou que virou carona)."""
        ids = {t.uid for t in self.tokens}
        changed = False
        for t in self.tokens:
            if t.attach and (t.attach not in ids or self.token_by_uid(t.attach).attach):
                self.detach_token(t)
                changed = True
        return changed

    def move_token(self, tok, cell, face=True, hint=None):
        """hint = altura clicada (mestre): vai pra superfície mais perto dela, senão sobe/desce só o que alcança."""
        cell = _cell(cell)
        h = self.settle_height(cell[0] + 0.5, cell[1] + 0.5, ref=tok.h, hint=hint)
        if tok.ride:          # acompanha o modelo: quem anda é o modelo
            return False
        if self.cell_blocked(cell, ignore=tok, h=h):
            return False
        if h > tok.h + 0.3 and hint is None and self.cell_blocked(cell, ignore=tok, h=tok.h):
            return False      # subir pra cima de algo que bloquearia na altura atual (mesa, caixa) não vale
        if tok.attach:        # arrastar um token colado solta ele
            self.detach_token(tok)
        tok.h = h
        dx, dz = cell[0] - tok.cell[0], cell[1] - tok.cell[1]
        if face and (dx or dz):
            tok.yaw = math.atan2(dx, dz)  # vira pra direção do movimento
        if tok.cell != cell:
            tok.cell = cell
            tok.start_walk()
        return True

    def ceiling_elev_at(self, cell, default=2.2):
        """Altura do teto numa célula: topo da pilha de paredes (uma sobre a outra) dali ou das células vizinhas;
        sem parede alta por perto, vale a altura padrão."""
        cx, cz = _cell(cell)
        best = default
        for p in self.props:
            if p.kind != "wall" or not self.is_visible(p):
                continue
            if any(abs(c[0] - cx) <= 1 and abs(c[1] - cz) <= 1 for c in p.cells()):
                best = max(best, p.elev + p.size[1])
        return round(best, 3)

    def add_prop(self, cell, size=None, color=None, kind="box", **extra):
        """Coloca um objeto. Devolve None se não couber (objetos sólidos não entram em célula ocupada)."""
        cell = _cell(cell)
        info = KINDS[kind]
        prop = Prop(cell=cell, size=tuple(size or info["size"]), color=tuple(color or info["color"]), kind=kind)
        for k, v in extra.items():
            setattr(prop, k, v)
        if prop.kind == "door" and prop.double and prop.size[0] < 1.5 and size is None:
            prop.size = (2.0,) + tuple(prop.size[1:])
        if prop.blocks and any(self.cell_blocked(c, span=self._span(prop)) for c in prop.cells()):
            return None
        here = self._index() and self._anchor.get(cell, ())      # só quem tem âncora nesta célula
        if kind == "floor":  # um chão por célula (e por andar): o novo substitui o velho
            old = [p for p in here if p.kind == "floor" and abs(p.elev - prop.elev) < 0.01]
            if old:
                self.props = [p for p in self.props if not any(p is o for o in old)]
        elif any(p.kind == kind and abs(p.elev - prop.elev) < 0.01 for p in here):
            return None  # já tem um desses aí
        self.props.append(prop)
        self._index_add(prop)
        return prop

    def add_props_bulk(self, cells, kind="box", **extra):
        """Coloca o mesmo tipo de objeto em várias células de uma vez (ferramenta Área). Equivale a chamar
        add_prop em cada uma, mas com índices: dá conta de áreas grandes. Devolve os objetos criados."""
        info = KINDS[kind]
        stack = kind in STACKABLE and "elev" not in extra
        walk = [p for p in self.props if p.kind in WALKABLE and self.is_visible(p)] if stack else []
        solids = {}                                   # célula -> [(base, topo)] dos sólidos já no mapa
        for q in self.props:
            if q.blocks:
                span = (q.elev, q.elev + q.size[1])
                for c in q.cells():
                    solids.setdefault(c, []).append(span)
        toks = {}
        for t in self.tokens:
            toks.setdefault(t.cell, []).append(t.h)
        same = {(q.cell, round(q.elev, 2)) for q in self.props if q.kind == kind}
        made, floors = [], set()
        for cell in cells:
            cell = _cell(cell)
            prop = Prop(cell=cell, size=tuple(info["size"]), color=tuple(info["color"]), kind=kind)
            for k, v in extra.items():
                setattr(prop, k, v)
            if stack:
                prop.elev = max([self.terrain_h(cell[0] + 0.5, cell[1] + 0.5)] + [h for w in walk for h in [w.surface_at(cell[0] + 0.5, cell[1] + 0.5)]
                                         if h is not None])
            if prop.kind == "door" and prop.double and prop.size[0] < 1.5:
                prop.size = (2.0,) + tuple(prop.size[1:])
            if prop.blocks:
                lo, hi = self._span(prop)
                if any(sp[0] < hi and sp[1] > lo for c in prop.cells() for sp in solids.get(c, ())) or \
                        any(lo - 0.7 < h < hi for c in prop.cells() for h in toks.get(c, ())):
                    continue
            key = (cell, round(prop.elev, 2))
            if kind == "floor":
                floors.add(key)
            elif key in same:
                continue
            same.add(key)
            if prop.blocks:
                for c in prop.cells():
                    solids.setdefault(c, []).append((prop.elev, prop.elev + prop.size[1]))
            made.append(prop)
        if floors:                                    # um chão por célula (e por andar): o novo substitui o velho
            self.props = [q for q in self.props
                          if not (q.kind == "floor" and (q.cell, round(q.elev, 2)) in floors)]
        self.props.extend(made)
        return made

    def flood_group(self, start):
        """Objetos ligados a `start` (vizinhos pelas bordas) do mesmo tipo, andar e cor: é o que o balde pinta."""
        def same(q):
            return (q.kind == start.kind and abs(q.elev - start.elev) < 0.01 and self.is_pickable(q)
                    and all(abs(a - b) < 1e-3 for a, b in zip(q.color, start.color)))
        index = {}
        for q in self.props:
            if q is start or same(q):
                for c in q.cells():
                    index.setdefault(c, []).append(q)
        seen, order, todo = {id(start)}, [start], [start]
        while todo:
            cur = todo.pop()
            for cx, cz in cur.cells():
                for nb in ((cx + 1, cz), (cx - 1, cz), (cx, cz + 1), (cx, cz - 1)):
                    for q in index.get(nb, ()):
                        if id(q) not in seen:
                            seen.add(id(q))
                            order.append(q)
                            todo.append(q)
        return order

    def add_image(self, cell, image, px_w, px_h, ppc=50.0):
        """Mapa importado: imagem esticada no chão, `ppc` pixels por célula. Fica por baixo de tudo."""
        ppc = _clamp(float(ppc), *IMAGE_PPC)
        prop = Prop(cell=_cell(cell), size=(px_w / ppc, 0.02, px_h / ppc), color=(1.0, 1.0, 1.0), kind="image",
                    image=image, ppc=ppc, px_w=int(px_w), px_h=int(px_h))
        self.props.insert(0, prop)
        return prop

    def add_model(self, cell, path, alive=False, name=None):
        """Modelo 3D (.lmesh): cabe numa célula no começo; depois dá pra mudar tamanho, giro e altura.
        alive: ser vivo, ganha um token (chamado `name`) que acompanha o modelo, no 2D e no 3D."""
        prop = Prop(cell=_cell(cell), kind="model", model=path, color=(1.0, 1.0, 1.0))
        self.fit_model(prop)
        prop.alive = bool(alive)
        info_cells = prop.cells()
        prop.elev = max([self.terrain_h(*[c + 0.5 for c in prop.cell])] + [h for w in self.props if w.kind in WALKABLE and self.is_visible(w)
                                 for c in info_cells for h in [w.surface_at(c[0] + 0.5, c[1] + 0.5)] if h is not None])
        self.props.append(prop)
        return prop

    def fit_model(self, prop):
        """Recalcula a pegada (size) do modelo a partir de escala, giro e deitado."""
        from .images import resolve
        from . import models
        w, h, d = models.extent(resolve(prop.model), prop.flip, prop.mscale, prop.yaw, tuple(prop.stretch))
        prop.size = (max(w, 0.05), max(h, 0.05), max(d, 0.05))
        self.sync_alive(prop)

    def rider_of(self, prop):
        """Token que acompanha o modelo vivo (ou None)."""
        if prop.tok_uid:
            for t in self.tokens:
                if t.uid == prop.tok_uid and t.ride:
                    return t
        return None

    def sync_alive(self, prop, name=None):
        """Modelo vivo com token: o token fica no meio do modelo, do tamanho dele no 2D."""
        if prop.kind != "model" or not prop.alive:
            return None
        tok = self.rider_of(prop)
        if tok is None:
            return None
        cx, cz = prop.center()
        cell = (int(math.floor(cx)), int(math.floor(cz)))
        if tok.cell != cell:
            tok.cell = cell
            tok.pos = tok.target.copy()
            tok._from = None
        tok.h = prop.elev
        tok.s2 = _clamp(max(prop.size[0], prop.size[2]), *TOKEN_SCALE)
        return tok

    def living_at(self, cell):
        """Modelo vivo, ainda sem token, que cobre essa célula (ou None)."""
        for p in self.props:
            if p.kind == "model" and p.alive and self.rider_of(p) is None and cell in p.cells():
                return p
        return None

    def prune_riders(self):
        """Tira o token de quem não tem mais o modelo (apagado) e solta os que perderam o vínculo."""
        live = {p.tok_uid for p in self.props if p.kind == "model" and p.alive and p.tok_uid}
        before = len(self.tokens)
        self.tokens = [t for t in self.tokens if not t.ride or t.uid in live]
        ids = {t.uid for t in self.tokens if t.ride}
        for q in self.props:
            if q.kind == "model" and q.alive:
                if q.tok_uid and q.tok_uid not in ids:
                    q.tok_uid = 0
                self.sync_alive(q)
        return len(self.tokens) != before

    def set_image_ppc(self, prop, ppc):
        if prop.kind != "image" or not prop.px_w:
            return False
        prop.ppc = _clamp(float(ppc), *IMAGE_PPC)
        prop.size = (prop.px_w / prop.ppc, prop.size[1], prop.px_h / prop.ppc)
        return True

    def remove_prop(self, prop):
        self._drop_prop(prop)

    def remove_prop_at(self, cell):
        """Apaga o objeto de cima da célula (um por vez, assim dá pra "descascar" as camadas)."""
        p = self.prop_at(_cell(cell))
        if p is None:
            return False
        self._drop_prop(p)
        return True

    def _free_near(self, cell, ok):
        """Célula livre mais próxima de `cell` (espiral) que satisfaz ok(cell)."""
        cx, cz = cell
        for r in range(1, 6):
            ring = [(cx + dx, cz + dz) for dx in range(-r, r + 1) for dz in range(-r, r + 1)
                    if max(abs(dx), abs(dz)) == r]
            ring.sort(key=lambda c: (abs(c[0] - cx) + abs(c[1] - cz), c[1], c[0]))
            for c in ring:
                if ok(c):
                    return c
        return None

    def duplicate_token(self, tok):
        cell = self._free_near(tok.cell, lambda c: not self.cell_blocked(c))
        if cell is None:
            return None
        base = tok.name
        n = sum(1 for t in self.tokens if t.name == base or t.name.startswith(base + " "))
        new = self.add_token(cell, name=f"{base} {n + 1}", color=tok.color, layers=tok.layers, hint=tok.h)
        new.yaw = tok.yaw
        new.link = tok.link
        new.sx, new.sy, new.s2, new.h = tok.sx, tok.sy, tok.s2, tok.h
        new.walk, new.fallen = tok.walk, tok.fallen
        return new

    def duplicate_prop(self, prop):
        def ok(c):
            probe = prop.copy()
            probe.cell = c
            if probe.blocks:
                return not any(self.cell_blocked(x) for x in probe.cells())
            return not any(p.kind == prop.kind and p.cell == c and abs(p.elev - prop.elev) < 0.01 for p in self.props)

        cell = self._free_near(prop.cell, ok)
        if cell is None:
            return None
        new = prop.copy()
        new.cell = cell
        self.props.append(new)
        return new

    def resize_prop(self, prop, sx=None, sy=None, sz=None):
        """Muda o tamanho (largura, altura, profundidade). Falha se invadir célula ocupada."""
        old = prop.size
        new = (
            old[0] if sx is None or sx == old[0] else _clamp(sx, *SIZE_LIMITS["x"]),
            old[1] if sy is None or sy == old[1] else _clamp(sy, *SIZE_LIMITS["y"]),
            old[2] if sz is None or sz == old[2] else _clamp(sz, *SIZE_LIMITS["z"]),
        )
        prop.size = new
        if prop.blocks and any(self.cell_blocked(c, ignore_prop=prop, span=self._span(prop)) for c in prop.cells()):
            prop.size = old
            return False
        return True

    def merge_props(self, props):
        """Une paredes/caixas vizinhas (mesmo tipo, cor, altura e andar) em peças únicas: cada retângulo vira UM objeto
        com o tamanho todo. Devolve os objetos novos ([] se não havia o que unir)."""
        mine = [p for p in props if p in self.props and p.kind in MERGE_KINDS]
        rects, rest = merge_boxes(mine)
        if len(mine) - len(rest) < 2 or len(rects) >= len(mine) - len(rest):
            return []
        merged_ids = {id(p) for p in mine} - {id(p) for p in rest}
        links = {}
        for p in mine:
            if p.link and id(p) in merged_ids:
                links.setdefault((p.kind, tuple(p.color), round(p.elev, 3), round(p.size[1], 3), p.hidden, p.tex), p.link)
        at = min(i for i, p in enumerate(self.props) if id(p) in merged_ids)
        new = []
        for key, (x0, z0, x1, z1) in rects:
            kind, color, elev, h, hidden, tex = key
            q = Prop(cell=(int(x0), int(z0)), size=(x1 - x0, h, z1 - z0), color=tuple(color), kind=kind,
                     elev=elev, hidden=hidden, link=links.get(key, ""), tex=tex)
            new.append(q)
        keep = [p for p in self.props if id(p) not in merged_ids]
        keep[at:at] = new
        self.props = keep
        return new

    def resize_group(self, props, fn):
        """fn(prop) -> (sx, sy, sz). Aplica em todos de uma vez; se o conjunto bater em algo, volta tudo e devolve False."""
        old = [p.size for p in props]
        for p in props:
            sx, sy, sz = fn(p)
            p.size = (_clamp(sx, *SIZE_LIMITS["x"]), _clamp(sy, *SIZE_LIMITS["y"]), _clamp(sz, *SIZE_LIMITS["z"]))
        if props and not self._group_fits(props):
            for p, o in zip(props, old):
                p.size = o
            return False
        return True

    # --- edição em grupo (modo Editar) ------------------------------------
    def props_in_rect(self, x0, z0, x1, z1):
        """Objetos visíveis cujo centro cai dentro do retângulo (em coordenadas do chão)."""
        xa, xb = sorted((x0, x1))
        za, zb = sorted((z0, z1))
        out = []
        for p in self.props:
            if self.is_pickable(p) and p.kind != "image":
                cx, cz = p.center()
                if xa <= cx <= xb and za <= cz <= zb:
                    out.append(p)
        return out

    def _group_fits(self, props):
        ids = {id(p) for p in props}
        return not any(p.blocks and any(self.cell_blocked(c, ignore_ids=ids, span=self._span(p)) for c in p.cells())
                       for p in props)

    def move_group(self, props, origins, dx, dz):
        """Põe cada objeto em origem + (dx, dz). Se algo sólido bater em algo, não muda nada e devolve False."""
        old = [p.cell for p in props]
        rest = [p.kind in STACKABLE and abs(p.elev - self.ground_at(*p.center())) < 1e-3 for p in props]
        for p, o in zip(props, origins):
            p.cell = (o[0] + dx, o[1] + dz)
        if not self._group_fits(props):
            for p, c in zip(props, old):
                p.cell = c
            return False
        for p, r in zip(props, rest):   # o que estava apoiado no chão/relevo continua apoiado no novo lugar
            if r:
                p.elev = self.ground_at(*p.center())
        for p in props:
            self.sync_alive(p)
        moved = {id(p) for p in props}
        floors = {p.cell for p in props if p.kind == "floor"}
        if floors:  # um chão por célula: o que chegou substitui o que estava lá
            self.props = [p for p in self.props if not (p.kind == "floor" and p.cell in floors and id(p) not in moved)]
        return True

    def rotate_group(self, props):
        """Gira 90 graus no sentido horário (visto de cima). Um objeto só: troca largura e profundidade no lugar
        (porta: troca o lado do vão). Vários: giram juntos em volta do canto do grupo. False se não der."""
        if not props or any(p.kind == "image" for p in props):
            return False
        saved = [(p, p.cell, p.size, p.orient, p.yaw) for p in props]

        def undo():
            for p, c, sz, o, yw in saved:
                p.cell, p.size, p.orient, p.yaw = c, sz, o, yw

        def tilted(p):         # peça já girada em ângulo livre: ganha +90 no giro dela em vez de trocar largura/profundidade
            return p.kind in ROT_KINDS and p.yaw % 360.0 > 1e-6

        if len(props) == 1:
            p = props[0]
            if tilted(p):
                p.yaw = (p.yaw + 90.0) % 360.0
            elif p.kind in ("box", "wall", "floor", "relief", "slab", "ceiling", "stairs", "ramp"):
                p.size = (p.size[2], p.size[1], p.size[0])
                if p.kind in ("stairs", "ramp"):
                    p.orient = (p.orient + 1) % 4
            elif p.kind == "door":
                p.orient = 1 - p.orient
            else:
                return False
        else:
            def closed_rect(p):
                if p.kind != "door":
                    return p.rect()
                was, p.open = p.open, False
                r = p.rect()
                p.open = was
                return r

            rects = [closed_rect(p) for p in props]
            px, pz = min(r[0] for r in rects), min(r[1] for r in rects)
            new = []
            for (x0, z0, x1, z1) in rects:
                new.append((px - (z1 - pz), pz + (x0 - px), px - (z0 - pz), pz + (x1 - px)))
            sx = px - min(r[0] for r in new)
            sz = pz - min(r[1] for r in new)
            for p, (x0, z0, x1, z1) in zip(props, new):
                x0, x1, z0, z1 = x0 + sx, x1 + sx, z0 + sz, z1 + sz
                cxm, czm = (x0 + x1) / 2, (z0 + z1) / 2
                if tilted(p):
                    ox0, oz0, ox1, oz1 = [r for q, r in zip(props, rects) if q is p][0]
                    w, d = ox1 - ox0, oz1 - oz0
                    p.yaw = (p.yaw + 90.0) % 360.0
                    p.cell = (int(round(cxm - w / 2)) if w >= 1 else int(math.floor(cxm)),
                              int(round(czm - d / 2)) if d >= 1 else int(math.floor(czm)))
                elif p.kind in ("box", "wall", "floor", "relief", "slab", "ceiling", "stairs", "ramp"):
                    w, d = x1 - x0, z1 - z0
                    p.size = (w, p.size[1], d)
                    if p.kind in ("stairs", "ramp"):
                        p.orient = (p.orient + 1) % 4
                    p.cell = (int(round(x0)) if w >= 1 else int(math.floor(cxm)),
                              int(round(z0)) if d >= 1 else int(math.floor(czm)))
                elif p.kind == "door":
                    p.orient = 1 - p.orient
                    half = p.size[0] / 2 if p.size[0] > 1 else 0.5
                    if p.orient == 0:
                        p.cell = (int(round(cxm - half)), int(math.floor(czm)))
                    else:
                        p.cell = (int(math.floor(cxm)), int(round(czm - half)))
                else:
                    p.cell = (int(math.floor(cxm)), int(math.floor(czm)))
        if not self._group_fits(props):
            undo()
            return False
        for p in props:
            self.sync_alive(p)
        return True

    @staticmethod
    def copy_group(props):
        """Cópia pra área de transferência: [(dx, dz, Prop)] relativa ao canto do grupo."""
        if not props:
            return []
        bx = min(p.cell[0] for p in props)
        bz = min(p.cell[1] for p in props)
        return [(p.cell[0] - bx, p.cell[1] - bz, p.copy()) for p in props]

    def paste_spots(self, items, origin):
        """[(Prop já posicionada, cabe?)] pra mostrar a prévia da colagem em `origin`."""
        out = []
        for dx, dz, p in items:
            q = p.copy()
            q.cell = (origin[0] + dx, origin[1] + dz)
            ok = not (q.blocks and any(self.cell_blocked(c, span=self._span(q)) for c in q.cells()))
            out.append((q, ok))
        return out

    def paste_group(self, items, origin):
        """Cola o que couber. Devolve as props novas."""
        placed = []
        for q, ok in self.paste_spots(items, origin):
            if not ok:
                continue
            if q.kind == "floor":
                self.props = [p for p in self.props if not (p.kind == "floor" and p.cell == q.cell)]
            self.props.append(q)
            placed.append(q)
            if q.alive:
                self.sync_alive(q)
            if not self._group_fits([q]):  # colidiu com algo colado antes
                self.props.remove(q)
                placed.pop()
        return placed

    def array_group(self, props, mode, n, step):
        """Repete o grupo: mode "x" ou "z" em linha (a cada `step` casas) ou "ring" em círculo de raio `step`.
        n = quantas cópias (além do original). Devolve as props novas (o que couber)."""
        items = self.copy_group(props)
        if not items or n < 1:
            return []
        bx = min(p.cell[0] for p in props)
        bz = min(p.cell[1] for p in props)
        placed = []
        for i in range(1, int(n) + 1):
            if mode == "x":
                o = (bx + i * step, bz)
            elif mode == "z":
                o = (bx, bz + i * step)
            else:
                a = 2 * math.pi * i / (n + 1)
                o = (bx + int(round(step * (math.cos(a) - 1))), bz + int(round(step * math.sin(a))))
            placed += self.paste_group(items, o)
        return placed

    def dedupe_props(self):
        """Apaga peças idênticas na mesma posição (sobra uma de cada). Devolve quantas saíram."""
        import json
        seen, dup = set(), []
        for p in self.props:
            k = json.dumps(p.to_dict(), sort_keys=True)
            if k in seen:
                dup.append(p)
            else:
                seen.add(k)
        for p in dup:
            self._drop_prop(p)
        return len(dup)

    def duplicate_group(self, props):
        """Copia o grupo pro lugar livre mais perto (desloca em espiral)."""
        items = self.copy_group(props)
        if not items:
            return []
        bx = min(p.cell[0] for p in props)
        bz = min(p.cell[1] for p in props)
        for r in range(1, 12):
            for dx, dz in sorted(((x, z) for x in range(-r, r + 1) for z in range(-r, r + 1)
                                  if max(abs(x), abs(z)) == r), key=lambda d: (abs(d[0]) + abs(d[1]), d[1], d[0])):
                spots = self.paste_spots(items, (bx + dx, bz + dz))
                if all(ok for _, ok in spots):
                    return self.paste_group(items, (bx + dx, bz + dz))
        return []

    def set_door_double(self, prop, double):
        """Troca entre porta de uma folha e de duas (a dupla ocupa 2 células). False se não couber."""
        if prop.kind != "door" or prop.double == double:
            return False
        old = (prop.double, prop.size, prop.swing)
        prop.double = double
        prop.size = (2.0 if double else 1.0,) + tuple(prop.size[1:])
        if prop.blocks and any(self.cell_blocked(c, ignore_prop=prop) for c in prop.cells()):
            prop.double, prop.size, prop.swing = old
            return False
        if not double and prop.swing == 2:
            prop.swing = 0
        return True

    def cycle_door_swing(self, prop):
        """Pra onde a porta abre: frente, trás e (só dupla) cada folha pro seu lado."""
        if prop.kind != "door":
            return
        n = 3 if prop.double else 2
        prop.swing = (prop.swing + 1) % n

    def use_prop(self, prop):
        """Clique num gatilho (alavanca, botão, baú...): age em tudo que está na célula ligada. Porta abre/fecha,
        luz liga/desliga, o resto aparece/some pros jogadores (porta secreta, armadilha, ponte). Devolve o que fez."""
        t = _clean_target(prop.target)
        if not t:
            return ""
        cell = _cell(tuple(int(v) for v in t.split(",")))
        hit = [q for q in self._index().get(cell, ()) if q is not prop]
        if not hit:
            return ""
        what = ""
        for q in hit:
            if q.kind == "door":
                if self.toggle_door(q):
                    what = what or ("abriu" if q.open else "fechou")
            elif q.kind == "light" or q.glow > 0:
                q.on = not q.on
                what = what or ("acendeu" if q.on else "apagou")
            else:
                q.hidden = not q.hidden
                what = what or ("surgiu" if not q.hidden else "sumiu")
        prop.flip = 0 if prop.flip else 1                 # a alavanca vira de lado
        return what

    def toggle_door(self, prop):
        """Abre/fecha. Não fecha com alguém no meio."""
        if prop.kind != "door":
            return False
        if prop.open and any(t.cell in prop.cells() for t in self.tokens):
            return False
        prop.open = not prop.open
        return True

    # --- simulação -------------------------------------------------------
    def update(self, dt):
        k = min(1.0, dt * 12.0)
        for tok in self.tokens:
            if tok.walk > 0 and tok._from is not None:          # caminhada com tempo certo (linear)
                tok._el += dt
                f = min(1.0, tok._el / tok.walk)
                tok.pos = tok._from + (tok.target - tok._from) * f
                if f >= 1.0:
                    tok._from = None
                    tok.pos = tok.target
                continue
            delta = tok.target - tok.pos
            tok.pos = tok.pos + delta * k
            if np.linalg.norm(delta) < 1e-3:
                tok.pos = tok.target
        for tok in self.tokens:
            if tok.attach:
                par = self.token_by_uid(tok.attach)
                if par is not None and not par.attach:
                    self._follow(tok, par)

    # --- persistência ----------------------------------------------------
    def _terrain_list(self):
        c = getattr(self, "_tlist", None)
        if c is None or c[0] != self.terrain_rev:
            c = self._tlist = (self.terrain_rev, [[x, z, h] for (x, z), h in sorted(self.terrain.items())])
        return c[1]

    def to_dict(self, terrain=True):
        return {
            "version": 4,
            "hour": self.hour,
            "lights_night": self.lights_night,
            "map_layers": dict(self.layers_visible),
            "map_locks": {k: v for k, v in self.layers_locked.items() if v},
            **({"terrain": self._terrain_list()} if terrain else {}),
            "terrain_color": list(self.terrain_color),
            "tokens": [
                {
                    "name": t.name,
                    "color": list(t.color),
                    "cell": list(t.cell),
                    "yaw": t.yaw,
                    "sx": t.sx, "sy": t.sy, "s2": t.s2, "h": t.h, "uid": t.uid, "hidden": t.hidden,
                    "link": t.link, "fallen": t.fallen, "walk": t.walk, "ride": t.ride,
                    "aura": t.aura, "aura_color": list(t.aura_color), "conds": list(t.conds),
                    "attach": t.attach, "attach_sz": list(t.attach_sz), "seat": list(t.seat),
                    "layers": [
                        {"name": l.name, "front": l.front, "back": l.back, "mini": l.mini, "visible": l.visible,
                         "down": l.down}
                        for l in t.layers
                    ],
                }
                for t in self.tokens
            ],
            "props": [p.to_dict() for p in self.props],
            "drawings": [dict(d) for d in self.drawings],
        }

    @staticmethod
    def _token_from_dict(d, path_map=None):
        pm = path_map or (lambda p: p)
        tok = Token(name=d["name"], color=tuple(d["color"]), cell=_cell(d["cell"]),
                    yaw=float(d.get("yaw", 0.0)), link=str(d.get("link", "")),
                    sx=float(d.get("sx", 1.0)), sy=float(d.get("sy", 1.0)),
                    s2=float(d.get("s2", d.get("sx", 1.0))),
                    uid=int(d.get("uid", 0)), hidden=bool(d.get("hidden", False)),
                    fallen=bool(d.get("fallen", False)), ride=bool(d.get("ride", False)), walk=_clamp(float(d.get("walk", 0.0) or 0.0), 0.0, WALK_MAX),
                    h=float(d["h"]) if "h" in d else -1.0,    # -1: sala antiga, acerta depois que o mapa carregar
                    aura=_clamp(float(d.get("aura", 0.0) or 0.0), 0.0, fx.AURA_MAX),
                    aura_color=tuple(_clamp(float(c), 0.0, 1.0) for c in (list(d.get("aura_color") or [])[:3]
                                                                         if len(d.get("aura_color") or []) >= 3
                                                                         else fx.AURA_COLORS[0])),
                    conds=fx.clean_conds(d.get("conds")),
                    attach=int(d.get("attach", 0) or 0),
                    attach_sz=[float(v) for v in (d.get("attach_sz") or [])][:3] if len(d.get("attach_sz") or []) == 3 else [],
                    seat=[float(v) for v in (d.get("seat") or [])] if len(d.get("seat") or []) == 3 else [])
        tok.set_scale()
        for l in d.get("layers", []):
            tok.layers.append(Layer(
                l["name"],
                pm(l.get("front") or l.get("image", "")),  # "image" = formato da v2
                pm(l.get("back", "")),
                pm(l.get("mini", "")),
                bool(l.get("visible", True)),
                pm(l.get("down", "")),
            ))
        if d.get("image"):  # formato da v1: uma imagem só
            tok.add_layer(pm(d["image"]))
        return tok

    # --- rede: o que os jogadores enxergam ----------------------------------
    def public_dict(self):
        """Cena como os jogadores recebem: sem o que está escondido e sem links de arquivos do computador do mestre."""
        d = self.to_dict(terrain=False)
        d["terrain_rev"] = self.terrain_rev
        d["cut"] = None if self.cut == float("inf") else self.cut
        d["tokens"] = [t for t, tok in zip(d["tokens"], self.tokens) if not tok.hidden]
        d["props"] = [p for p, prop in zip(d["props"], self.props) if not prop.hidden]
        for item in d["tokens"] + d["props"]:
            if not str(item.get("link", "")).lower().startswith(("http://", "https://")):
                item["link"] = ""
            item.pop("hidden", None)
            if item.get("target"):
                item["target"] = "?"                # o jogador só precisa saber que dá pra clicar, não o que muda
        return d

    def image_paths(self, data=None):
        """Caminhos de imagem usados (por tokens e mapas) numa cena (dict público ou a própria)."""
        data = data or self.public_dict()
        out = set()
        for t in data["tokens"]:
            for l in t.get("layers", []):
                out.update(p for p in (l.get("front"), l.get("back"), l.get("mini"), l.get("down")) if p)
        out.update(p["image"] for p in data["props"] if p.get("image"))
        out.update(p["model"] for p in data["props"] if p.get("model"))
        out.update(p["tex"] for p in data["props"] if p.get("tex") and not p["tex"].startswith("@"))
        return out

    def apply_public(self, data, path_map=None):
        """Lado do jogador: atualiza a cena local com a que o mestre mandou, mantendo os mesmos objetos Token
        (assim o deslize entre células continua e a seleção não se perde)."""
        pm = path_map or (lambda p: p)
        c = data.get("cut")
        self.cut = float("inf") if c is None else float(c)
        self.hour = float(data.get("hour", self.hour))
        self.lights_night = bool(data.get("lights_night", self.lights_night))
        self.layers_visible = {k: True for k, _ in MAP_LAYERS}
        self.layers_visible.update({k: bool(v) for k, v in data.get("map_layers", {}).items() if k in self.layers_visible})
        col = data.get("terrain_color")                      # o terreno em si chega por outra mensagem (é grande)
        if col is not None and tuple(col) != tuple(self.terrain_color):
            self.terrain_color = tuple(float(c) for c in col[:3])
            self.terrain_dirty_all()
        old = {t.uid: t for t in self.tokens}
        out = []
        for d in data.get("tokens", []):
            new = self._token_from_dict(d, pm)
            cur = old.get(new.uid)
            if cur is None:
                out.append(new)
            else:
                cur.name, cur.color, cur.yaw, cur.link = new.name, new.color, new.yaw, new.link
                cur.sx, cur.sy, cur.s2, cur.layers = new.sx, new.sy, new.s2, new.layers
                cur.h = new.h
                cur.fallen, cur.walk, cur.ride = new.fallen, new.walk, new.ride
                cur.aura, cur.aura_color, cur.conds = new.aura, new.aura_color, new.conds
                cur.attach, cur.attach_sz, cur.seat = new.attach, new.attach_sz, new.seat
                if cur.cell != new.cell:
                    cur.cell = new.cell
                    cur.start_walk()
                out.append(cur)
        self.tokens = out
        self.props = []
        for d in data.get("props", []):
            prop = Prop.from_dict(d)
            prop.image = pm(prop.image) if prop.image else ""
            prop.model = pm(prop.model) if prop.model else ""
            prop.tex = pm(prop.tex) if prop.tex and not prop.tex.startswith("@") else prop.tex
            self.props.append(prop)
        self.drawings = self._load_drawings(data)

    @staticmethod
    def _load_drawings(data):
        out = []
        for d in (data.get("drawings") or [])[:fx.DRAW_MAX]:
            c = fx.clean_drawing(d)
            if c is not None:
                out.append(c)
        return out

    def new_draw_id(self):
        return max([d["id"] for d in self.drawings], default=0) + 1

    def _load_terrain(self, data):
        t = {}
        try:
            for x, z, h in data.get("terrain", [])[:TERRAIN_MAX_VERTS]:
                h = _clamp(float(h), *TERRAIN_RANGE)
                if abs(h) > 1e-4:
                    t[(int(x), int(z))] = h
            col = tuple(_clamp(float(c), 0.0, 1.0) for c in data.get("terrain_color", self.terrain_color)[:3])
            self.terrain_color = col if len(col) == 3 else self.terrain_color
        except (TypeError, ValueError):
            t = {}
        self.terrain = t
        self.terrain_dirty_all()

    def load_dict(self, data):
        self.hour = float(data.get("hour", 15.0))
        self.lights_night = bool(data.get("lights_night", False))
        self.layers_visible = {k: True for k, _ in MAP_LAYERS}
        self.layers_visible.update({k: bool(v) for k, v in data.get("map_layers", {}).items() if k in self.layers_visible})
        self.layers_locked = {k: bool(data.get("map_locks", {}).get(k, False)) for k, _ in MAP_LAYERS}
        self._load_terrain(data)
        self.tokens = [self._token_from_dict(d) for d in data.get("tokens", [])]
        seen = set()
        for tok in self.tokens:  # salas antigas não têm uid (ou repetem): numera
            if tok.uid <= 0 or tok.uid in seen:
                tok.uid = 0
            seen.add(tok.uid)
        self._uid = max([t.uid for t in self.tokens], default=0)
        for tok in self.tokens:
            if tok.uid == 0:
                tok.uid = self.new_uid()
        self.props = [Prop.from_dict(d) for d in data.get("props", [])]
        self.drawings = self._load_drawings(data)
        self._counter = len(self.tokens)
        for tok in self.tokens:
            if tok.h < 0:
                tok.h = self.settle_height(tok.cell[0] + 0.5, tok.cell[1] + 0.5)

    # --- histórico (desfazer/refazer) ---------------------------------------
    def snapshot(self):
        return self.to_dict()

    def restore(self, data):
        """Volta a um snapshot. A hora do dia e as camadas visíveis do mapa não entram no histórico."""
        hour, vis, cut, locks, ln = self.hour, dict(self.layers_visible), self.cut, dict(self.layers_locked), self.lights_night
        self.load_dict(data)
        self.hour, self.layers_visible, self.cut, self.layers_locked, self.lights_night = hour, vis, cut, locks, ln

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

    def load(self, path):
        with open(path, "r", encoding="utf-8") as f:
            self.load_dict(json.load(f))

    @staticmethod
    def demo():
        s = Scene()

        def have(rel):
            return os.path.exists(os.path.join(ROOT, rel))

        ruiva = s.add_token((0, 0), "Aventureira", color=(0.25, 0.65, 0.40))
        if have("tokens/aventureira.webp"):
            ruiva.add_layer("tokens/aventureira.webp", "Normal")
            if have("tokens/aventureira_armadura.webp"):
                ruiva.add_layer("tokens/aventureira_armadura.webp", "Armadura", visible=False)
        loiro = s.add_token((2, 1), "Mago", color=(0.35, 0.40, 0.85))
        if have("tokens/mago.webp"):
            loiro.add_layer("tokens/mago.webp", "Normal")
            if have("tokens/mago_arcano.webp"):
                loiro.add_layer("tokens/mago_arcano.webp", "Arcano", visible=False)
        s.add_token((-2, 2), "Goblin")
        s.hour = 18.8
        wood_floor = (0.42, 0.30, 0.20)
        dark, mid, light_w = (0.30, 0.19, 0.11), (0.50, 0.33, 0.19), (0.62, 0.45, 0.27)
        stone = (0.45, 0.45, 0.48)

        def rect(x0, z0, x1, z1):
            return [(x, z) for x in range(x0, x1 + 1) for z in range(z0, z1 + 1)]

        # chão: tábuas de madeira no salão, pedra atrás do balcão e junto da lareira, tapete vermelho da porta ao palco
        for x, z in rect(-8, -5, 8, 6):
            warm = 0.05 if (x + z) % 2 else 0.0
            s.add_prop((x, z), kind="floor", color=(wood_floor[0] + warm, wood_floor[1] + warm * 0.8, wood_floor[2] + warm * 0.5))
        for x, z in rect(4, -5, 8, -2) + rect(-8, -1, -7, 1):
            s.add_prop((x, z), kind="floor", color=stone)
        for z in range(-5, 4):
            s.add_prop((0, z), kind="floor", color=(0.55, 0.12, 0.12))
        # entrada: soleira de pedra e jardinzinho de fora
        for x, z in rect(-1, -8, 1, -7):
            s.add_prop((x, z), kind="floor", color=(0.40, 0.40, 0.43))
        # paredes de 2 m em volta, com a porta da frente ao norte, uma janela a cada lado e a porta da cozinha
        walls = rect(-9, -6, 9, -6) + rect(-9, 7, 9, 7) + rect(-9, -5, -9, 6) + rect(9, -5, 9, 6)
        for c in walls:
            if c in ((0, -6), (9, 3)):
                continue
            s.add_prop(c, kind="wall", size=(1.0, 2.0, 1.0), win=c in ((-5, -6), (5, -6), (-4, 7), (4, 7), (-9, 3), (9, -3)))
        s.add_prop((0, -6), kind="door", orient=0)                 # porta da frente
        s.add_prop((9, 3), kind="door", orient=1)                  # porta dos fundos
        s.add_prop((0, -5), kind="text", text="Taverna do Javali")

        # balcão em L com banquetas, prateleiras com garrafas atrás e barris
        for c in rect(3, -1, 7, -1) + [(3, 0), (3, 1)]:
            s.add_prop(c, size=(1.0, 1.0, 1.0), color=dark)
        for x in range(4, 9):
            s.add_prop((x, -5), size=(1.0, 1.7, 0.6), color=mid)                 # prateleiras
        for c in [(4, 0), (5, 0), (6, 0), (4, 2)]:
            s.add_prop(c, size=(0.5, 0.65, 0.5), color=light_w)                # banquetas
        for c in [(8, -4), (8, -3), (7, -3)]:
            s.add_prop(c, size=(0.8, 0.9, 0.8), color=(0.38, 0.24, 0.12))        # barris
        s.add_prop((-8, 4), size=(0.8, 0.9, 0.8), color=(0.38, 0.24, 0.12))
        s.add_prop((-8, 5), size=(0.8, 0.9, 0.8), color=(0.38, 0.24, 0.12))

        # lareira de pedra na parede do oeste, com a luz do fogo
        for c in [(-8, -2), (-8, -1), (-8, 1), (-8, 2)]:
            s.add_prop(c, size=(1.0, 2.0, 1.0), color=(0.40, 0.40, 0.43))
        s.add_prop((-8, 0), kind="light", color=(1.0, 0.50, 0.18))
        s.add_prop((-7, -2), size=(1.0, 0.25, 1.0), color=(0.34, 0.34, 0.37))
        s.add_prop((-7, 2), size=(1.0, 0.25, 1.0), color=(0.34, 0.34, 0.37))

        # mesas compridas de 2 casas, com bancos dos dois lados
        def mesa(x, z):
            for dx in (0, 1):
                s.add_prop((x + dx, z), size=(1.0, 0.8, 1.0), color=mid)
                s.add_prop((x + dx, z - 1), size=(0.9, 0.45, 0.5), color=light_w)
                s.add_prop((x + dx, z + 1), size=(0.9, 0.45, 0.5), color=light_w)
        for x, z in [(-6, -3), (-6, 5), (-5, 2), (3, 4), (-3, -3)]:
            mesa(x, z)
        # baús de provisões junto da porta dos fundos
        s.add_prop((7, 5), size=(1.0, 0.7, 1.0), color=(0.55, 0.38, 0.22))
        s.add_prop((7, 6), size=(1.0, 0.7, 1.0), color=(0.55, 0.38, 0.22))

        # iluminação: candelabros sem tocha pendurados no salão, tochas nas paredes, luz da lua nas janelas
        for c in [(-3, 0), (2, 3), (-4, 5)]:
            s.add_prop(c, kind="light", color=(1.0, 0.75, 0.40), bare=True, elev=1.9)
        s.add_prop((3, -5), kind="light", color=(1.0, 0.65, 0.30))
        s.add_prop((-8, 6), kind="light", color=(1.0, 0.65, 0.30))
        s.add_prop((8, 6), kind="light", color=(1.0, 0.65, 0.30))
        s.add_prop((5, 6), kind="light", color=(0.6, 0.8, 1.0), flicker=False)
        s.add_prop((-7, 6), kind="plant")
        s.add_prop((-8, -5), kind="plant", size=(1.0, 1.4, 1.0))
        # lá fora, ao lado da entrada: caixotes e uma árvore
        s.add_prop((-3, -8), size=(1.0, 0.8, 1.0), color=(0.55, 0.38, 0.22))
        s.add_prop((-3, -9), size=(0.8, 0.6, 0.8), color=(0.55, 0.38, 0.22))
        s.add_prop((3, -8), kind="plant", size=(1.4, 2.2, 1.4))
        return s

    @staticmethod
    def blank():
        """Sala vazia: só o chão liso."""
        s = Scene()
        s.hour = 15.0
        return s

    @staticmethod
    def test_map():
        """Mapa de testes: cada canto exercita uma função (portas, luzes, plantas, tokens, texto, tamanhos)."""
        s = Scene()
        s.hour = 19.0

        def have(rel):
            return os.path.exists(os.path.join(ROOT, rel))

        def sign(x, z, text, color=(1.0, 0.85, 0.35), k=1.5):
            s.add_prop((x, z), kind="text", text=text, color=color, size=(k, k, k))

        def floor(x0, z0, x1, z1, color):
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    sh = 0.04 if (x + z) % 2 else 0.0
                    s.add_prop((x, z), kind="floor", color=tuple(min(c + sh, 1.0) for c in color))

        def walls(x0, z0, x1, z1, gaps=()):
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    if (x in (x0, x1) or z in (z0, z1)) and (x, z) not in gaps:
                        s.add_prop((x, z), kind="wall")

        wood, stone, grass = (0.42, 0.30, 0.20), (0.36, 0.37, 0.40), (0.24, 0.40, 0.22)

        # A: portas (uma fechada, uma aberta, uma de lado)
        floor(-13, -6, -6, 0, wood)
        walls(-13, -6, -6, 0, gaps={(-10, -6), (-9, 0), (-6, -3), (-12, 0), (-11, 0)})
        s.add_prop((-10, -6), kind="door")
        d = s.add_prop((-9, 0), kind="door")
        d.open = True
        s.add_prop((-6, -3), kind="door", orient=1)
        s.add_prop((-12, 0), kind="door", double=True)           # porta dupla
        sign(-10, -8, "PORTAS")
        sign(-10, -2, "O abre/fecha", (0.8, 0.9, 1.0), 0.8)

        # B: luzes e sombras
        floor(-4, -6, 4, 0, stone)
        walls(-4, -6, 4, 0, gaps={(0, -3)})
        for z in range(-5, 0):
            if z != -3:
                s.add_prop((0, z), kind="wall")
        s.add_prop((0, -3), kind="door", orient=1)
        s.add_prop((-3, -5), kind="light", color=(1.0, 0.45, 0.35))
        s.add_prop((3, -1), kind="light", color=(0.6, 0.8, 1.0), flicker=False)
        s.add_prop((-2, -2), size=(1.0, 1.0, 1.0))
        s.add_prop((2, -4), size=(1.0, 0.6, 1.0))
        sign(0, -8, "LUZES E SOMBRAS")

        # C: plantas e objetos
        floor(6, -6, 13, 0, grass)
        for i, (x, z) in enumerate(((7, -5), (9, -5), (11, -5), (12, -2), (7, -1))):
            s.add_prop((x, z), kind="plant", size=(0.8 + 0.25 * i, 1.0 + 0.3 * i, 0.8 + 0.25 * i),
                       color=[(0.22, 0.55, 0.25), (0.35, 0.65, 0.22), (0.60, 0.55, 0.20),
                              (0.75, 0.35, 0.20), (0.80, 0.45, 0.60)][i])
        for i, h in enumerate((0.4, 1.0, 2.0)):
            s.add_prop((9 + i * 2, -2), size=(1.0, h, 1.0), color=(0.55, 0.38, 0.22))
        sign(9, -8, "PLANTAS E OBJETOS")

        # D: tokens, camadas e frente/costas
        floor(-13, 3, -6, 9, stone)
        r = s.add_token((-11, 6), "Aventureira", color=(0.25, 0.65, 0.40))
        if have("tokens/aventureira.webp"):
            r.add_layer("tokens/aventureira.webp", "Normal")
            if have("tokens/aventureira_armadura.webp"):
                r.add_layer("tokens/aventureira_armadura.webp", "Armadura", visible=False)
        lo = s.add_token((-9, 6), "Mago", color=(0.35, 0.40, 0.85))
        if have("tokens/mago.webp"):
            lo.add_layer("tokens/mago.webp", "Normal")
            if have("tokens/mago_arcano.webp"):
                lo.add_layer("tokens/mago_arcano.webp", "Arcano", visible=False)
        g = s.add_token((-7, 6), "Goblin com link")
        g.link = "https://www.nexustabletop.com.br"
        s.add_prop((-12, 4), kind="light")
        sign(-10, 1, "TOKENS E CAMADAS")
        sign(-10, 8, "arraste um token pra girar", (0.8, 0.9, 1.0), 0.8)

        # E: texto e links
        floor(-4, 3, 4, 9, wood)
        sign(0, 5, "Texto grande", (1.0, 0.85, 0.35), 2.5)
        sign(0, 7, "texto pequeno vermelho", (1.0, 0.45, 0.40), 0.7)
        w = s.add_prop((-3, 8), kind="wall")
        w.link = "https://www.nexustabletop.com.br"
        b = s.add_prop((3, 8), size=(1.0, 0.8, 1.0), color=(0.25, 0.42, 0.62))
        b.link = os.path.join(ROOT, "tokens")
        s.add_prop((-3, 4), kind="light", color=(0.8, 0.5, 1.0))
        sign(0, 1, "TEXTO E LINKS")

        # F: redimensionar e girar
        floor(6, 3, 13, 9, stone)
        s.add_prop((7, 4), size=(3.0, 1.0, 2.0), color=(0.55, 0.38, 0.22))
        s.add_prop((11, 4), size=(1.0, 3.0, 1.0), color=(0.5, 0.48, 0.45), kind="wall")
        s.add_prop((7, 7), size=(5.0, 1.6, 1.0), kind="wall")
        s.add_prop((13, 8), size=(0.5, 1.0, 0.5), color=(0.62, 0.25, 0.22))
        sign(9, 1, "REDIMENSIONAR")
        return s
