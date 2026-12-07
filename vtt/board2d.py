"""Tabuleiro 2D visto de cima: só grade, paredes/caixas como pegadas e os minis dos tokens.
Câmera ortográfica simples (centro + pixels por célula). x do mundo vai pra direita, z vai pra baixo."""
import math

import moderngl
import numpy as np

from .fx import icon_path
from .scene import ROT_KINDS, TERRAIN_CHUNK, merge_boxes

GRID_VS = """
#version 330
in vec2 in_pos;
out vec2 ndc;
void main() { ndc = in_pos; gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

GRID_FS = """
#version 330
uniform vec2 center;     // centro da visão (mundo x, z)
uniform vec2 half_size;  // meia largura/altura da visão, em células
uniform vec2 hover_cell;
uniform vec2 sel_cell;
in vec2 ndc;
out vec4 frag;

float grid(vec2 p, float w) {
    vec2 d = fwidth(p);
    vec2 g = abs(fract(p - 0.5) - 0.5) / max(d, vec2(1e-5));
    return 1.0 - min(min(g.x, g.y) / w, 1.0);
}

void main() {
    vec2 world = center + vec2(ndc.x * half_size.x, -ndc.y * half_size.y);
    vec2 cell = floor(world);
    float checker = mod(cell.x + cell.y, 2.0);
    vec3 col = mix(vec3(0.115, 0.122, 0.155), vec3(0.133, 0.141, 0.178), checker);
    col = mix(col, vec3(0.30, 0.32, 0.40), grid(world, 1.1) * 0.8);
    if (cell == hover_cell) col = mix(col, vec3(0.95, 0.9, 0.5), 0.22);
    if (cell == sel_cell)   col = mix(col, vec3(0.3, 0.9, 0.45), 0.30);
    frag = vec4(col, 1.0);
}
"""

BATCH_VS = """
#version 330
uniform vec2 center;
uniform vec2 half_size;
in vec2 in_pos;   // mundo (x, z)
in vec2 in_uv;
in vec4 in_col;
out vec2 uv;
out vec4 col;
void main() {
    uv = in_uv;
    col = in_col;
    gl_Position = vec4((in_pos.x - center.x) / half_size.x, -(in_pos.y - center.y) / half_size.y, 0.0, 1.0);
}
"""

BATCH_FS = """
#version 330
uniform int mode;          // 0 cor lisa | 1 textura | 2 disco | 3 anel | 4 brilho
uniform sampler2D tex;
in vec2 uv;
in vec4 col;
out vec4 frag;
void main() {
    if (mode == 1) {
        vec4 t = texture(tex, uv);   // alfa pré-multiplicado
        frag = vec4(t.rgb / max(t.a, 1e-4), t.a) * col;
    } else if (mode == 2) {
        float r = length(uv * 2.0 - 1.0);
        if (r > 1.0) discard;
        float edge = smoothstep(0.80, 0.90, r);
        frag = vec4(mix(col.rgb, col.rgb * 0.35, edge), col.a);
    } else if (mode == 3) {
        float r = length(uv * 2.0 - 1.0);
        float a = smoothstep(0.86, 0.91, r) * (1.0 - smoothstep(0.97, 1.0, r));
        if (a <= 0.01) discard;
        frag = vec4(col.rgb, a * col.a);
    } else if (mode == 4) {
        float r = length(uv * 2.0 - 1.0);
        if (r > 1.0) discard;
        float a = (1.0 - r);
        frag = vec4(col.rgb, col.a * a * a);
    } else {
        frag = col;
    }
}
"""

MAX_QUADS = 600


class Camera2D:
    def __init__(self):
        self.cx = 0.5
        self.cz = 0.0
        self.ppc = 56.0  # "pixels" (unidades de janela) por célula
        self.min_ppc = 18.0   # o app baixa isso pro mapa inteiro caber na tela
        self.max_ppc = 400.0

    def screen_to_world(self, mx, my, w, h):
        return self.cx + (mx - w / 2) / self.ppc, self.cz + (my - h / 2) / self.ppc

    def world_to_screen(self, x, z, w, h):
        return (x - self.cx) * self.ppc + w / 2, (z - self.cz) * self.ppc + h / 2

    def cell_at(self, mx, my, w, h):
        x, z = self.screen_to_world(mx, my, w, h)
        return int(math.floor(x)), int(math.floor(z))

    def pan(self, dx, dy):
        self.cx -= dx / self.ppc
        self.cz -= dy / self.ppc

    def fit_limits(self, extent, w, h):
        """extent = (x0, z0, x1, z1) do mapa. Afasta até ele inteiro caber na janela (sem passar de 18)."""
        ew, eh = max(extent[2] - extent[0], 1.0), max(extent[3] - extent[1], 1.0)
        fit = min(w / ew, h / eh) * 0.9
        self.min_ppc = max(0.4, min(18.0, fit))

    def zoom(self, amount, mx=None, my=None, w=None, h=None):
        """Zoom mantendo o ponto sob o cursor parado (se o cursor for informado)."""
        before = self.screen_to_world(mx, my, w, h) if mx is not None else None
        self.ppc = min(max(self.ppc * (1.12 ** amount), self.min_ppc), self.max_ppc)
        if before is not None:
            after = self.screen_to_world(mx, my, w, h)
            self.cx += before[0] - after[0]
            self.cz += before[1] - after[1]


def _grow(p, e):
    """Cantos girados da peça, afastados e do centro (contorno um pouco fora)."""
    x0, z0, x1, z1 = p.rect()
    cx, cz = p.center()
    hx, hz = (x1 - x0) / 2 + e, (z1 - z0) / 2 + e
    a = math.radians(p.yaw)
    c, s = math.cos(a), math.sin(a)
    return [(cx + lx * c + lz * s, cz - lx * s + lz * c) for lx, lz in ((-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz))]


class Board2D:
    def __init__(self, ctx, images):
        self.ctx = ctx
        self.images = images
        self._tcache = {}
        self._view_box = (0.0, 0.0, 0.0, 0.0)
        self.p_grid = ctx.program(vertex_shader=GRID_VS, fragment_shader=GRID_FS)
        self.p_batch = ctx.program(vertex_shader=BATCH_VS, fragment_shader=BATCH_FS)
        quad = np.array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1], dtype="f4")
        self.vb_grid = ctx.buffer(quad)
        self.vao_grid = ctx.vertex_array(self.p_grid, [(self.vb_grid, "2f", "in_pos")])
        self.vbo = ctx.buffer(reserve=MAX_QUADS * 6 * 8 * 4, dynamic=True)
        self.vao = ctx.vertex_array(self.p_batch, [(self.vbo, "2f 2f 4f", "in_pos", "in_uv", "in_col")])
        self._idx = None
        self.texts = None        # cache de textos do renderer 3D (mesma fonte nos dois modos); o App liga

    # ------------------------------------------------------------------
    @staticmethod
    def _quad(x0, z0, x1, z1, col):
        r, g, b, a = col
        return [
            (x0, z0, 0, 0, r, g, b, a), (x1, z0, 1, 0, r, g, b, a), (x1, z1, 1, 1, r, g, b, a),
            (x0, z0, 0, 0, r, g, b, a), (x1, z1, 1, 1, r, g, b, a), (x0, z1, 0, 1, r, g, b, a),
        ]

    @staticmethod
    def _tilted(p):
        return p.kind in ROT_KINDS and p.yaw % 360.0 > 1e-6

    @classmethod
    def _oquad(cls, p, m, col):
        """Pegada da peça girada (encolhida em m de cada lado) como dois triângulos. Sem giro = o retângulo normal."""
        x0, z0, x1, z1 = p.rect()
        if not cls._tilted(p):
            return cls._quad(x0 + m, z0 + m, x1 - m, z1 - m, col)
        cx, cz = p.center()
        hx, hz = max((x1 - x0) / 2 - m, 0.01), max((z1 - z0) / 2 - m, 0.01)
        a = math.radians(p.yaw)
        c, s = math.cos(a), math.sin(a)
        r, g, b, al = col
        q = [(cx + lx * c + lz * s, cz - lx * s + lz * c) for lx, lz in ((-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz))]
        v = [(x, z, 0, 0, r, g, b, al) for x, z in q]
        return [v[0], v[1], v[2], v[0], v[2], v[3]]

    @classmethod
    def _outline_poly(cls, p, e, t, col):
        """Contorno (linha de espessura t) em volta da peça, acompanhando o giro."""
        if not cls._tilted(p):
            x0, z0, x1, z1 = p.rect()
            return (cls._quad(x0 - e, z0 - e, x1 + e, z0 - e + t, col) + cls._quad(x0 - e, z1 + e - t, x1 + e, z1 + e, col)
                    + cls._quad(x0 - e, z0 - e, x0 - e + t, z1 + e, col) + cls._quad(x1 + e - t, z0 - e, x1 + e, z1 + e, col))
        pts = [(x, z) for x, z in _grow(p, e)]
        r, g, b, al = col
        out = []
        for i in range(4):
            (ax, az), (bx, bz) = pts[i], pts[(i + 1) % 4]
            dx, dz = bx - ax, bz - az
            n = math.hypot(dx, dz) or 1.0
            nx, nz = -dz / n * t / 2, dx / n * t / 2
            a1, a2, b1, b2 = (ax + nx, az + nz), (ax - nx, az - nz), (bx + nx, bz + nz), (bx - nx, bz - nz)
            vs = [(x, z, 0, 0, r, g, b, al) for x, z in (a1, b1, b2, a1, b2, a2)]
            out += vs
        return out

    def _flush(self, verts, mode, tex=None):
        step = MAX_QUADS * 6
        for i in range(0, len(verts), step):
            chunk = verts[i:i + step]
            self.vbo.write(np.array(chunk, dtype="f4").tobytes())
            self.p_batch["mode"].value = mode
            if tex is not None:
                tex.use(0)
                self.p_batch["tex"].value = 0
            self.vao.render(moderngl.TRIANGLES, vertices=len(chunk))

    @staticmethod
    def _seg(p, q, w, col):
        """Segmento de reta grosso (largura w, pontas arredondadas por uma extensão) como dois triângulos."""
        dx, dz = q[0] - p[0], q[1] - p[1]
        n = math.hypot(dx, dz) or 1e-6
        ux, uz = dx / n, dz / n
        hw = w / 2
        ax, az, bx, bz = p[0] - ux * hw, p[1] - uz * hw, q[0] + ux * hw, q[1] + uz * hw
        nx, nz = -uz * hw, ux * hw
        r, g, b, a = col
        pts = ((ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz))
        v = [(x, z, 0, 0, r, g, b, a) for x, z in pts]
        return [v[0], v[1], v[2], v[0], v[2], v[3]]

    def _draw_prims(self, prims, cam, half):
        """Régua, ping, cursores e desenhos: linhas, anéis, discos e textos (fx.py)."""
        if not prims:
            return
        x0, x1 = cam.cx - half[0] - 1, cam.cx + half[0] + 1
        z0, z1 = cam.cz - half[1] - 1, cam.cz + half[1] + 1
        minw = 2.0 / cam.ppc
        lines, rings, discs, texts = [], [], [], []
        for pr in prims:
            k = pr[0]
            if k == "line":
                pts = pr[1]
                if max(p[0] for p in pts) < x0 or min(p[0] for p in pts) > x1 or max(p[1] for p in pts) < z0 or min(p[1] for p in pts) > z1:
                    continue
                col = (*pr[2], pr[4])
                w = max(pr[3], minw)
                for a, b in zip(pts, pts[1:]):
                    lines += self._seg(a, b, w, col)
            elif k == "ring":
                (x, z), r = pr[1], pr[2]
                rings += self._quad(x - r, z - r, x + r, z + r, (*pr[3], pr[4]))
            elif k == "disc":
                (x, z), r = pr[1], max(pr[2], 3.0 / cam.ppc)
                discs += self._quad(x - r, z - r, x + r, z + r, (*pr[3], pr[4]))
            elif k == "text":
                texts.append(pr)
        if lines:
            self._flush(lines, 0)
        if rings:
            self._flush(rings, 3)
        if discs:
            self._flush(discs, 2)
        if self.texts is not None:
            for _k, (x, z), text, col in texts:
                try:
                    tex = self.texts.get(text, "")
                except Exception:
                    continue
                hh = 9.0 / cam.ppc
                hw = hh * tex.size[0] / tex.size[1]
                self._flush(self._quad(x - hw - 0.05, z - hh - 0.03, x + hw + 0.05, z + hh + 0.03, (0.03, 0.035, 0.05, 0.7)), 0)
                self._flush(self._quad(x - hw, z - hh, x + hw, z + hh, (*[min(c * 1.2 + 0.15, 1.0) for c in col], 1.0)), 1, tex)

    # ------------------------------------------------------------------
    BUCKET = 8
    BIG = 400                # objetos com mais células que isso (mapas de fundo, pisos gigantes) valem pra todo balde

    def _index(self, scene):
        """Baldes de 8x8 células com os objetos dentro. Só refaz quando a cena muda (assinatura do quadro)."""
        key = (id(scene), scene.current_signature())
        if self._idx is not None and self._idx[0] == key:
            return self._idx
        b = self.BUCKET
        buckets, big = {}, []
        for i, p in enumerate(scene.props):
            x0, z0, x1, z1 = p.rect()
            if p.kind == "light":
                r = p.radius
                cx, cz = p.center()
                x0, z0, x1, z1 = cx - r, cz - r, cx + r, cz + r
            if (x1 - x0) * (z1 - z0) > self.BIG:
                big.append(i)
                continue
            for bx in range(int(math.floor(x0 / b)), int(math.floor(x1 / b)) + 1):
                for bz in range(int(math.floor(z0 / b)), int(math.floor(z1 / b)) + 1):
                    buckets.setdefault((bx, bz), []).append(i)
        self._idx = (key, buckets, big)
        return self._idx

    def _terrain_quads(self, scene, key):
        stamp = (scene.terrain_epoch, scene.terrain_crev.get(key, 0), scene.terrain_color)
        hit = self._tcache.get(key)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        n = TERRAIN_CHUNK
        t = scene.terrain
        cells = set()
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                for (x, z) in scene._tchunks.get((key[0] + a, key[1] + b), ()):
                    for cx, cz in ((x - 1, z - 1), (x, z - 1), (x - 1, z), (x, z)):
                        if cx // n == key[0] and cz // n == key[1]:
                            cells.add((cx, cz))
        out = []
        for (cx, cz) in cells:
            h = (t.get((cx, cz), 0.0) + t.get((cx + 1, cz), 0.0) + t.get((cx, cz + 1), 0.0)
                 + t.get((cx + 1, cz + 1), 0.0)) / 4.0
            if h >= 0:
                k = min(0.45 + h * 0.12, 1.25)
                col = tuple(min(v * k * 1.35, 1.0) for v in scene.terrain_color)
            else:
                k = max(0.55 + h * 0.06, 0.2)
                col = (0.2 * k + 0.1, 0.3 * k + 0.12, 0.55 * k + 0.2)
            out += self._quad(cx, cz, cx + 1, cz + 1, (*col, 0.5))
        if len(self._tcache) > 400:
            self._tcache.clear()
        self._tcache[key] = (stamp, out)
        return out

    def _visible_props(self, scene, cam, half):
        """Objetos visíveis que tocam a janela (na ordem original). Cidade com 40 mil objetos desenha só o que se vê."""
        _key, buckets, big = self._index(scene)
        b = self.BUCKET
        x0, x1 = cam.cx - half[0] - 1, cam.cx + half[0] + 1
        z0, z1 = cam.cz - half[1] - 1, cam.cz + half[1] + 1
        nb = (int(math.floor(x1 / b)) - int(math.floor(x0 / b)) + 1) * (int(math.floor(z1 / b)) - int(math.floor(z0 / b)) + 1)
        if nb > len(buckets) + 4:                       # janela enorme (tudo afastado): varrer os baldes existentes é mais barato
            picked = {i for lst in buckets.values() for i in lst}
        else:
            picked = set()
            for bx in range(int(math.floor(x0 / b)), int(math.floor(x1 / b)) + 1):
                for bz in range(int(math.floor(z0 / b)), int(math.floor(z1 / b)) + 1):
                    picked.update(buckets.get((bx, bz), ()))
        picked.update(big)
        props = scene.props
        return [props[i] for i in sorted(picked) if i < len(props) and scene.is_visible(props[i])]

    def _visible_props_cached(self, scene, cam, half):
        """Mesma lista do _visible_props, guardada enquanto o mapa e a janela (em baldes) não mudarem."""
        b = self.BUCKET
        win = (int(math.floor((cam.cx - half[0] - 1) / b)), int(math.floor((cam.cx + half[0] + 1) / b)),
               int(math.floor((cam.cz - half[1] - 1) / b)), int(math.floor((cam.cz + half[1] + 1) / b)))
        key = (scene.current_signature(), tuple(sorted(scene.layers_visible.items())), win)
        hit = getattr(self, "_vp_cache", None)
        if hit is not None and hit[0] == key:
            return hit[1]
        out = self._visible_props(scene, cam, half)
        self._vp_cache = (key, out)
        return out

    CH2D = 32

    def _floor_verts(self, props):
        verts = []
        for p in props:
            if p.kind == "floor":
                c = tuple(v * 0.62 for v in p.color)
                verts += self._oquad(p, 0.015, (*c, 1.0))
        return verts

    def _relief_verts(self, props, scene):
        verts = []
        for p in props:
            if p.kind not in ("relief", "slab", "stairs", "ramp") or not scene.is_visible(p):
                continue
            x0, z0, x1, z1 = p.rect()
            hb = 0.55 + min(0.45, (p.elev + p.size[1]) * 0.18)
            if p.kind in ("relief", "slab"):
                verts += self._oquad(p, 0.0, (0.04, 0.04, 0.05, 1.0))
                verts += self._oquad(p, 0.03, (*(min(v * hb * 1.5, 1.0) for v in p.color), 1.0))
                continue
            dx, dz = p.ascent()
            n = p.steps() if p.kind == "stairs" else 10
            length = abs(dx) * (x1 - x0) + abs(dz) * (z1 - z0)
            for i in range(n):
                lo, hi = i * length / n, (i + 1) * length / n
                k = hb * (0.75 + 0.5 * (i + 1) / n)
                col = (*(min(v * k * 1.3, 1.0) for v in p.color), 1.0)
                if dx == 0:
                    za, zb = (z0 + lo, z0 + hi) if dz > 0 else (z1 - hi, z1 - lo)
                    verts += self._quad(x0, za, x1, zb, col)
                    if p.kind == "stairs":
                        verts += self._quad(x0, za, x1, za + 0.02, (0.04, 0.04, 0.05, 1.0))
                else:
                    xa, xb = (x0 + lo, x0 + hi) if dx > 0 else (x1 - hi, x1 - lo)
                    verts += self._quad(xa, z0, xb, z1, col)
                    if p.kind == "stairs":
                        verts += self._quad(xa, z0, xa + 0.02, z1, (0.04, 0.04, 0.05, 1.0))
            # seta de subida no meio
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            for t, wd in ((0.28, 0.07), (0.20, 0.05), (0.12, 0.03)):
                bx, bz = cx + dx * t, cz + dz * t
                verts += self._quad(bx - 0.06 - abs(dz) * wd, bz - 0.06 - abs(dx) * wd,
                                    bx + 0.06 + abs(dz) * wd, bz + 0.06 + abs(dx) * wd, (1, 1, 1, 0.55))
        return verts


    @staticmethod
    def _static_sig(p):
        return (p.kind, p.cell, p.size, p.color, p.orient, p.elev, p.hidden, p.yaw, p.double)

    def _static_update(self, scene):
        """Chão e relevo do 2D em blocos de CH2D x CH2D células, guardados em buffers da GPU. Antes cada quadro refazia
        a lista inteira em Python (milhares de lajes = quadros lentos)."""
        key = (scene.current_signature(), tuple(sorted(scene.layers_visible.items())))
        if key == getattr(self, "_s2d_key", None):
            return
        self._s2d_key = key
        n = self.CH2D
        groups = {}
        for p in scene.props:
            if p.kind in ("floor", "relief", "slab", "stairs", "ramp") and scene.is_visible(p):
                groups.setdefault((p.cell[0] // n, p.cell[1] // n), []).append(p)
        old = getattr(self, "_s2d", {})
        new = {}
        for k, props in groups.items():
            csig = tuple(self._static_sig(p) for p in props)
            prev = old.pop(k, None)
            if prev is not None and prev["sig"] == csig:
                new[k] = prev
                continue
            if prev is not None:
                self._static_free(prev)
            new[k] = {"sig": csig, "floor": self._static_buf(self._floor_verts(props)),
                      "relief": self._static_buf(self._relief_verts(props, scene))}
        for gone in old.values():
            self._static_free(gone)
        self._s2d = new

    def _static_buf(self, verts):
        if not verts:
            return None
        arr = np.array(verts, dtype="f4")
        vbo = self.ctx.buffer(arr.tobytes())
        vao = self.ctx.vertex_array(self.p_batch, [(vbo, "2f 2f 4f", "in_pos", "in_uv", "in_col")])
        return (vbo, vao, len(arr))

    @staticmethod
    def _static_free(chunk):
        for name in ("floor", "relief"):
            if chunk[name] is not None:
                chunk[name][1].release()
                chunk[name][0].release()

    def _static_draw(self, which):
        xa, za, xb, zb = self._view_box
        n = self.CH2D
        self.p_batch["mode"].value = 0
        for (kx, kz), ch in getattr(self, "_s2d", {}).items():
            if (kx + 1) * n < xa or kx * n > xb or (kz + 1) * n < za or kz * n > zb:
                continue
            buf = ch[which]
            if buf is not None:
                buf[1].render(moderngl.TRIANGLES, vertices=buf[2])

    def render(self, rect, size, cam, scene, hover=None, selected=None, sel_prop=None, outline_marks=None, show_ceilings=False):
        """rect = (x, y, w, h) em pixels do framebuffer; size = (w, h) da visão em unidades de janela."""
        ctx = self.ctx
        rect = tuple(int(v) for v in rect)
        ctx.viewport = rect
        ctx.clear(0.075, 0.08, 0.105, 1.0, viewport=rect)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

        w, h = size
        half = (w / 2.0 / cam.ppc, h / 2.0 / cam.ppc)
        far = (-99999.0, -99999.0)
        self.p_grid["center"].value = (cam.cx, cam.cz)
        self.p_grid["half_size"].value = half
        self.p_grid["hover_cell"].value = tuple(map(float, hover)) if hover is not None else far
        self.p_grid["sel_cell"].value = tuple(map(float, selected.cell)) if selected is not None else far
        self.vao_grid.render(moderngl.TRIANGLES)

        self.p_batch["center"].value = (cam.cx, cam.cz)
        self.p_batch["half_size"].value = half

        props = self._visible_props_cached(scene, cam, half)
        self._view_box = (cam.cx - half[0], cam.cz - half[1], cam.cx + half[0], cam.cz + half[1])

        # mapas importados (imagem de fundo)
        for p in props:
            if p.kind == "image" and p.image:
                tex = self.images.get(p.image)
                if tex is not None:
                    x0, z0, x1, z1 = p.rect()
                    self._flush(self._quad(x0, z0, x1, z1, (1, 1, 1, 1)), 1, tex)
        if sel_prop is not None and sel_prop.kind == "image":  # grade do VTT por cima, pra ajustar a célula
            x0, z0, x1, z1 = sel_prop.rect()
            g = (1.0, 0.35, 0.35, 0.6)
            v = []
            i = 0
            while x0 + i <= x1 + 1e-6:
                v += self._quad(x0 + i - 0.01, z0, x0 + i + 0.01, z1, g)
                i += 1
            j = 0
            while z0 + j <= z1 + 1e-6:
                v += self._quad(x0, z0 + j - 0.01, x1, z0 + j + 0.01, g)
                j += 1
            self._flush(v, 0)

        # chão: preenchimento fosco por baixo de tudo (blocos prontos na GPU: só refeitos onde algo mudou)
        self._static_update(scene)
        self._static_draw("floor")

        # terreno modelado: cada célula com a altura média dos cantos; mais claro = mais alto, azulado = depressão.
        # Só os blocos que aparecem na tela, e o desenho de cada um fica guardado até o terreno ali mudar.
        if scene.terrain and getattr(self, "show_terrain", True):
            xa, za, xb, zb = self._view_box
            n = TERRAIN_CHUNK
            tv = []
            for kx in range(int(math.floor(xa)) // n, int(math.floor(xb)) // n + 1):
                for kz in range(int(math.floor(za)) // n, int(math.floor(zb)) // n + 1):
                    tv += self._terrain_quads(scene, (kx, kz))
            self._flush(tv, 0)

        # relevo, escadas e rampas
        self._static_draw("relief")

        if show_ceilings:      # tetos: só o mestre editando enxerga, como uma sombra translúcida
            verts = []
            for p in props:
                if p.kind == "ceiling" and scene.is_visible(p):
                    x0, z0, x1, z1 = p.rect()
                    verts += self._oquad(p, 0.0, (*p.color, 0.28))
                    if self._tilted(p):
                        verts += self._outline_poly(p, -0.02, 0.04, (1.0, 0.85, 0.5, 0.6))
                        continue
                    for qx0, qz0, qx1, qz1 in ((x0, z0, x1, z0 + 0.04), (x0, z1 - 0.04, x1, z1),
                                               (x0, z0, x0 + 0.04, z1), (x1 - 0.04, z0, x1, z1)):
                        verts += self._quad(qx0, qz0, qx1, qz1, (1.0, 0.85, 0.5, 0.6))
            self._flush(verts, 0)

        # brilho das luzes ligadas
        for p in props:
            if p.kind == "light" and scene.light_on(p):
                cx, cz = p.center()
                r = p.radius
                self._flush(self._quad(cx - r, cz - r, cx + r, cz + r, (*p.color, 0.30)), 4)

        # paredes, caixas e portas: pegada no chão (borda escura + preenchimento)
        verts = []
        merged, solid = merge_boxes([q for q in props if q.kind in ("box", "wall")])
        for (kind, color, _e, _sy, _h, _t), (x0, z0, x1, z1) in merged:          # vizinhos viram uma peça só
            verts += self._quad(x0 + 0.04, z0 + 0.04, x1 - 0.04, z1 - 0.04, (0.04, 0.04, 0.05, 1.0))
            c = tuple(min(v * 1.1, 1.0) for v in color)
            verts += self._quad(x0 + 0.09, z0 + 0.09, x1 - 0.09, z1 - 0.09, (*c, 1.0))
        skip = {id(q) for q in props if q.kind in ("box", "wall")} - {id(q) for q in solid}
        for p in props:
            if id(p) in skip:
                continue
            if p.kind == "model" and p.alive and scene.rider_of(p) is not None:
                continue                       # ser vivo com token: no 2D só aparece o token, sem a caixa do modelo
            if p.kind == "door":
                c = tuple(min(v * 1.25, 1.0) for v in p.color)
                for (x0, z0, x1, z1) in p.leaf_rects():
                    verts += self._quad(x0, z0, x1, z1, (0.04, 0.04, 0.05, 1.0))
                    verts += self._quad(x0 + 0.025, z0 + 0.025, x1 - 0.025, z1 - 0.025, (*c, 1.0))
            elif p.kind in ("box", "wall", "model"):
                m = 0.04 if p.kind != "door" else 0.0
                verts += self._oquad(p, m, (0.04, 0.04, 0.05, 1.0))
                c = tuple(min(v * (1.25 if p.kind == "door" else 1.1), 1.0) for v in p.color)
                if p.win:                                      # janela: parede com tom azulado (o vão)
                    c = tuple(0.45 * v + 0.55 * t for v, t in zip(c, (0.55, 0.75, 0.95)))
                m2 = 0.09 if p.kind != "door" else 0.025
                verts += self._oquad(p, m2, (*c, 1.0))
        self._flush(verts, 0)

        # plantas e tochas: discos
        for p in props:
            if p.kind != "plant" and p.kind != "light":
                continue
            cx, cz = p.center()
            if p.kind == "plant":
                r = max(p.size[0] * 0.5, 0.2)
                self._flush(self._quad(cx - r, cz - r, cx + r, cz + r, (*p.color, 1.0)), 2)
            elif p.kind == "light" and (not p.bare or show_ceilings):
                col = p.color if scene.light_on(p) else (0.35, 0.35, 0.4)
                if p.bare:
                    col = (0.5, 0.9, 1.0)
                self._flush(self._quad(cx - 0.17, cz - 0.17, cx + 0.17, cz + 0.17, (*col, 1.0)), 2)

        # marcadores de link (bolinha azul no canto)
        marks = []
        for p in props:
            if p.link:
                x0, z0, x1, z1 = p.rect()
                marks += self._quad(x1 - 0.2, z0 + 0.02, x1 - 0.02, z0 + 0.2, (0.4, 0.7, 1.0, 1.0))
        for tok in scene.tokens:
            if tok.link:
                marks += self._quad(tok.pos[0] + 0.26, tok.pos[1] - 0.46, tok.pos[0] + 0.46, tok.pos[1] - 0.26,
                                    (0.4, 0.7, 1.0, 1.0))
        self._flush(marks, 2)

        e, t = 0.06, 0.05
        if sel_prop is not None and self._tilted(sel_prop):
            self._flush(self._outline_poly(sel_prop, e, t, (0.3, 1.0, 0.45, 1.0)), 0)
            outlines = list(outline_marks or [])
        else:
            outlines = ([(sel_prop.rect(), (0.3, 1.0, 0.45))] if sel_prop is not None else []) + list(outline_marks or [])
        if outlines:
            v = []
            for (x0, z0, x1, z1), col in outlines:
                g = (*col, 1.0)
                v += self._quad(x0 - e, z0 - e, x1 + e, z0 - e + t, g)
                v += self._quad(x0 - e, z1 + e - t, x1 + e, z1 + e, g)
                v += self._quad(x0 - e, z0 - e, x0 - e + t, z1 + e, g)
                v += self._quad(x1 + e - t, z0 - e, x1 + e, z1 + e, g)
            self._flush(v, 0)

        # auras (por baixo dos tokens): brilho suave + anel na borda
        for tok in scene.tokens:
            if tok.aura > 0 and not tok.ride:
                r = tok.aura + 0.5 * tok.s2
                px, pz = float(tok.pos[0]), float(tok.pos[1])
                self._flush(self._quad(px - r, pz - r, px + r, pz + r, (*tok.aura_color, 0.22)), 2)
                self._flush(self._quad(px - r, pz - r, px + r, pz + r, (*tok.aura_color, 0.85)), 3)

        # tokens
        for tok in scene.tokens:
            px, pz = float(tok.pos[0]), float(tok.pos[1])
            if not tok.layers:  # sem imagens: disco colorido
                self._flush(self._quad(px - 0.42 * tok.s2, pz - 0.42 * tok.s2, px + 0.42 * tok.s2, pz + 0.42 * tok.s2,
                                       (*tok.color, 0.4 if tok.hidden else 1.0)), 2)
            else:
                drew = False
                for layer in tok.layers:
                    if not layer.visible:
                        continue
                    tex = self.images.get(layer.down if (tok.fallen and layer.down) else layer.mini_image)
                    if tex is None:
                        continue
                    aspect = tex.size[0] / tex.size[1]
                    hw, hh = (0.46, 0.46 / aspect) if aspect > 1.0 else (0.46 * aspect, 0.46)
                    hw, hh = hw * tok.s2, hh * tok.s2  # 2D mostra só a pegada (largura); a altura é coisa do 3D
                    alpha = 0.4 if tok.hidden else (0.55 if tok.fallen else 1)   # caído: esmaecido
                    self._flush(self._quad(px - hw, pz - hh, px + hw, pz + hh, (1, 1, 1, alpha)),
                                1, tex)
                    drew = True
                if not drew:  # token escondido (todas as camadas ocultas): só um anel fraco
                    self._flush(self._quad(px - 0.4 * tok.s2, pz - 0.4 * tok.s2, px + 0.4 * tok.s2, pz + 0.4 * tok.s2,
                                           (0.8, 0.8, 0.9, 0.35)), 3)
            # marcador da direção que o token encara
            fx, fz = tok.facing
            nx, nz = px + fx * 0.5 * tok.s2, pz + fz * 0.5 * tok.s2
            nub = self._quad(nx - 0.095, nz - 0.095, nx + 0.095, nz + 0.095, (0.03, 0.03, 0.04, 0.9))
            nub += self._quad(nx - 0.06, nz - 0.06, nx + 0.06, nz + 0.06, (0.95, 0.95, 0.98, 1.0))
            self._flush(nub, 2)
            if tok.conds:                                  # ícones das condições, em fila por cima do token
                n = len(tok.conds)
                size = min(0.30 * max(tok.s2, 0.8), 0.42)
                row = min(n, 4)
                for i, cid in enumerate(tok.conds):
                    tex = self.images.get(icon_path(cid))
                    if tex is None:
                        continue
                    cx = px - (row * size) / 2 + (i % row) * size + size / 2
                    cz = pz - 0.48 * tok.s2 - size / 2 - (i // row) * size
                    self._flush(self._quad(cx - size / 2, cz - size / 2, cx + size / 2, cz + size / 2, (1, 1, 1, 1)),
                                1, tex)

        # textos do mapa: a mesma imagem de texto (e fonte) do 3D, com um fundo escuro e tamanho mínimo legível
        if self.texts is not None:
            for p in props:
                if p.kind != "text" or not p.text.strip():
                    continue
                try:
                    tex = self.texts.get(p.text, p.font)
                except Exception:
                    continue
                cx, cz = p.center()
                hh = max(0.26 * p.size[0], 8.0 / cam.ppc)
                hw = hh * tex.size[0] / tex.size[1]
                self._flush(self._quad(cx - hw - 0.08, cz - hh - 0.04, cx + hw + 0.08, cz + hh + 0.04,
                                       (0.03, 0.035, 0.05, 0.62)), 0)
                self._flush(self._quad(cx - hw, cz - hh, cx + hw, cz + hh, (*p.color, 0.4 if p.hidden else 1.0)), 1, tex)

        if selected is not None:
            sx, sz = float(selected.pos[0]), float(selected.pos[1])
            self._flush(self._quad(sx - 0.58 * selected.s2, sz - 0.58 * selected.s2, sx + 0.58 * selected.s2,
                                   sz + 0.58 * selected.s2, (0.3, 1.0, 0.45, 1.0)), 3)

        self._draw_prims(scene.fx_prims, cam, half)

        ctx.disable(moderngl.BLEND)
        ctx.enable(moderngl.DEPTH_TEST)
