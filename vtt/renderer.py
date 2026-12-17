"""Renderizador OpenGL 3.3 (moderngl). Recebe um contexto já criado, então funciona
com janela (GLFW) ou offscreen (testes)."""
import math
import os
import random

import moderngl
import numpy as np

from .fx import icon_path
from . import models
from .images import ImageCache, TextCache, resolve
from .scene import LIGHT_HEIGHT, ROT_KINDS, TEX_KINDS, TEXT_HEIGHT, TERRAIN_CHUNK, merge_boxes
from . import textures as texlib

# ----------------------------------------------------------------------------
# Shaders
# ----------------------------------------------------------------------------
MAX_LIGHTS = 8
IMAGE_Y = 0.03   # altura do mapa importado: abaixo do topo do chão (0.05)
OCC_ORIGIN = (-48, -48)
OCC_N = 96
TERR_N = 256            # lado (em células) da máscara que esconde o chão liso onde há terreno

# luzes pontuais com sombra barata: marcha na grade de células que bloqueiam (textura "occ")
LIGHTS_GLSL = """
#define MAXL 8
uniform int n_lights;
uniform vec4 l_pos[MAXL];   // xyz = posição, w = alcance
uniform vec4 l_col[MAXL];   // rgb já com intensidade
uniform sampler2D occ;
uniform vec2 occ_origin;
uniform float occ_n;

float blocked_between(vec2 a, vec2 b) {
    for (int i = 1; i < 12; i++) {
        vec2 p = mix(a, b, float(i) / 12.0);
        ivec2 c = ivec2(floor(p - occ_origin));
        if (c.x >= 0 && c.y >= 0 && c.x < int(occ_n) && c.y < int(occ_n))
            if (texelFetch(occ, c, 0).r > 0.5) return 1.0;
    }
    return 0.0;
}

// mode: 0 = billboard (sem normal) | 1 = face de caixa | 2 = chão
vec3 point_lights(vec3 pos, vec3 n, int mode) {
    vec3 acc = vec3(0.0);
    for (int i = 0; i < n_lights; i++) {
        vec3 d = l_pos[i].xyz - pos;
        float dist = length(d);
        float r = l_pos[i].w;
        if (dist >= r) continue;
        float att = 1.0 - dist / r;
        att *= att;
        float ndl = 1.0;
        if (mode > 0) ndl = max(dot(n, d / max(dist, 1e-4)), 0.0);
        if (ndl <= 0.0) continue;
        bool check = (mode == 2) || (mode == 0) || (mode == 1 && n.y < 0.5);
        if (check && blocked_between(pos.xz + n.xz * 0.12, l_pos[i].xz) > 0.5) continue;
        acc += l_col[i].rgb * att * ndl;
    }
    return acc;
}
"""

GROUND_VS = """
#version 330
uniform mat4 vp;
in vec3 in_pos;
out vec3 world;
void main() {
    world = in_pos;
    gl_Position = vp * vec4(in_pos, 1.0);
}
"""

DRAPE_VS = """
#version 330
uniform mat4 vp;
in vec3 in_pos;
in vec2 in_uv;
out vec2 uv;
out vec3 world;
void main() {
    uv = in_uv;
    world = in_pos;
    gl_Position = vp * vec4(in_pos, 1.0);
}
"""

TERR_VS = """
#version 330
uniform mat4 vp;
in vec3 in_pos;
in vec3 in_normal;
in vec3 in_color;
out vec3 world;
out vec3 nrm;
out vec3 vcol;
void main() {
    world = in_pos;
    nrm = in_normal;
    vcol = in_color;
    gl_Position = vp * vec4(in_pos, 1.0);
}
"""

GROUND_FS = """
#version 330
uniform vec3 cam_pos;
uniform vec3 ambient;
uniform vec3 light_dir;
uniform vec3 light_color;
uniform vec3 fog_color;
uniform float fog_density;
uniform vec2 hover_cell;   // célula sob o mouse (-99999 se nenhuma)
uniform vec2 sel_cell;     // célula do token selecionado
in vec3 world;
out vec4 frag;
""" + LIGHTS_GLSL + """
float grid(vec2 p, float w) {
    vec2 d = fwidth(p);
    vec2 g = abs(fract(p - 0.5) - 0.5) / max(d, vec2(1e-5));
    return 1.0 - min(min(g.x, g.y) / w, 1.0);
}

void main() {
    vec2 cell = floor(world.xz);
    float checker = mod(cell.x + cell.y, 2.0);
    vec3 base = mix(vec3(0.36, 0.34, 0.32), vec3(0.40, 0.38, 0.35), checker);

    float g = grid(world.xz, 1.2);
    base = mix(base, vec3(0.12, 0.11, 0.10), g * 0.55);

    if (cell == hover_cell) base = mix(base, vec3(0.9, 0.9, 0.5), 0.35);
    if (cell == sel_cell)   base = mix(base, vec3(0.3, 0.9, 0.4), 0.45);

    vec3 lit = base * (ambient + light_color * max(light_dir.y, 0.0))
             + base * point_lights(world, vec3(0.0, 1.0, 0.0), 2) * 1.5;

    float dist = length(world - cam_pos);
    float fog = 1.0 - exp(-dist * dist * fog_density);
    frag = vec4(mix(lit, fog_color, clamp(fog, 0.0, 1.0)), 1.0);
}
"""

GROUND_FS = GROUND_FS.replace("in vec3 world;", """in vec3 world;
uniform sampler2D terr_mask;
uniform vec2 terr_origin;
uniform float terr_n;""", 1).replace("void main() {", """void main() {
    if (terr_n > 0.0) {
        ivec2 tc = ivec2(floor(world.xz - terr_origin));
        if (tc.x >= 0 && tc.y >= 0 && tc.x < int(terr_n) && tc.y < int(terr_n)
            && texelFetch(terr_mask, tc, 0).r > 0.5) discard;
    }""", 1)

# o terreno usa o mesmo desenho do chão (quadriculado, grade, hover), só que inclinado e com a cor do terreno
TERR_FS = GROUND_FS.replace("in vec3 world;", "in vec3 world;\nin vec3 nrm;\nin vec3 vcol;", 1)
TERR_FS = TERR_FS.split("    if (terr_n > 0.0) {")[0] + "    vec3 N = normalize(nrm);" + TERR_FS.split("discard;\n    }", 1)[1]
TERR_FS = TERR_FS.replace("vec3 base = mix(vec3(0.36, 0.34, 0.32), vec3(0.40, 0.38, 0.35), checker);",
                          "vec3 base = vcol * mix(0.94, 1.04, checker);")
TERR_FS = TERR_FS.replace("max(light_dir.y, 0.0)", "max(dot(N, light_dir), 0.0)").replace("vec3(0.0, 1.0, 0.0), 2)", "N, 2)")

BOX_VS = """
#version 330
uniform mat4 vp;
in vec3 in_pos;
in vec3 in_normal;
in vec3 in_color;
in vec3 in_uvt;      // u, v (em células) e camada da textura (-1 = cor lisa)
out vec3 world;
out vec3 normal;
out vec3 vcol;
out vec3 uvt;
void main() {
    world = in_pos;
    normal = in_normal;
    vcol = in_color;
    uvt = in_uvt;
    gl_Position = vp * vec4(in_pos, 1.0);
}
"""

BOX_FS = """
#version 330
uniform vec3 cam_pos;
uniform vec3 ambient;
uniform vec3 light_dir;
uniform vec3 light_color;
uniform vec3 fog_color;
uniform float fog_density;
in vec3 world;
in vec3 normal;
in vec3 vcol;
in vec3 uvt;
uniform sampler2DArray tex_arr;
out vec4 frag;
""" + LIGHTS_GLSL + """
void main() {
    vec3 n = normalize(normal);
    float ndl = max(dot(n, light_dir), 0.0);
    vec3 base = vcol;
    if (uvt.z > -0.5) {
        vec3 t = texture(tex_arr, vec3(uvt.xy, floor(uvt.z + 0.5))).rgb;
        base = t * mix(vec3(1.0), vcol * 1.7, 0.45);
    }
    vec3 lit = base * (ambient + light_color * ndl + point_lights(world, n, 1) * 1.5);
    float dist = length(world - cam_pos);
    float fog = 1.0 - exp(-dist * dist * fog_density);
    frag = vec4(mix(lit, fog_color, clamp(fog, 0.0, 1.0)), 1.0);
}
"""

# Quad genérico: serve para billboards (tokens, plantas, textos), sombra (blob), anéis e contornos.
QUAD_VS = """
#version 330
uniform mat4 vp;
uniform vec3 origin;
uniform vec3 axis_x;
uniform vec3 axis_y;
in vec2 in_uv;   // -1..1
out vec2 uv;
out vec3 world;
void main() {
    uv = in_uv;
    vec3 w = origin + axis_x * in_uv.x + axis_y * in_uv.y;
    world = w;
    gl_Position = vp * vec4(w, 1.0);
}
"""

TOKEN_FS = """
#version 330
uniform vec3 color;
uniform vec3 tint;
uniform vec3 cam_pos;
uniform vec3 fog_color;
uniform float fog_density;
uniform int use_tex;     // 0 peão | 1 textura | 2 planta | 3 brilho
uniform float glow;
uniform float fade;      // 1 normal | menos = esmaecido (escondido dos jogadores)
uniform sampler2D tex;
in vec2 uv;      // x -1..1 ; y -1..1 (y=-1 pé, y=1 topo)
in vec3 world;
out vec4 frag;
""" + LIGHTS_GLSL + """
float sd_capsule(vec2 p, vec2 a, vec2 b, float r) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
    return length(pa - ba * h) - r;
}

void main() {
    vec3 col;
    float alpha;
    bool lit_it = true;
    if (use_tex == 1) {
        // textura com alfa pré-multiplicado (sem halo nas bordas); desfaz antes de misturar
        vec4 t = texture(tex, vec2(uv.x * 0.5 + 0.5, 1.0 - (uv.y * 0.5 + 0.5)));
        if (t.a < 0.02) discard;
        col = (t.rgb / max(t.a, 1e-4));
        alpha = t.a;
    } else if (use_tex == 2) {
        // planta: copa redonda + tronco
        float crown = length(vec2(uv.x, (uv.y - 0.30) * 1.1)) - 0.72;
        bool trunk = abs(uv.x) < 0.10 && uv.y < 0.0;
        if (crown > 0.0 && !trunk) discard;
        float n = fract(sin(dot(floor(uv * 7.0), vec2(12.9898, 78.233))) * 43758.5453);
        vec3 leaf = color * (0.60 + 0.45 * (uv.y * 0.5 + 0.5)) * (0.85 + 0.30 * n);
        leaf = mix(leaf, leaf * 0.5, smoothstep(-0.14, 0.0, crown));
        col = crown <= 0.0 ? leaf : vec3(0.30, 0.19, 0.10);
        alpha = 1.0;
    } else if (use_tex == 3) {
        float r = length(uv);
        if (r > 1.0) discard;
        float a = (1.0 - r);
        col = color;
        alpha = a * a * glow;
        lit_it = false;
    } else {
        // peão: corpo (cápsula) + cabeça
        float body = sd_capsule(uv, vec2(0.0, -0.55), vec2(0.0, 0.05), 0.42);
        float head = length(uv - vec2(0.0, 0.58)) - 0.30;
        float d = min(body, head);
        if (d > 0.0) discard;
        float edge = smoothstep(-0.10, 0.0, d);
        float shade = 0.75 + 0.25 * (uv.x * -0.5 + 0.5);
        col = color * shade;
        col = mix(col, col * 0.35, edge);
        alpha = 1.0;
    }
    if (lit_it) {
        col = col * (tint + point_lights(vec3(world.x, 0.6, world.z), vec3(0.0), 0) * 1.3);
    }
    float dist = length(world - cam_pos);
    float fog = 1.0 - exp(-dist * dist * fog_density);
    frag = vec4(mix(col, fog_color, clamp(fog, 0.0, 1.0) * (lit_it ? 1.0 : 0.5)), alpha * fade);
}
"""

BLOB_FS = """
#version 330
in vec2 uv;
out vec4 frag;
void main() {
    float r = length(uv);
    if (r > 1.0) discard;
    frag = vec4(0.0, 0.0, 0.0, 0.45 * (1.0 - r * r));
}
"""

RING_FS = """
#version 330
uniform vec3 color;
in vec2 uv;
out vec4 frag;
void main() {
    float r = length(uv);
    float a = smoothstep(0.78, 0.84, r) * (1.0 - smoothstep(0.92, 1.0, r));
    if (a <= 0.01) discard;
    frag = vec4(color, a);
}
"""

SEL_FS = """
#version 330
uniform vec3 color;
in vec2 uv;
out vec4 frag;
void main() {
    float m = max(abs(uv.x), abs(uv.y));
    float w = fwidth(m) * 2.6;
    float a = 1.0 - smoothstep(w * 0.5, w * 1.4, 1.0 - m);
    if (a <= 0.02) discard;
    frag = vec4(color, a * 0.95);
}
"""

FILL_FS = """
#version 330
uniform vec3 color;
uniform float alpha;
in vec2 uv;
out vec4 frag;
void main() { frag = vec4(color, alpha); }
"""

ARROW_FS = """
#version 330
uniform vec3 color;
in vec2 uv;
out vec4 frag;
void main() {
    float w = (1.0 - uv.y) * 0.5;       // triângulo apontando pra +y
    if (abs(uv.x) > w) discard;
    float edge = smoothstep(0.0, 0.18, w - abs(uv.x));
    frag = vec4(mix(color * 0.35, color, edge), 0.92);
}
"""

RAIN_VS = """
#version 330
uniform mat4 vp;
uniform vec3 center;
uniform float time;
uniform float strength;
uniform float speed;
uniform float wind;
uniform vec2 streak;   // deslocamento da ponta (x, y)
uniform float H;
in vec3 in_pos;     // offset dentro da caixa
in float in_end;    // 0 = começo do risco, 1 = ponta
out float a;
void main() {
    float y = mod(in_pos.y - time * speed, H);
    float x = mod(in_pos.x + time * wind + 22.0, 44.0) - 22.0;
    vec3 p = vec3(center.x + x, y, center.z + in_pos.z);
    p.x += in_end * streak.x; p.y += in_end * streak.y;
    a = strength * (1.0 - in_end * 0.6);
    gl_Position = vp * vec4(p, 1.0);
}
"""

RAIN_FS = """
#version 330
uniform vec3 color;
uniform float base_alpha;
in float a;
out vec4 frag;
void main() { frag = vec4(color, base_alpha * a); }
"""

SNOW_VS = """
#version 330
uniform mat4 vp;
uniform vec3 center;
uniform float time;
uniform float strength;
uniform float fall;     // velocidade de queda (negativa = sobe)
uniform float wob;      // balanço lateral
uniform float H;
uniform float psize;
uniform float glow;     // 1 = pisca como brasa/vagalume
uniform float spread;
in vec3 in_pos;
out float a;
out float tw;
void main() {
    float y = mod(in_pos.y - time * fall, H);
    vec3 p = vec3(center.x + in_pos.x * spread + sin(time * 0.7 + in_pos.z * 1.3) * wob,
                  y + sin(time * 0.9 + in_pos.x * 2.1) * 0.35 * glow * wob,
                  center.z + in_pos.z * spread + cos(time * 0.5 + in_pos.x * 1.1) * wob);
    vec4 c = vp * vec4(p, 1.0);
    gl_Position = c;
    gl_PointSize = clamp(psize / max(c.w, 1.0), 2.0, 16.0);
    a = strength;
    tw = glow > 0.5 ? 0.35 + 0.65 * (0.5 + 0.5 * sin(time * 2.3 + in_pos.x * 3.7 + in_pos.z * 1.9)) : 1.0;
}
"""

SNOW_FS = """
#version 330
uniform vec3 color;
in float a;
in float tw;
out vec4 frag;
void main() {
    float r = length(gl_PointCoord - 0.5) * 2.0;
    if (r > 1.0) discard;
    frag = vec4(color, 0.9 * a * tw * (1.0 - r * r));
}
"""

BLIT_VS = """
#version 330
out vec2 uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = p;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""
BLIT_FS = """
#version 330
uniform sampler2D tex;
in vec2 uv;
out vec4 f;
void main() { f = vec4(texture(tex, uv).rgb, 1.0); }
"""

SKY_VS = """
#version 330
in vec2 in_pos;
out vec2 p;
void main() { p = in_pos; gl_Position = vec4(in_pos, 0.9999, 1.0); }
"""

SKY_FS = """
#version 330
uniform vec3 top;
uniform vec3 horizon;
uniform float aurora;
uniform float blood;
uniform float aspect;
uniform float time;
in vec2 p;
out vec4 frag;
void main() {
    float t = clamp(p.y * 0.5 + 0.5, 0.0, 1.0);
    vec3 c = mix(horizon, top, pow(t, 0.8));
    if (aurora > 0.01) {
        vec3 acc = vec3(0.0);
        for (int i = 0; i < 3; i++) {
            float fi = float(i);
            float x = p.x * 2.4 + fi * 1.7 + time * 0.05 * (1.0 + fi * 0.3);
            float base = 0.05 + 0.12 * fi + 0.12 * sin(x * 1.1 + time * 0.20 + fi) + 0.06 * sin(x * 2.7 - time * 0.31);
            float yy = p.y - base;
            float curtain = smoothstep(-0.03, 0.02, yy) * exp(-yy * 3.2);
            float rays = 0.55 + 0.45 * sin(x * 13.0 + sin(x * 2.3 + time * 0.4) * 3.0);
            vec3 col = mix(vec3(0.15, 1.0, 0.55), vec3(0.55, 0.3, 1.0), clamp(yy * 2.2, 0.0, 1.0));
            acc += col * curtain * rays * (0.60 - 0.12 * fi);
        }
        c += acc * aurora * 0.9;
    }
    if (blood > 0.01) {      // Lua de Sangue: disco enorme, crateras suaves e um halo vermelho que pulsa devagar
        vec2 q = vec2((p.x - 0.30) * aspect, p.y - 0.42);
        float d = length(q);
        float pulse = 0.92 + 0.08 * sin(time * 0.6);
        float halo = exp(-d * 2.6) * 0.55 * pulse;
        float disc = smoothstep(0.34, 0.325, d);
        float crater = 0.5 + 0.5 * sin(q.x * 23.0 + sin(q.y * 17.0)) * sin(q.y * 19.0 - q.x * 7.0);
        vec3 moon = mix(vec3(0.55, 0.03, 0.03), vec3(0.95, 0.12, 0.08), crater * 0.6 + 0.2 * (1.0 - d / 0.34));
        c += vec3(0.8, 0.05, 0.04) * halo * blood;
        c = mix(c, moon, disc * blood);
    }
    frag = vec4(c, 1.0);
}
"""


def _cube():
    """Cubo unitário (base em y=0, centro em x/z=0) com normais por face."""
    faces = [
        # normal, 4 vértices
        ((0, 0, 1), [(-.5, 0, .5), (.5, 0, .5), (.5, 1, .5), (-.5, 1, .5)]),
        ((0, 0, -1), [(.5, 0, -.5), (-.5, 0, -.5), (-.5, 1, -.5), (.5, 1, -.5)]),
        ((1, 0, 0), [(.5, 0, .5), (.5, 0, -.5), (.5, 1, -.5), (.5, 1, .5)]),
        ((-1, 0, 0), [(-.5, 0, -.5), (-.5, 0, .5), (-.5, 1, .5), (-.5, 1, -.5)]),
        ((0, 1, 0), [(-.5, 1, .5), (.5, 1, .5), (.5, 1, -.5), (-.5, 1, -.5)]),
        ((0, -1, 0), [(-.5, 0, -.5), (.5, 0, -.5), (.5, 0, .5), (-.5, 0, .5)]),
    ]
    data = []
    for n, vs in faces:
        for i in (0, 1, 2, 0, 2, 3):
            data.extend(vs[i])
            data.extend(n)
    return np.array(data, dtype="f4")


BROWN = (0.30, 0.20, 0.12)


def _pad_uvt(m):
    """(n, 9) -> (n, 12): sem textura (camada -1)."""
    out = np.zeros((len(m), 12), dtype="f4")
    out[:, :9] = m
    out[:, 11] = -1.0
    return out


def _model_pos(p):
    cx, cz = p.center()
    return cx, p.elev, cz


def _static_boxes(p):
    """Caixas (cx, y0, cz, sx, sy, sz, cor) que compõem um objeto fixo do mapa."""
    cx, cz = p.center()
    x0, z0, x1, z1 = p.rect()
    w, d = x1 - x0, z1 - z0
    e = p.elev
    if p.kind == "box":
        return [(cx, e, cz, w * 0.96, p.size[1], d * 0.96, p.color)]
    if p.kind == "wall" and p.win:       # janela: peitoril embaixo e verga em cima, vão no meio
        H = p.size[1]
        sill, top = H * 0.38, H * 0.78
        return [(cx, e, cz, w * 0.98, sill, d * 0.98, p.color),
                (cx, e + top, cz, w * 0.98, H - top, d * 0.98, p.color)]
    if p.kind == "wall":
        return [(cx, e, cz, w * 0.98, p.size[1], d * 0.98, p.color)]
    if p.kind == "floor":
        return [(cx, e, cz, w * 0.97, p.size[1], d * 0.97, p.color)]
    if p.kind in ("relief", "slab"):
        return [(cx, e, cz, w * 0.995, p.size[1], d * 0.995, p.color)]
    if p.kind == "ceiling":
        return [(cx, e, cz, w * 0.995, p.size[1], d * 0.995, p.color)]
    if p.kind == "stairs":
        dx, dz = p.ascent()
        n = p.steps()
        out = []
        length = abs(dx) * w + abs(dz) * d
        for i in range(n):
            lo, hi = i * length / n, (i + 1) * length / n
            h = p.size[1] * (i + 1) / n
            shade = 0.9 + 0.1 * (i % 2)                    # degraus alternam o tom: dá pra contar
            col = tuple(c * shade for c in p.color)
            if dx == 0:
                zs = (z0 + lo, z0 + hi) if dz > 0 else (z1 - hi, z1 - lo)
                out.append((cx, e, (zs[0] + zs[1]) / 2, w * 0.995, h, zs[1] - zs[0], col))
            else:
                xs = (x0 + lo, x0 + hi) if dx > 0 else (x1 - hi, x1 - lo)
                out.append(((xs[0] + xs[1]) / 2, e, cz, xs[1] - xs[0], h, d * 0.995, col))
        return out
    if p.kind == "door":  # uma caixa por folha (a dupla tem duas)
        return [((r[0] + r[2]) / 2, e, (r[1] + r[3]) / 2, r[2] - r[0], p.size[1], r[3] - r[1], p.color)
                for r in p.leaf_rects()]
    if p.kind == "light" and p.bare:
        return []
    if p.kind == "light":
        return [(cx, e, cz, 0.09, 0.95, 0.09, BROWN), (cx, e + 0.95, cz, 0.22, 0.10, 0.22, (0.22, 0.16, 0.11))]
    return []


def _ramp_mesh(p):
    """Cunha (prisma triangular) da rampa: (n, 9) com posição, normal e cor."""
    x0, z0, x1, z1 = p.rect()
    e, h = p.elev, p.size[1]
    dx, dz = p.ascent()
    length = abs(dx) * (x1 - x0) + abs(dz) * (z1 - z0)
    # cantos do retângulo: A,B = borda baixa; C,D = borda alta
    if dz > 0:
        low = [(x0, z0), (x1, z0)]; high = [(x1, z1), (x0, z1)]
    elif dz < 0:
        low = [(x1, z1), (x0, z1)]; high = [(x0, z0), (x1, z0)]
    elif dx > 0:
        low = [(x0, z1), (x0, z0)]; high = [(x1, z0), (x1, z1)]
    else:
        low = [(x1, z0), (x1, z1)]; high = [(x0, z1), (x0, z0)]
    A, B = low
    C, D = high
    col = np.array(p.color, dtype="f4")
    tris = []

    def quad(pa, pb, pc, pd, n):
        for tri in ((pa, pb, pc), (pa, pc, pd)):
            for q in tri:
                tris.append((*q, *n, *col))

    def tri(pa, pb, pc, n):
        for q in (pa, pb, pc):
            tris.append((*q, *n, *col))

    P = lambda xz, y: (xz[0], y, xz[1])
    sl = np.array([-dx * h, length, -dz * h], dtype="f4")
    sl /= np.linalg.norm(sl)
    # rampa (face de cima): do baixo (altura e) ao alto (e + h)
    quad(P(A, e), P(B, e), P(C, e + h), P(D, e + h), tuple(sl))
    # parede de trás (borda alta), fundo e laterais
    quad(P(D, e + h), P(C, e + h), P(C, e), P(D, e), (dx, 0.0, dz))
    quad(P(A, e), P(D, e), P(C, e), P(B, e), (0.0, -1.0, 0.0))
    cen = np.array([(x0 + x1) / 2, e + h / 3, (z0 + z1) / 2])
    for lo, hi in ((A, D), (B, C)):
        mid = np.array([(lo[0] + hi[0]) / 2, e + h / 3, (lo[1] + hi[1]) / 2])
        side = np.array([hi[0] - lo[0], 0.0, hi[1] - lo[1]])
        n = np.cross([0.0, 1.0, 0.0], side)
        n = n / np.linalg.norm(n)
        if np.dot(n, mid - cen) < 0:
            n = -n
        tri(P(lo, e), P(hi, e), P(hi, e + h), tuple(float(v) for v in n))
    return np.array(tris, dtype="f4")


MAX_TEX = 24            # texturas diferentes ao mesmo tempo (camadas do array)


class Renderer:
    def __init__(self, ctx, images=None):
        self.ctx = ctx
        self.images = images if images is not None else ImageCache(ctx)
        self.texts = TextCache(ctx)
        self.time = 0.0
        self.editing = False      # o App liga no modo Editar (mestre): mostra marcadores que os jogadores não veem
        # intensidade de cada clima (0..1); o App leva cada uma até o alvo suavemente
        self.rain = self.snow = self.fog = 0.0
        self.storm = self.sand = self.ash = self.fireflies = self.aurora = self.blood = 0.0
        self.flash = 0.0          # clarão de relâmpago (0..1)
        self._bolt_in = 2.0
        self._second = -1.0

        self.p_ground = ctx.program(vertex_shader=GROUND_VS, fragment_shader=GROUND_FS)
        self.p_box = ctx.program(vertex_shader=BOX_VS, fragment_shader=BOX_FS)
        self.tex_arr = ctx.texture_array((texlib.SIZE, texlib.SIZE, MAX_TEX), 3,
                                         np.full((MAX_TEX, texlib.SIZE, texlib.SIZE, 3), 200, dtype="u1").tobytes())
        self.tex_arr.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.tex_arr.anisotropy = 8.0
        self.tex_arr.build_mipmaps()
        self._tex_names = {}      # nome da textura -> camada
        self.p_terr = ctx.program(vertex_shader=TERR_VS, fragment_shader=TERR_FS)
        self.p_drape = ctx.program(vertex_shader=DRAPE_VS, fragment_shader=TOKEN_FS)
        self._drape = {}
        self.p_token = ctx.program(vertex_shader=QUAD_VS, fragment_shader=TOKEN_FS)
        self.p_blob = ctx.program(vertex_shader=QUAD_VS, fragment_shader=BLOB_FS)
        self.p_ring = ctx.program(vertex_shader=QUAD_VS, fragment_shader=RING_FS)
        self.p_sel = ctx.program(vertex_shader=QUAD_VS, fragment_shader=SEL_FS)
        self.p_arrow = ctx.program(vertex_shader=QUAD_VS, fragment_shader=ARROW_FS)
        self.p_fill = ctx.program(vertex_shader=QUAD_VS, fragment_shader=FILL_FS)
        self.p_rain = ctx.program(vertex_shader=RAIN_VS, fragment_shader=RAIN_FS)
        self.p_sky = ctx.program(vertex_shader=SKY_VS, fragment_shader=SKY_FS)
        self.p_blit = ctx.program(vertex_shader=BLIT_VS, fragment_shader=BLIT_FS)
        self.vao_blit = ctx.vertex_array(self.p_blit, [])
        self.max_lights = MAX_LIGHTS      # qualidade das luzes: quantas entram no desenho (as mais perto do foco)
        self.light_cap = 99.0             # alcance máximo usado no desenho (luz de alcance maior é encurtada)
        self._pfbo = None            # janelinha de câmera ao vivo (PiP)
        self._sfbo = None            # alvo menor do 3D quando a resolução está abaixo de 100%
        self.p_snow = ctx.program(vertex_shader=SNOW_VS, fragment_shader=SNOW_FS)

        big = 3000.0
        self.vb_ground = ctx.buffer(np.array(
            [-big, 0, -big, big, 0, -big, big, 0, big, -big, 0, -big, big, 0, big, -big, 0, big], dtype="f4"))
        self.vao_ground = ctx.vertex_array(self.p_ground, [(self.vb_ground, "3f", "in_pos")])

        self._terr_chunks = {}
        self._terr_active = {}
        self._terr_rev = -1
        self._terr_key = None
        self.terr_origin = (0, 0)
        self.terr_tex = ctx.texture((TERR_N, TERR_N), 1, np.zeros((TERR_N, TERR_N), "u1").tobytes())
        self.terr_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.terr_tex.repeat_x = self.terr_tex.repeat_y = False
        self._cube = _cube().reshape(-1, 6)
        self._box_sig = None
        self._chunks = {}
        self.n_box_verts = 0
        self.n_ceil_verts = 0
        self.ceil_min = None
        self.occ_origin = OCC_ORIGIN       # a grade de sombras acompanha a câmera (mapas grandes)
        self._occ_key = None
        self.occ_tex = ctx.texture((OCC_N, OCC_N), 1, np.zeros((OCC_N, OCC_N), "u1").tobytes())
        self.occ_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.occ_tex.repeat_x = self.occ_tex.repeat_y = False

        quad = np.array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1], dtype="f4")
        self.vb_quad = ctx.buffer(quad)
        for name, prog in (("token", self.p_token), ("blob", self.p_blob), ("ring", self.p_ring),
                           ("sel", self.p_sel), ("arrow", self.p_arrow), ("fill", self.p_fill)):
            setattr(self, f"vao_{name}", ctx.vertex_array(prog, [(self.vb_quad, "2f", "in_uv")]))

        self.vb_sky = ctx.buffer(np.array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1], dtype="f4"))
        self.vao_sky = ctx.vertex_array(self.p_sky, [(self.vb_sky, "2f", "in_pos")])

        rng = np.random.default_rng(7)
        n = 1800
        pos = np.empty((n, 3), dtype="f4")
        pos[:, 0] = rng.uniform(-22, 22, n)
        pos[:, 1] = rng.uniform(0, 22, n)
        pos[:, 2] = rng.uniform(-22, 22, n)
        verts = np.empty((n * 2, 4), dtype="f4")
        verts[0::2, :3] = pos
        verts[0::2, 3] = 0.0
        verts[1::2, :3] = pos
        verts[1::2, 3] = 1.0
        self.n_rain = n * 2
        self.vb_rain = ctx.buffer(verts)
        self.vao_rain = ctx.vertex_array(self.p_rain, [(self.vb_rain, "3f 1f", "in_pos", "in_end")])

        ns = 1500
        spos = np.empty((ns, 3), dtype="f4")
        spos[:, 0] = rng.uniform(-22, 22, ns)
        spos[:, 1] = rng.uniform(0, 22, ns)
        spos[:, 2] = rng.uniform(-22, 22, ns)
        self.n_snow = ns
        self.vb_snow = ctx.buffer(spos)
        self.vao_snow = ctx.vertex_array(self.p_snow, [(self.vb_snow, "3f", "in_pos")])

    # ------------------------------------------------------------------
    _uni_cache = {}

    @staticmethod
    def _set(prog, name, value):
        key = (id(prog), name)
        try:
            u = Renderer._uni_cache[key]
        except KeyError:
            u = Renderer._uni_cache[key] = (prog[name] if name in prog else None)
        if u is None:
            return
        if isinstance(value, np.ndarray):
            if value.ndim == 2:  # matriz: numpy linha-maior -> GL coluna-maior
                u.write(np.ascontiguousarray(value.T, dtype="f4").tobytes())
            else:
                u.value = tuple(value.tolist())
        else:
            u.value = value

    def tick(self, dt):
        """Relâmpagos da tempestade: clarão que some rápido, às vezes em dobro."""
        self.flash = max(0.0, self.flash - dt * 3.2)
        if self.storm > 0.3:
            self._bolt_in -= dt
            if self._second >= 0.0:
                self._second -= dt
                if self._second < 0.0:
                    self.flash = max(self.flash, 0.7)
            if self._bolt_in <= 0.0:
                self.flash = 1.0
                self._bolt_in = random.uniform(3.0, 8.0)
                self._second = 0.16 if random.random() < 0.45 else -1.0

    # ------------------------------------------------------------------
    CHUNK = 16            # lado do bloco de geometria, em células

    @staticmethod
    def _prop_sig(p):
        return (p.kind, p.cell, p.size, p.color, p.orient, p.open, p.double, p.swing, p.hidden, p.elev, p.win, p.bare, p.top) + (
            (p.model, p.mscale, p.yaw, p.flip, p.stretch) if p.model else ()) + (p.yaw, p.tex)

    def tex_layer(self, name):
        """Camada da textura `name` no array (carrega na primeira vez). -1 = sem textura / não deu pra carregar."""
        if not name:
            return -1
        if name in self._tex_names:
            return self._tex_names[name]
        if len(self._tex_names) >= MAX_TEX:
            return -1
        data = texlib.load(name)
        if data is None:
            return -1                      # não guarda a falha: tenta de novo quando o arquivo chegar
        layer = len(self._tex_names)
        self.tex_arr.write(np.ascontiguousarray(data).tobytes(), viewport=(0, 0, layer, texlib.SIZE, texlib.SIZE, 1))
        self.tex_arr.build_mipmaps()
        self._tex_names[name] = layer
        return layer

    def _release_chunk(self, ch):
        for k in ("vb", "vao", "cvb", "cvao"):
            if ch.get(k) is not None:
                ch[k].release()

    def _rebuild_static(self, scene):
        """Geometria fixa em blocos de CHUNK x CHUNK células: uma edição refaz só os blocos que mudaram."""
        self._rebuild_terrain(scene)
        sig = scene.current_signature()
        if sig == self._box_sig:
            return
        self._box_sig = sig
        groups = {}
        self.ceil_min = None
        n = self.CHUNK
        for p in scene.props:
            if not scene.is_visible(p):
                continue
            if p.kind == "ceiling":
                self.ceil_min = p.elev if self.ceil_min is None else min(self.ceil_min, p.elev)
            groups.setdefault((p.cell[0] // n, p.cell[1] // n), []).append(p)
        old = self._chunks
        self._chunks = {}
        for key, props in groups.items():
            csig = (scene.cut, tuple(self._prop_sig(p) for p in props))
            prev = old.pop(key, None)
            if prev is not None and prev["sig"] == csig:
                self._chunks[key] = prev
                continue
            if prev is not None:
                self._release_chunk(prev)
            self._chunks[key] = self._build_chunk(props, csig)
        for gone in old.values():                      # blocos que ficaram vazios
            self._release_chunk(gone)
        self.n_box_verts = sum(c["n"] for c in self._chunks.values())
        self.n_ceil_verts = sum(c["cn"] for c in self._chunks.values())

    def _rebuild_terrain(self, scene):
        """Malha do terreno em blocos de 16x16 células; só os blocos marcados como mudados são refeitos."""
        if scene.terrain_rev == self._terr_rev:
            return
        n = TERRAIN_CHUNK
        dirty = scene.terrain_dirty
        if dirty is None:
            keys = {(cx + a, cz + b) for (cx, cz) in scene._tchunks for a in (-1, 0, 1) for b in (-1, 0, 1)}
            self._terr_active = {}
            for ch in self._terr_chunks.values():
                ch[0].release()
                ch[1].release()
            self._terr_chunks = {}
            todo = keys
        else:
            todo = set(dirty)
        for key in todo:
            old = self._terr_chunks.pop(key, None)
            if old is not None:
                old[0].release()
                old[1].release()
            self._terr_active.pop(key, None)
            data = self._terrain_chunk(scene, key)
            if data is not None and len(data):
                vb = self.ctx.buffer(data.tobytes())
                vao = self.ctx.vertex_array(self.p_terr, [(vb, "3f 3f 3f", "in_pos", "in_normal", "in_color")])
                self._terr_chunks[key] = (vb, vao, len(data))
        scene.terrain_dirty = set()
        self._terr_rev = scene.terrain_rev

    def _terrain_chunk(self, scene, key):
        n = TERRAIN_CHUNK
        x0, z0 = key[0] * n - 1, key[1] * n - 1
        m = n + 3
        H = np.zeros((m, m), dtype="f4")
        for a in (-1, 0, 1):                              # só os blocos vizinhos que podem ter cantos aqui
            for b in (-1, 0, 1):
                for (x, z), h in scene._tchunks.get((key[0] + a, key[1] + b), {}).items():
                    i, j = x - x0, z - z0
                    if 0 <= i < m and 0 <= j < m:
                        H[i, j] = h
        corners = np.stack([H[1:n + 1, 1:n + 1], H[2:n + 2, 1:n + 1], H[1:n + 1, 2:n + 2], H[2:n + 2, 2:n + 2]])
        active = (np.abs(corners) > 1e-5).any(axis=0)
        ii, jj = np.nonzero(active)
        if len(ii) == 0:
            return None
        self._terr_active[key] = (key[0] * n + ii, key[1] * n + jj)
        # normais nos vértices (diferenças centrais)
        gx = np.zeros_like(H)
        gz = np.zeros_like(H)
        gx[1:-1, :] = (H[2:, :] - H[:-2, :]) / 2.0
        gz[:, 1:-1] = (H[:, 2:] - H[:, :-2]) / 2.0
        nrm = np.stack([-gx, np.ones_like(H), -gz], axis=-1)
        nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)

        def vert(di, dj):
            a, b = ii + 1 + di, jj + 1 + dj
            px = (key[0] * n + ii + di).astype("f4")
            pz = (key[1] * n + jj + dj).astype("f4")
            return np.stack([px, H[a, b], pz], axis=1), nrm[a, b]

        v00, n00 = vert(0, 0)
        v10, n10 = vert(1, 0)
        v01, n01 = vert(0, 1)
        v11, n11 = vert(1, 1)
        pos = np.stack([v00, v10, v01, v11, v01, v10], axis=1).reshape(-1, 3)
        nor = np.stack([n00, n10, n01, n11, n01, n10], axis=1).reshape(-1, 3)
        out = np.empty((len(pos), 9), dtype="f4")
        out[:, 0:3] = pos
        out[:, 3:6] = nor
        out[:, 6:9] = np.array(scene.terrain_color, dtype="f4")
        return out

    def _drape_mesh(self, scene, p):
        """Malha do mapa de imagem esticada sobre o terreno: uma subdivisão por célula, altura = terreno + folga."""
        x0, z0, x1, z1 = p.rect()
        key = (p.cell, p.size, p.elev, scene.terrain_stamp(x0, z0, x1, z1))
        hit = self._drape.get(id(p))
        if hit is not None and hit[0] == key:
            return hit[1], hit[2]
        if hit is not None:
            hit[1].release()
            hit[3].release()
            self._drape.pop(id(p))
        x0, z0, x1, z1 = p.rect()
        xs = [x0] + [float(i) for i in range(int(math.floor(x0)) + 1, int(math.ceil(x1))) if x0 < i < x1] + [x1]
        zs = [z0] + [float(i) for i in range(int(math.floor(z0)) + 1, int(math.ceil(z1))) if z0 < i < z1] + [z1]
        if (len(xs) - 1) * (len(zs) - 1) > 160_000:
            return None
        X, Z = np.meshgrid(np.array(xs, dtype="f8"), np.array(zs, dtype="f8"), indexing="ij")
        th = scene.terrain_h
        H = np.array([[th(float(a), float(b)) for b in zr] for a, zr in zip(xs, [zs] * len(xs))], dtype="f4")
        H += p.elev + 0.04
        U = (X - (x0 + x1) / 2) / ((x1 - x0) / 2)
        V = -(Z - (z0 + z1) / 2) / ((z1 - z0) / 2)
        verts = np.stack([X, H, Z, U, V], axis=-1).astype("f4")          # (nx, nz, 5)
        a, b, c, d = verts[:-1, :-1], verts[1:, :-1], verts[:-1, 1:], verts[1:, 1:]
        tri = np.stack([a, b, c, d, c, b], axis=2).reshape(-1, 5)
        vb = self.ctx.buffer(tri.tobytes())
        vao = self.ctx.vertex_array(self.p_drape, [(vb, "3f 2f", "in_pos", "in_uv")])
        self._drape[id(p)] = (key, vao, len(tri), vb)
        return vao, len(tri)

    def _update_terrain_mask(self, scene, camera):
        ref = camera.eye if camera.fly else camera.target
        tx, tz = float(ref[0]), float(ref[2])
        if not scene.terrain:
            self.terr_n_used = 0.0
            return
        self.terr_n_used = float(TERR_N)
        if self._terr_key is not None:
            rev, ox, oz = self._terr_key
            if rev == scene.terrain_rev and abs(tx - (ox + TERR_N / 2)) < 48 and abs(tz - (oz + TERR_N / 2)) < 48:
                return
        origin = (int(round(tx - TERR_N / 2)), int(round(tz - TERR_N / 2)))
        self.terr_origin = origin
        self._terr_key = (scene.terrain_rev, origin[0], origin[1])
        grid = np.zeros((TERR_N, TERR_N), dtype=np.uint8)
        for xs, zs in self._terr_active.values():          # máscara montada dos blocos já prontos
            i, j = xs - origin[0], zs - origin[1]
            ok = (i >= 0) & (j >= 0) & (i < TERR_N) & (j < TERR_N)
            grid[j[ok], i[ok]] = 255
        self.terr_tex.write(grid.tobytes())
    def _build_chunk(self, props, csig):
        chunks, ceil_chunks = [], []
        rows, ceil_rows = [], []               # uma linha por caixa: (cx, y0, cz, sx, sy, sz, r, g, b)
        all_props = props
        merged, props = merge_boxes(props)     # paredes e caixas vizinhas viram um bloco só (sem emendas)
        for (kind, color, elev, sy, hidden, tex), (x0, z0, x1, z1) in merged:
            col = tuple(c * 0.45 + t * 0.2 for c, t in zip(color, (0.5, 0.35, 0.8))) if hidden else color
            rows.append(((x0 + x1) / 2, elev, (z0 + z1) / 2, x1 - x0 - 0.004, sy, z1 - z0 - 0.004) + tuple(col)
                        + (0.0, float(self.tex_layer(tex)), -1.0, 0.0, 0.0))
        for p in props:
            ceil = p.kind == "ceiling"

            def dim(col):
                if p.hidden:  # escondido dos jogadores: o mestre vê mais apagado e arroxeado
                    return tuple(c * 0.45 + t * 0.2 for c, t in zip(col, (0.5, 0.35, 0.8)))
                return col

            target = ceil_rows if ceil else rows
            lay = float(self.tex_layer(p.tex)) if p.kind in TEX_KINDS else -1.0
            yaw = math.radians(p.yaw) if p.kind in ROT_KINDS else 0.0
            for (cx, y0, cz, sx, sy, sz, col) in _static_boxes(p):
                if yaw:                       # os blocos já vêm centrados na peça: só gira em torno do centro dela
                    x0_, z0_, x1_, z1_ = p.rect()
                    dx, dz = cx - (x0_ + x1_) / 2, cz - (z0_ + z1_) / 2
                    pcx, pcz = p.center()
                    cx, cz = pcx + dx * math.cos(yaw) + dz * math.sin(yaw), pcz - dx * math.sin(yaw) + dz * math.cos(yaw)
                target.append((cx, y0, cz, sx, sy, sz) + tuple(dim(col)) + (yaw, lay)
                              + (tuple(dim(p.top)) if p.top else (-1.0, 0.0, 0.0)))
            if p.kind == "model" and p.model:
                try:
                    chunks.append(_pad_uvt(models.vertices(resolve(p.model), p.flip, p.mscale, p.yaw, *_model_pos(p), stretch=tuple(p.stretch),
                                                           tint=tuple(c * h for c, h in zip(p.color, (0.5, 0.4, 0.8) if p.hidden else (1, 1, 1))))))
                except (models.ModelError, OSError):
                    pass                                   # arquivo sumiu/ruim: o objeto só não aparece
            if p.kind == "ramp":
                m = _ramp_mesh(p)
                m[:, 6:9] = np.array(dim(tuple(m[0, 6:9])), dtype="f4")
                (ceil_chunks if ceil else chunks).append(_pad_uvt(m))
        # as caixas viram vértices de uma vez só (numpy), em vez de uma por uma
        for r, out in ((rows, chunks), (ceil_rows, ceil_chunks)):
            if r:
                out.append(self._expand_boxes(np.asarray(r, dtype="f4")))
        ch = {"sig": csig, "n": 0, "cn": 0, "vb": None, "vao": None, "cvb": None, "cvao": None,
              "x": 0.0, "z": 0.0}
        props = all_props
        xs = [p.cell[0] for p in props]
        zs = [p.cell[1] for p in props]
        ch["x"], ch["z"] = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2
        ch["r"] = max(max(xs) - min(xs), max(zs) - min(zs)) / 2 + 2.0 + max(
            [max(p.size[0], p.size[2]) for p in props] + [1.0])
        for data, k, kn, kv in ((chunks, "vb", "n", "vao"), (ceil_chunks, "cvb", "cn", "cvao")):
            if not data:
                continue
            arr = np.concatenate(data)
            ch[kn] = len(arr)
            ch[k] = self.ctx.buffer(arr.tobytes())
            ch[kv] = self.ctx.vertex_array(self.p_box, [(ch[k], "3f 3f 3f 3f", "in_pos", "in_normal", "in_color", "in_uvt")])
        return ch

    def _draw_chunks(self, vao_key, n_key, cam_pos):
        """Desenha os blocos; os que estão além do alcance da câmera (mais o raio do bloco) ficam de fora."""
        reach = float(getattr(self, "draw_reach", 400.0))
        cx, cz = float(cam_pos[0]), float(cam_pos[2])
        for ch in self._chunks.values():
            vao = ch.get(vao_key)
            if vao is None:
                continue
            if math.hypot(ch["x"] - cx, ch["z"] - cz) - ch["r"] > reach:
                continue
            vao.render(moderngl.TRIANGLES, vertices=ch[n_key])

    def _update_occupancy(self, scene, camera):
        """Grade de oclusão (sombras das luzes) centrada na câmera; só refaz se a cena mudou ou a câmera andou longe."""
        ref = camera.eye if camera.fly else camera.target
        tx, tz = float(ref[0]), float(ref[2])
        if self._occ_key is not None:
            sig, ox, oz = self._occ_key
            if sig == scene.current_signature() and abs(tx - (ox + OCC_N / 2)) < 16 and abs(tz - (oz + OCC_N / 2)) < 16:
                return
        origin = (int(round(tx - OCC_N / 2)), int(round(tz - OCC_N / 2)))
        self.occ_origin = origin
        self._occ_key = (scene.current_signature(), origin[0], origin[1])
        self.occ_tex.write(np.ascontiguousarray(scene.occupancy(origin, OCC_N)).tobytes())

    def _expand_boxes(self, rows):
        """rows (n, 11) = cx, y0, cz, sx, sy, sz, r, g, b, giro (rad), camada de textura
        -> vértices (n * 36, 12): posição, normal, cor e (u, v, camada). O giro é em torno do centro, no eixo y."""
        n = len(rows)
        if rows.shape[1] < 14:                                           # sem cor do topo (-1 = não tem)
            rows = np.concatenate([rows, np.tile(np.array([-1.0, 0.0, 0.0], dtype="f4"), (n, 1))], axis=1)
        v = np.empty((n, 36, 12), dtype="f4")
        loc = self._cube[None, :, 0:3] * rows[:, None, 3:6]          # canto da caixa, relativo ao centro da base
        nm = np.broadcast_to(self._cube[None, :, 3:6], (n, 36, 3))
        pre = loc + rows[:, None, 0:3]                                # posição sem girar: o UV sai daqui (alinha entre vizinhos)
        # u, v pela face: normal em z -> (x, y); em x -> (z, y); em y -> (x, z)
        az = np.abs(nm[:, :, 2]) > 0.5
        ax = np.abs(nm[:, :, 0]) > 0.5
        u = np.where(ax, pre[:, :, 2], pre[:, :, 0])
        w = np.where(az | ax, pre[:, :, 1], pre[:, :, 2])
        a = rows[:, None, 9]
        c, s = np.cos(a), np.sin(a)
        gx = loc[:, :, 0] * c + loc[:, :, 2] * s
        gz = -loc[:, :, 0] * s + loc[:, :, 2] * c
        v[:, :, 0] = gx + rows[:, None, 0]
        v[:, :, 1] = loc[:, :, 1] + rows[:, None, 1]
        v[:, :, 2] = gz + rows[:, None, 2]
        v[:, :, 3] = nm[:, :, 0] * c + nm[:, :, 2] * s
        v[:, :, 4] = nm[:, :, 1]
        v[:, :, 5] = -nm[:, :, 0] * s + nm[:, :, 2] * c
        v[:, :, 6:9] = rows[:, None, 6:9]
        topface = (nm[:, :, 1] > 0.5) & (rows[:, None, 11] >= 0.0)         # só a face de cima leva a cor do topo
        v[:, :, 6:9] = np.where(topface[:, :, None], rows[:, None, 11:14], v[:, :, 6:9])
        v[:, :, 9] = u
        v[:, :, 10] = w
        v[:, :, 11] = rows[:, None, 10]
        return v.reshape(n * 36, 12)

    def _upload_lights(self, scene, camera):
        lights = scene.emitters()
        tgt = camera.target
        lights.sort(key=lambda e: (e[1] - tgt[0]) ** 2 + (e[3] - tgt[2]) ** 2)
        pos = np.zeros((MAX_LIGHTS, 4), dtype="f4")
        col = np.zeros((MAX_LIGHTS, 4), dtype="f4")
        n = 0
        for i, (p, cx, cy, cz, radius, color) in enumerate(lights[:min(MAX_LIGHTS, self.max_lights)]):
            k = 1.15
            if p.flicker:
                k *= 1.0 + 0.10 * math.sin(self.time * 11.0 + i * 3.1) + 0.06 * math.sin(self.time * 23.0 + i * 1.7)
            pos[n] = (cx, cy, cz, min(radius, self.light_cap))
            col[n, :3] = np.array(color, dtype="f4") * k
            n += 1
        self._lights = (n, pos, col)

    def _set_lights(self, prog):
        n, pos, col = self._lights
        self._set(prog, "n_lights", n)
        if "l_pos" in prog:
            prog["l_pos"].write(pos.tobytes())
            prog["l_col"].write(col.tobytes())
        self._set(prog, "occ", 1)
        self._set(prog, "occ_origin", np.array(self.occ_origin, dtype=float))
        self._set(prog, "occ_n", float(OCC_N))

    # ------------------------------------------------------------------
    def _billboard(self, origin, hx, hy, right, up, mode=1, color=(1, 1, 1), glow=1.0, tint=None):
        p = self.p_token
        self._set(p, "origin", np.array(origin))
        self._set(p, "axis_x", right * hx)
        self._set(p, "axis_y", up * hy)
        self._set(p, "use_tex", mode)
        self._set(p, "color", np.array(color, dtype=float))
        self._set(p, "glow", float(glow))
        if tint is not None:
            self._set(p, "tint", np.array(tint, dtype=float))
        self.vao_token.render(moderngl.TRIANGLES)

    def _fill_quad(self, vp, origin, ax, ay, col, alpha):
        self._set(self.p_fill, "vp", vp)
        self._set(self.p_fill, "origin", np.array(origin, dtype=float))
        self._set(self.p_fill, "axis_x", np.array(ax, dtype=float))
        self._set(self.p_fill, "axis_y", np.array(ay, dtype=float))
        self._set(self.p_fill, "color", np.array(col, dtype=float))
        self._set(self.p_fill, "alpha", float(alpha))
        self.vao_fill.render(moderngl.TRIANGLES)

    def _draw_ground_prims(self, scene, vp, ex, ez):
        """Régua, ping, cursores e desenhos colados no chão (linhas e discos); os textos vêm depois, em pé."""
        for pr in scene.fx_prims:
            k = pr[0]
            if k == "line":
                pts, col, w, a = pr[1], pr[2], pr[3], pr[4]
                for p, q in zip(pts, pts[1:]):
                    dx, dz = q[0] - p[0], q[1] - p[1]
                    n = math.hypot(dx, dz)
                    if n < 1e-6:
                        continue
                    ux, uz = dx / n, dz / n
                    mx, mz = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
                    y = scene.ground_at(mx, mz) + 0.072
                    self._fill_quad(vp, (mx, y, mz), (ux * (n / 2 + w / 2), 0.0, uz * (n / 2 + w / 2)),
                                    (-uz * w / 2, 0.0, ux * w / 2), col, a)
            elif k == "ring":
                (x, z), r, col, a = pr[1], pr[2], pr[3], pr[4]
                m = 40
                pts = [(x + r * math.cos(2 * math.pi * i / m), z + r * math.sin(2 * math.pi * i / m)) for i in range(m + 1)]
                self._draw_ground_prims_line(scene, vp, pts, col, 0.07, a)
            elif k == "disc":
                (x, z), r, col, a = pr[1], pr[2], pr[3], pr[4]
                y = scene.ground_at(x, z) + 0.073
                self._fill_quad(vp, (x, y, z), (r, 0.0, 0.0), (0.0, 0.0, r), col, a)

    def _draw_ground_prims_line(self, scene, vp, pts, col, w, a):
        for p, q in zip(pts, pts[1:]):
            dx, dz = q[0] - p[0], q[1] - p[1]
            n = math.hypot(dx, dz) or 1e-6
            ux, uz = dx / n, dz / n
            mx, mz = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            y = scene.ground_at(mx, mz) + 0.072
            self._fill_quad(vp, (mx, y, mz), (ux * (n / 2 + w / 2), 0.0, uz * (n / 2 + w / 2)),
                            (-uz * w / 2, 0.0, ux * w / 2), col, a)

    def render_scaled(self, scale, rect, *args, **kw):
        """Desenha o 3D numa imagem menor (scale < 1) e estica pra `rect` na tela: bem menos pixels pra placa de vídeo pintar."""
        ctx = self.ctx
        x, y, w, h = (int(v) for v in rect)
        sw, sh = max(32, int(w * scale)), max(32, int(h * scale))
        if self._sfbo is None or self._sfbo[0] != (sw, sh):
            self._release_sfbo()
            tex = ctx.texture((sw, sh), 4)
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = False
            depth = ctx.depth_renderbuffer((sw, sh))
            self._sfbo = ((sw, sh), tex, depth, ctx.framebuffer([tex], depth))
        _size, tex, _depth, fbo = self._sfbo
        prev = ctx.fbo
        fbo.use()
        self.render(*args, rect=(0, 0, sw, sh), **kw)
        prev.use()
        ctx.viewport = (x, y, w, h)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.BLEND)
        tex.use(0)
        self._set(self.p_blit, "tex", 0)
        self.vao_blit.render(moderngl.TRIANGLES, vertices=3)

    reach_cap = 0.0          # distância máxima de desenho em células (0 = sem limite: só o alcance da câmera)

    def _reach(self, camera):
        """Até onde desenhar blocos: o alcance da câmera, ou o limite escolhido (nunca menor que o zoom atual, senão
        o que está logo na frente da câmera sumiria)."""
        far = float(camera.far)
        if self.reach_cap > 0:
            far = min(far, max(self.reach_cap, float(getattr(camera, "distance", 0.0)) * 2.0 + 20.0))
        return far

    def render_pip(self, rect, camera, scene, env, refresh=True, size=(384, 216)):
        """Câmera ao vivo numa janelinha: desenha o 3D visto por `camera` numa imagem pequena (só quando `refresh`;
        senão reaproveita a última) e a estica em `rect` (x, y, w, h) na tela."""
        ctx = self.ctx
        x, y, w, h = (int(v) for v in rect)
        if self._pfbo is None or self._pfbo[0] != tuple(size):
            self._release_pfbo()
            tex = ctx.texture(tuple(size), 4)
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = False
            depth = ctx.depth_renderbuffer(tuple(size))
            self._pfbo = (tuple(size), tex, depth, ctx.framebuffer([tex], depth))
            refresh = True
        _size, tex, _depth, fbo = self._pfbo
        if refresh:
            prev, was = ctx.fbo, self.editing
            fbo.use()
            self.editing = False                          # sem pontinhos de luz e marcas do modo de construção
            camera.aspect = size[0] / size[1]
            try:
                self.render(scene, camera, env, None, None, 0.0, rect=(0, 0, size[0], size[1]))
            finally:
                self.editing = was
                prev.use()
        ctx.viewport = (x, y, w, h)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.BLEND)
        tex.use(0)
        self._set(self.p_blit, "tex", 0)
        self.vao_blit.render(moderngl.TRIANGLES, vertices=3)

    def _release_pfbo(self):
        if self._pfbo is not None:
            _size, tex, depth, fbo = self._pfbo
            for o in (fbo, tex, depth):
                o.release()
            self._pfbo = None

    def _release_sfbo(self):
        if self._sfbo is not None:
            _size, tex, depth, fbo = self._sfbo
            for o in (fbo, tex, depth):
                o.release()
            self._sfbo = None

    def render(self, scene, camera, env, hover_cell=None, selected=None, dt=0.0, rect=None, sel_prop=None, marks=None):
        """Desenha o mundo 3D. `rect` = (x, y, w, h) em pixels do framebuffer (origem embaixo à esquerda);
        sem ele ocupa o framebuffer inteiro."""
        ctx = self.ctx
        if rect is not None:
            ctx.viewport = tuple(int(v) for v in rect)
        self.time += dt
        vp = camera.vp
        cam_pos = camera.position
        sky = env["sky"]

        if rect is not None:
            ctx.clear(*[float(x) for x in sky], 1.0, viewport=tuple(int(v) for v in rect))
        else:
            ctx.clear(*[float(x) for x in sky], 1.0)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.BLEND)

        # céu (gradiente + aurora)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.enable(moderngl.PROGRAM_POINT_SIZE)
        self._set(self.p_sky, "top", env.get("sky_top", sky * 0.55))
        self._set(self.p_sky, "horizon", sky)
        self._set(self.p_sky, "aurora", float(env.get("aurora", 0.0)))
        self._set(self.p_sky, "blood", float(env.get("blood", 0.0)))
        self._set(self.p_sky, "aspect", float(getattr(camera, "aspect", 1.6)))
        self._set(self.p_sky, "time", self.time)
        self.vao_sky.render(moderngl.TRIANGLES)
        ctx.enable(moderngl.DEPTH_TEST)

        self._rebuild_static(scene)
        self._update_occupancy(scene, camera)
        self._update_terrain_mask(scene, camera)
        self._upload_lights(scene, camera)
        self.occ_tex.use(1)
        self.terr_tex.use(2)

        common = {
            "vp": vp,
            "cam_pos": cam_pos,
            "ambient": env["ambient"],
            "light_dir": env["light_dir"],
            "light_color": env["light_color"],
            "fog_color": sky,
            "fog_density": float(env.get("fog_density", 0.00018)),
        }

        # chão
        for k, v in common.items():
            self._set(self.p_ground, k, v)
        self._set_lights(self.p_ground)
        hc = np.array(hover_cell if hover_cell is not None else (-99999, -99999), dtype=float)
        sc = np.array(selected.cell if selected is not None else (-99999, -99999), dtype=float)
        self._set(self.p_ground, "hover_cell", hc)
        self._set(self.p_ground, "sel_cell", sc)
        self._set(self.p_ground, "terr_mask", 2)
        self._set(self.p_ground, "terr_origin", np.array(self.terr_origin, dtype=float))
        self._set(self.p_ground, "terr_n", float(getattr(self, "terr_n_used", 0.0)))
        self.vao_ground.render(moderngl.TRIANGLES)
        if self._terr_chunks:                                  # terreno modelado: planaltos e depressões
            for k, v in common.items():
                self._set(self.p_terr, k, v)
            self._set_lights(self.p_terr)
            self._set(self.p_terr, "hover_cell", hc)
            self._set(self.p_terr, "sel_cell", sc)
            reach = self._reach(camera)
            for (kx, kz), (_vb, vao, cnt) in self._terr_chunks.items():
                if math.hypot(kx * TERRAIN_CHUNK + 8 - cam_pos[0], kz * TERRAIN_CHUNK + 8 - cam_pos[2]) - 14 > reach:
                    continue
                vao.render(moderngl.TRIANGLES, vertices=cnt)

        # objetos fixos (chão, caixas, paredes, portas, postes de luz): blocos de 16x16 células
        self.draw_reach = self._reach(camera)
        self.tex_arr.use(3)
        self._set(self.p_box, "tex_arr", 3)
        if self.n_box_verts:
            for k, v in common.items():
                self._set(self.p_box, k, v)
            self._set_lights(self.p_box)
            self._draw_chunks("vao", "n", cam_pos)
        if self.n_ceil_verts and self.ceil_min is not None and cam_pos[1] < self.ceil_min:
            # tetos só aparecem se a câmera está embaixo deles (olhando de cima, o interior fica à vista)
            for k, v in common.items():
                self._set(self.p_box, k, v)
            self._set_lights(self.p_box)
            self._draw_chunks("cvao", "cn", cam_pos)

        # a partir daqui tem transparência
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

        right = camera.right_h
        up = np.array([0.0, 1.0, 0.0])
        ex = np.array([1.0, 0.0, 0.0])
        ez = np.array([0.0, 0.0, 1.0])

        # mapas importados (imagem deitada no chão, por cima do piso liso e por baixo do resto)
        imgs = [p for p in scene.props if p.kind == "image" and p.image and scene.is_visible(p)]
        if imgs:
            draped = bool(scene.terrain)
            for pt in ((self.p_token, self.p_drape) if draped else (self.p_token,)):
                for k, v in common.items():
                    self._set(pt, k, v)
                self._set_lights(pt)
                self._set(pt, "tint", np.asarray(env["tint"]) * 0.74)   # papel claro estoura fácil: escurece um pouco
                self._set(pt, "tex", 0)
                self._set(pt, "use_tex", 1)
                self._set(pt, "color", np.array([1.0, 1.0, 1.0]))
                self._set(pt, "glow", 1.0)
                self._set(pt, "fade", 1.0)
            pt = self.p_token
            for p in imgs:
                tex = self.images.get(p.image)
                if tex is None:
                    continue
                x0, z0, x1, z1 = p.rect()
                if draped:
                    mesh = self._drape_mesh(scene, p)
                    if mesh is not None:                        # o mapa acompanha o terreno (morros e valas)
                        tex.use(0)
                        mesh[0].render(moderngl.TRIANGLES, vertices=mesh[1])
                        continue
                # abaixo do topo do "chão" (0.05): quem constrói chão por cima do mapa cobre a imagem
                self._set(pt, "origin", np.array([(x0 + x1) / 2, p.elev + IMAGE_Y, (z0 + z1) / 2]))
                self._set(pt, "axis_x", ex * ((x1 - x0) / 2))
                self._set(pt, "axis_y", -ez * ((z1 - z0) / 2))   # topo da imagem = lado -z (norte)
                tex.use(0)
                self.vao_token.render(moderngl.TRIANGLES)
            if len(self._drape) > len(imgs) + 4:                 # mapas apagados: solta as malhas
                live = {id(p) for p in imgs}
                for k in [k for k in self._drape if k not in live]:
                    old = self._drape.pop(k)
                    old[1].release()
                    old[3].release()

        # sombras "blob", anel/seta do token selecionado e contorno do objeto selecionado
        ctx.depth_mask = False
        for tok in scene.tokens:
            if tok.ride or not scene.token_shown(tok):      # token de ser vivo 3D: só aparece no 2D (no 3D vale o modelo)
                continue
            self._set(self.p_blob, "vp", vp)
            self._set(self.p_blob, "origin", np.array([tok.pos[0], scene.token_ground(tok) + 0.065, tok.pos[1]]))
            self._set(self.p_blob, "axis_x", ex * 0.45 * tok.sx)
            self._set(self.p_blob, "axis_y", ez * 0.45 * tok.sx)
            self.vao_blob.render(moderngl.TRIANGLES)
        for tok in scene.tokens:                                 # aura: anel no chão (raio em casas)
            if tok.aura > 0 and not tok.ride and scene.token_shown(tok):
                r = tok.aura + 0.5 * tok.sx
                self._set(self.p_fill, "vp", vp)
                self._set(self.p_fill, "origin", np.array([tok.pos[0], scene.token_ground(tok) + 0.063, tok.pos[1]]))
                self._set(self.p_ring, "vp", vp)
                self._set(self.p_ring, "origin", np.array([tok.pos[0], scene.token_ground(tok) + 0.066, tok.pos[1]]))
                self._set(self.p_ring, "axis_x", ex * r)
                self._set(self.p_ring, "axis_y", ez * r)
                self._set(self.p_ring, "color", np.array(tok.aura_color))
                self.vao_ring.render(moderngl.TRIANGLES)
        if selected is not None:
            self._set(self.p_ring, "vp", vp)
            sg = scene.token_ground(selected)
            self._set(self.p_ring, "origin", np.array([selected.pos[0], sg + 0.07, selected.pos[1]]))
            self._set(self.p_ring, "axis_x", ex * 0.6 * selected.sx)
            self._set(self.p_ring, "axis_y", ez * 0.6 * selected.sx)
            self._set(self.p_ring, "color", np.array([0.3, 1.0, 0.45]))
            self.vao_ring.render(moderngl.TRIANGLES)
            # seta no chão mostrando pra onde o token olha (dá pra girar arrastando)
            fx, fz = selected.facing
            self._set(self.p_arrow, "vp", vp)
            self._set(self.p_arrow, "origin", np.array([selected.pos[0] + fx * 0.95 * selected.sx, sg + 0.075, selected.pos[1] + fz * 0.95 * selected.sx]))
            self._set(self.p_arrow, "axis_x", np.array([fz, 0.0, -fx]) * 0.22)
            self._set(self.p_arrow, "axis_y", np.array([fx, 0.0, fz]) * 0.30)
            self._set(self.p_arrow, "color", np.array([0.95, 0.95, 0.4]))
            self.vao_arrow.render(moderngl.TRIANGLES)
        self._draw_ground_prims(scene, vp, ex, ez)
        # realce da célula sob o mouse / do token selecionado (por cima do piso)
        for cell, col, a in ((hover_cell, (1.0, 0.95, 0.5), 0.28),
                             (selected.cell if selected is not None else None, (0.3, 1.0, 0.45), 0.35)):
            if cell is not None:
                self._set(self.p_fill, "vp", vp)
                self._set(self.p_fill, "origin", np.array([cell[0] + 0.5, scene.ground_at(cell[0] + 0.5, cell[1] + 0.5) + 0.068, cell[1] + 0.5]))
                self._set(self.p_fill, "axis_x", ex * 0.5)
                self._set(self.p_fill, "axis_y", ez * 0.5)
                self._set(self.p_fill, "color", np.array(col))
                self._set(self.p_fill, "alpha", a)
                self.vao_fill.render(moderngl.TRIANGLES)
        if sel_prop is not None and sel_prop.kind == "image":
            # grade do VTT por cima do mapa selecionado, pra acertar o tamanho da célula
            x0, z0, x1, z1 = sel_prop.rect()
            self._set(self.p_fill, "vp", vp)
            self._set(self.p_fill, "color", np.array([1.0, 0.35, 0.35]))
            self._set(self.p_fill, "alpha", 0.55)
            gx, gz = int(math.ceil(x1 - x0)), int(math.ceil(z1 - z0))
            for i in range(gx + 1):
                x = x0 + i
                if x > x1 + 1e-6:
                    break
                self._set(self.p_fill, "origin", np.array([x, 0.064, (z0 + z1) / 2]))
                self._set(self.p_fill, "axis_x", ex * 0.012)
                self._set(self.p_fill, "axis_y", ez * ((z1 - z0) / 2))
                self.vao_fill.render(moderngl.TRIANGLES)
            for j in range(gz + 1):
                z = z0 + j
                if z > z1 + 1e-6:
                    break
                self._set(self.p_fill, "origin", np.array([(x0 + x1) / 2, 0.064, z]))
                self._set(self.p_fill, "axis_x", ex * ((x1 - x0) / 2))
                self._set(self.p_fill, "axis_y", ez * 0.012)
                self.vao_fill.render(moderngl.TRIANGLES)

        outlines = ([(sel_prop.rect(), (0.3, 1.0, 0.45))] if sel_prop is not None else []) + list(marks or [])
        if outlines:
            ctx.disable(moderngl.DEPTH_TEST)
            pad = 0.08
            self._set(self.p_sel, "vp", vp)
            for (x0, z0, x1, z1), col in outlines:
                self._set(self.p_sel, "origin", np.array([(x0 + x1) / 2, 0.07, (z0 + z1) / 2]))
                self._set(self.p_sel, "axis_x", ex * ((x1 - x0) / 2 + pad))
                self._set(self.p_sel, "axis_y", ez * ((z1 - z0) / 2 + pad))
                self._set(self.p_sel, "color", np.array(col))
                self.vao_sel.render(moderngl.TRIANGLES)
            ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_mask = True

        # billboards (virados pra câmera): primeiro plantas, depois tokens, longe -> perto
        p_tok = self.p_token
        for k, v in common.items():
            self._set(p_tok, k, v)
        self._set_lights(p_tok)
        self._set(p_tok, "tint", env["tint"])
        self._set(p_tok, "tex", 0)
        self._set(p_tok, "fade", 1.0)

        def dist2(x, z):
            return (x - cam_pos[0]) ** 2 + (z - cam_pos[2]) ** 2

        def in_view(x, y, z, r):
            """Teste rápido contra o frustum da câmera (esfera de raio r); evita desenhar o que está fora da tela."""
            c = vp @ (x, y, z, 1.0)
            w = c[3] + r * 1.5
            return w > 0 and abs(c[0]) <= w + r and abs(c[1]) <= w + r

        plants = [p for p in scene.special_props() if p.kind == "plant" and scene.is_visible(p)
                  and in_view(p.center()[0], p.elev + p.size[1] / 2, p.center()[1], max(p.size))]
        plants.sort(key=lambda p: -dist2(*p.center()))
        for p in plants:
            cx, cz = p.center()
            self._set(p_tok, "fade", 0.4 if p.hidden else 1.0)
            self._billboard((cx, p.elev + p.size[1] / 2, cz), p.size[0] / 2, p.size[1] / 2, right, up, 2, p.color)

        order = sorted((t for t in scene.tokens if not t.ride), key=lambda t: -float(np.linalg.norm(
            np.array([t.pos[0], 0.0, t.pos[1]]) - cam_pos)))
        height = 0.75
        half = 0.52  # metade do lado do token com imagem
        for tok in order:
            if not scene.token_shown(tok):                    # num andar que está cortado da vista
                continue
            gy = scene.token_ground(tok)                      # sobe em relevo, escada, rampa e andares
            if not in_view(tok.pos[0], gy + 0.6 * tok.sy, tok.pos[1], 1.2 * max(tok.sx, tok.sy, 1.0) + tok.aura):
                continue
            self._set(p_tok, "fade", 0.4 if tok.hidden else 1.0)
            self._set(p_tok, "color", np.array(tok.color))
            if tok.layers:
                # camadas visíveis empilhadas, de baixo pra cima, no mesmo plano
                ctx.depth_func = "<="
                self._set(p_tok, "use_tex", 1)
                show_front = tok.shows_front(cam_pos)  # câmera vendo a frente ou as costas?
                for layer in tok.layers:
                    if not layer.visible:
                        continue
                    if tok.fallen:
                        tex = self.images.get(layer.down_image)
                    else:
                        tex = self.images.get(layer.image_for(show_front)) or self.images.get(layer.front)
                    if tex is None:
                        continue
                    aspect = tex.size[0] / tex.size[1]
                    hw, hh = (half, half / aspect) if aspect > 1.0 else (half * aspect, half)
                    hw, hh = hw * tok.sx, hh * tok.sy
                    if tok.fallen:    # deitado no chão: a cabeça aponta pra onde o token encara
                        fx, fz = tok.facing
                        self._set(p_tok, "origin", np.array([tok.pos[0], gy + 0.09, tok.pos[1]]))
                        self._set(p_tok, "axis_x", np.array([-fz, 0.0, fx]) * hw)
                        self._set(p_tok, "axis_y", np.array([fx, 0.0, fz]) * hh)
                    else:
                        self._set(p_tok, "origin", np.array([tok.pos[0], gy + hh, tok.pos[1]]))
                        self._set(p_tok, "axis_x", right * hw)
                        self._set(p_tok, "axis_y", up * hh)
                    tex.use(0)
                    self.vao_token.render(moderngl.TRIANGLES)
                ctx.depth_func = "<"
            else:  # sem camadas: peão colorido
                self._set(p_tok, "origin", np.array([tok.pos[0], gy + height * tok.sy, tok.pos[1]]))
                self._set(p_tok, "axis_x", right * 0.5 * tok.sx)
                self._set(p_tok, "axis_y", up * height * tok.sy)
                self._set(p_tok, "use_tex", 0)
                self.vao_token.render(moderngl.TRIANGLES)

        # ícones de condição: fileira de selos virados pra câmera, acima da cabeça do token
        for tok in order:
            if not tok.conds or not scene.token_shown(tok):
                continue
            gy = scene.token_ground(tok)
            top = gy + (0.52 * 2 * tok.sy if tok.layers else 1.5 * 0.75 * tok.sy) + 0.25
            n = len(tok.conds)
            size = 0.16
            self._set(p_tok, "fade", 0.4 if tok.hidden else 1.0)
            self._set(p_tok, "use_tex", 1)
            for i, cid in enumerate(tok.conds):
                tex = self.images.get(icon_path(cid))
                if tex is None:
                    continue
                off = (i - (n - 1) / 2) * size * 2.2
                pos = np.array([tok.pos[0], top, tok.pos[1]]) + right * off
                self._set(p_tok, "origin", pos)
                self._set(p_tok, "axis_x", right * size)
                self._set(p_tok, "axis_y", up * size)
                tex.use(0)
                ctx.depth_func = "<="
                self.vao_token.render(moderngl.TRIANGLES)
                ctx.depth_func = "<"

        # textos do mapa (sempre legíveis: sem escurecer à noite)
        texts = [p for p in scene.special_props() if p.kind == "text" and p.text.strip() and scene.is_visible(p)]
        texts.sort(key=lambda p: -dist2(*p.center()))
        for p in texts:
            tex = self.texts.get(p.text, p.font)
            cx, cz = p.center()
            k = p.size[0]
            hh = 0.26 * k
            hw = hh * tex.size[0] / tex.size[1]
            tex.use(0)
            self._set(p_tok, "tex", 0)
            self._set(p_tok, "fade", 0.4 if p.hidden else 1.0)
            self._billboard((cx, p.elev + TEXT_HEIGHT, cz), hw, hh, right, up, 1, p.color, tint=p.color)

        for pr in scene.fx_prims:                               # textos da régua / ping / cursores (em pé, legíveis)
            if pr[0] != "text":
                continue
            (x, z), text, col = pr[1], pr[2], pr[3]
            try:
                tex = self.texts.get(text, "")
            except Exception:
                continue
            hh = 0.17
            hw = hh * tex.size[0] / tex.size[1]
            tex.use(0)
            self._set(p_tok, "tex", 0)
            self._set(p_tok, "fade", 1.0)
            ctx.depth_func = "<="
            self._billboard((x, scene.ground_at(x, z) + 0.45, z), hw, hh, right, up, 1, col, tint=(1.0, 1.0, 1.0))
            ctx.depth_func = "<"

        # brilhos (tochas ligadas, marcador de link): soma de luz, sem escrever profundidade
        self._set(p_tok, "fade", 1.0)
        ctx.depth_mask = False
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE
        for p in scene.special_props():
            if p.kind == "light" and scene.light_on(p) and scene.is_visible(p):
                cx, cz = p.center()
                k = 1.0 + (0.08 * math.sin(self.time * 13.0 + cx) if p.flicker else 0.0)
                if p.bare:                                   # só luz: nada aparece (o mestre vê um ponto editando)
                    if self.editing:
                        self._billboard((cx, p.elev + 1.05, cz), 0.10, 0.10, right, up, 3, (0.5, 0.9, 1.0), 0.9)
                    continue
                self._billboard((cx, p.elev + 1.05, cz), 0.8 * k, 0.8 * k, right, up, 3, p.color, 0.7)
                self._billboard((cx, p.elev + 1.05, cz), 0.14, 0.14, right, up, 3, (1.0, 0.95, 0.85), 1.0)
        for p, cx, cy, cz, radius, color in scene.emitters():       # objetos comuns que brilham
            if p.kind != "light":
                k = 1.0 + (0.08 * math.sin(self.time * 13.0 + cx) if p.flicker else 0.0)
                self._billboard((cx, cy, cz), 0.5 * k, 0.5 * k, right, up, 3, color, 0.45)
        for tok in scene.tokens:
            if tok.link and not tok.ride:
                self._billboard((tok.pos[0], scene.token_ground(tok) + 1.35 * tok.sy, tok.pos[1]), 0.13, 0.13, right, up, 3, (0.4, 0.7, 1.0), 1.0)
        for p in scene.special_props():
            if p.link and scene.is_visible(p):
                cx, cz = p.center()
                top = p.aabb()[1][1]
                self._billboard((cx, top + 0.3, cz), 0.13, 0.13, right, up, 3, (0.4, 0.7, 1.0), 1.0)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

        # clima (partículas)
        self._particles(env, vp, camera.target)
        ctx.depth_mask = True
        ctx.disable(moderngl.BLEND)

    # ------------------------------------------------------------------
    def _rain_pass(self, vp, center, strength, speed, wind, streak, H, color, alpha):
        p = self.p_rain
        self._set(p, "vp", vp)
        self._set(p, "center", center)
        self._set(p, "time", self.time)
        self._set(p, "strength", float(strength))
        self._set(p, "speed", speed)
        self._set(p, "wind", wind)
        self._set(p, "streak", np.array(streak, dtype=float))
        self._set(p, "H", H)
        self._set(p, "color", np.array(color, dtype=float))
        self._set(p, "base_alpha", alpha)
        self.vao_rain.render(moderngl.LINES)

    def _points_pass(self, vp, center, strength, color, fall, wob, H, psize, glow=0.0, spread=1.0, count=None,
                     additive=False):
        ctx = self.ctx
        if additive:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE
        p = self.p_snow
        self._set(p, "vp", vp)
        self._set(p, "center", center)
        self._set(p, "time", self.time)
        self._set(p, "strength", float(strength))
        self._set(p, "color", np.array(color, dtype=float))
        self._set(p, "fall", fall)
        self._set(p, "wob", wob)
        self._set(p, "H", H)
        self._set(p, "psize", psize)
        self._set(p, "glow", glow)
        self._set(p, "spread", spread)
        self.vao_snow.render(moderngl.POINTS, vertices=count or self.n_snow)
        if additive:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

    def _particles(self, env, vp, center):
        if self.rain > 0.01:
            self._rain_pass(vp, center, self.rain, 18.0, 0.0, (0.12, -0.9), 22.0, (0.7, 0.8, 1.0), 0.35)
        if self.storm > 0.01:  # chuva forte, de lado
            self._rain_pass(vp, center, self.storm, 27.0, 7.0, (0.8, -1.2), 22.0, (0.65, 0.75, 1.0), 0.5)
        if self.sand > 0.01:   # riscos horizontais baixos
            self._rain_pass(vp, center, self.sand, 0.4, 34.0, (2.4, -0.05), 6.0, (0.90, 0.74, 0.46), 0.55)
        if self.snow > 0.01:
            self._points_pass(vp, center, self.snow, (1.0, 1.0, 1.0), 1.6, 0.6, 16.0, 110.0)
        if self.ash > 0.01:
            self._points_pass(vp, center, self.ash, (0.32, 0.30, 0.30), 0.8, 1.2, 14.0, 95.0)
            self._points_pass(vp, center, self.ash * 0.9, (1.0, 0.45, 0.12), -1.5, 0.9, 12.0, 120.0,
                              glow=1.0, count=500, additive=True)
        fire = float(env.get("fireflies_night", 0.0))
        if fire > 0.01:
            self._points_pass(vp, center, min(fire, 1.0), (0.85, 1.0, 0.3), 0.0, 1.4, 3.2, 170.0,
                              glow=1.0, spread=0.5, count=380, additive=True)
