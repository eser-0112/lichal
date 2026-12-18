"""Estrutura de teste: boteco no térreo (nível 0) e, escondido embaixo do chão (2,4 m abaixo), o porão (cômodos, corredor, salão, enfermaria, cassino...).
Cada célula = 25 px do mapa de referência. Gera examples/porao_boteco.json."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vtt.scene import Scene

PX, OX, OY = 25, 20, 20
INSET = 8
UP = 2.4            # altura do térreo (boteco) acima do porão
SL = 0.15
HW = 2.4


def cx(x): return int(round((x - OX) / PX))
def cz(y): return int(round((y - OY) / PX))


# (id, nome, retângulo em px, cor, textura, nível)  -- os de baixo (listados depois) mandam
ROOMS = [
    (1, "altar", (20, 145, 145, 250), (0.30, 0.22, 0.12), "@madeira", 0),
    (2, "quarto-esq", (65, 265, 145, 360), (0.35, 0.35, 0.33), "@pedra", 0),
    (3, "dormitorio", (145, 115, 550, 395), (0.40, 0.40, 0.38), "@pedra", 0),
    (4, "q1", (150, 40, 240, 115), (0.45, 0.45, 0.42), "@pedra", 0),
    (5, "q2", (250, 40, 340, 115), (0.45, 0.45, 0.42), "@pedra", 0),
    (6, "q3", (350, 40, 445, 115), (0.45, 0.45, 0.42), "@pedra", 0),
    (7, "q4", (455, 40, 545, 115), (0.45, 0.45, 0.42), "@pedra", 0),
    (8, "c1", (195, 170, 290, 260), (0.45, 0.45, 0.42), "@pedra", 0),
    (9, "c2", (305, 170, 400, 260), (0.45, 0.45, 0.42), "@pedra", 0),
    (10, "c3", (405, 170, 505, 260), (0.45, 0.45, 0.42), "@pedra", 0),
    (11, "c4", (195, 265, 290, 345), (0.45, 0.45, 0.42), "@pedra", 0),
    (12, "c5", (305, 265, 400, 345), (0.45, 0.45, 0.42), "@pedra", 0),
    (13, "c6", (405, 265, 505, 345), (0.45, 0.45, 0.42), "@pedra", 0),
    (14, "q5", (150, 395, 245, 475), (0.45, 0.45, 0.42), "@pedra", 0),
    (15, "q6", (250, 395, 345, 475), (0.45, 0.45, 0.42), "@pedra", 0),
    (16, "q7", (355, 395, 450, 475), (0.45, 0.45, 0.42), "@pedra", 0),
    (17, "q8", (455, 395, 550, 475), (0.45, 0.45, 0.42), "@pedra", 0),
    (18, "banheiro-a", (560, 140, 635, 225), (0.50, 0.50, 0.48), "@ladrilho", 0),
    (19, "banheiro-b", (560, 285, 635, 370), (0.50, 0.50, 0.48), "@ladrilho", 0),
    (20, "corredor", (555, 235, 1310, 285), (0.45, 0.47, 0.44), "@pedra", 0),
    (21, "laboratorio", (705, 25, 860, 235), (0.45, 0.65, 0.70), "@ladrilho", 0),
    (22, "sala-roxa", (875, 25, 1125, 235), (0.35, 0.18, 0.45), "@madeira", 0),
    (23, "biblioteca", (1140, 25, 1300, 235), (0.65, 0.35, 0.18), "@madeira", 0),
    (24, "ritual", (1310, 25, 1470, 275), (0.12, 0.28, 0.22), "@pedra", 0),
    (25, "salao", (705, 290, 1470, 555), (0.45, 0.48, 0.45), "@pedra", 0),
    (25, "salao-b", (1180, 540, 1470, 630), (0.45, 0.48, 0.45), "@pedra", 0),
    (27, "banheiro-c", (705, 285, 835, 395), (0.80, 0.80, 0.82), "@ladrilho", 0),
    (28, "enfermaria", (705, 560, 1165, 855), (0.75, 0.80, 0.72), "@ladrilho", 0),
    (29, "cassino", (1180, 630, 1470, 855), (0.12, 0.13, 0.12), "@ladrilho", 0),
    (30, "escada", (595, 410, 705, 525), (0.40, 0.25, 0.18), "@madeira", 0),
    (31, "boteco", (240, 525, 650, 855), (0.42, 0.30, 0.20), "@madeira", 1),
]
# portas (kind "d") e aberturas sem porta ("o"): retângulo em px; as paredes dentro dele viram porta/vão
GAPS = [
    ("o", (545, 235, 565, 285)),                        # dormitório -> corredor
    ("d", (555, 165, 570, 195)), ("d", (555, 315, 570, 345)),   # banheiros
    ("d", (770, 225, 800, 245)), ("d", (975, 225, 1005, 245)), ("d", (1205, 225, 1235, 245)),   # salas -> corredor
    ("d", (1295, 240, 1320, 270)),                      # corredor -> ritual
    ("o", (705, 280, 770, 295)),                        # corredor -> salão (vão largo)
    ("d", (825, 340, 845, 370)),                        # banheiro do salão
    ("d", (880, 548, 920, 568)), ("d", (1280, 620, 1320, 640)),   # enfermaria / cassino
    ("o", (695, 435, 715, 470)),                        # salão -> escada
    ("o", (595, 515, 655, 535)),                        # escada -> boteco (topo)
    ("d", (160, 100, 230, 125)), ("d", (260, 100, 330, 125)), ("d", (360, 100, 435, 125)), ("d", (465, 100, 535, 125)),
    ("d", (160, 370, 235, 410)), ("d", (260, 370, 335, 410)), ("d", (365, 370, 440, 410)), ("d", (465, 370, 540, 410)),
    ("o", (205, 148, 280, 190)), ("o", (315, 148, 390, 190)), ("o", (415, 148, 495, 190)),
    ("o", (205, 330, 280, 372)), ("o", (315, 330, 390, 372)), ("o", (415, 330, 495, 372)),
    ("d", (405, 845, 475, 875)),                        # saída do boteco pra rua
    ("d", (125, 175, 190, 215)), ("d", (125, 290, 190, 330)),   # altar / quarto esquerdo
]

W, H = cx(1480) + 2, cz(865) + 2
grid = {}
for rid, name, (x0, y0, x1, y1), *_ in ROOMS:
    for gx in range(cx(x0) - 1, cx(x1) + 2):
        for gz in range(cz(y0) - 1, cz(y1) + 2):
            px, py = OX + gx * PX + PX / 2, OY + gz * PX + PX / 2
            if x0 + INSET <= px <= x1 - INSET and y0 + INSET <= py <= y1 - INSET:
                grid[(gx, gz)] = rid
info = {r[0]: r for r in ROOMS}
walls = set()
for (gx, gz), rid in list(grid.items()):         # entre dois cômodos que se encostam, vira parede a célula do mais antigo
    for dx, dz in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        o = grid.get((gx + dx, gz + dz))
        if o and o != rid and o > rid:
            walls.add((gx, gz))
for (gx, gz) in list(grid):
    if (gx, gz) in walls:
        del grid[(gx, gz)]
for (gx, gz) in list(grid):                      # anel de parede em volta do que sobrou
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            c = (gx + dx, gz + dz)
            if c not in grid:
                walls.add(c)
doors, opens = set(), set()
for kind, (x0, y0, x1, y1) in GAPS:
    for c in list(walls):
        px, py = OX + c[0] * PX + PX / 2, OY + c[1] * PX + PX / 2
        if x0 <= px <= x1 and y0 <= py <= y1:
            walls.discard(c)
            (doors if kind == "d" else opens).add(c)


def level(c):                                    # 1 se a célula (ou a vizinha) é do térreo
    return 1 if grid.get(c) and info[grid[c]][5] == 1 else 0


s = Scene()
s.hour = 12.0
n = 0


def add(cell, kind, **kw):
    global n
    p = s.add_prop(cell, size=kw.pop("size", None), kind=kind, **kw)
    if p is None:
        print("falhou", cell, kind)
    return p


# aberturas: ficam livres; as encostadas no boteco são o patamar de cima da escada
for c in opens | doors:
    near = [grid.get((c[0] + dx, c[1] + dz)) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    lvl = 1 if any(r and info[r][5] == 1 for r in near) and c in opens else 0
    grid[c] = 31 if lvl else 3
    if lvl == 0 and c in doors:
        grid[c] = next((r for r in near if r), 3)
WALL = (0.28, 0.27, 0.30)
COVER = (0.36, 0.35, 0.33)
stair_cells = set()
esc = sorted(c for c, r in grid.items() if r == 30)
if esc:
    xs = sorted({c[0] for c in esc})
    zs = sorted({c[1] for c in esc})
    x0, z0 = xs[0], zs[0]
    wd = min(2, len(xs))
    ln = len(zs)
    stair_cells = {(x0 + i, z0 + j) for i in range(wd) for j in range(ln)}
# --- o porão fica ABAIXO do chão (y = -UP): o terreno é escavado embaixo dele e uma tampa de laje (no nível 0) o esconde
base = {c for c, r in grid.items() if info[r][5] == 0}
wall_lv = {}
for c in walls:
    adj = {level((c[0] + dx, c[1] + dz)) for dx in (-1, 0, 1) for dz in (-1, 0, 1) if grid.get((c[0] + dx, c[1] + dz))}
    wall_lv[c] = adj
pit = base | {c for c, a in wall_lv.items() if 0 in a}
for (x, z) in {(c[0] + i, c[1] + j) for c in pit for i in (0, 1) for j in (0, 1)}:
    if all((x - i, z - j) in pit for i in (0, 1) for j in (0, 1)):
        s.terrain[(x, z)] = -UP
for c, rid in grid.items():
    _, name, _, col, tex, lv = info[rid]
    if lv == 1:                                   # boteco: no chão (nível 0)
        add(c, "floor", color=col, tex=tex, elev=0.0, size=(1, 0.05, 1))
    elif c not in stair_cells:                    # porão: chão embaixo + tampa em cima
        add(c, "floor", color=col, tex=tex, elev=-UP, size=(1, 0.02, 1))
        add(c, "slab", color=COVER, tex="@pedra", elev=-SL, size=(1, SL, 1))
if stair_cells:
    st = add((x0, z0), "stairs", size=(wd, UP, ln), orient=0, elev=-UP, color=(0.45, 0.30, 0.20), tex="@madeira")
    for c in stair_cells:
        add(c, "floor", color=(0.30, 0.22, 0.15), tex="@madeira", elev=-UP, size=(1, 0.02, 1)) if False else None
for c, adj in wall_lv.items():
    if adj == {1}:                                # parede só do boteco: no chão
        add(c, "wall", elev=0, size=(1, HW, 1), color=WALL, tex="@tijolo")
    elif adj == {0, 1}:                           # entre porão e boteco: do fundo do porão até o teto do boteco
        add(c, "wall", elev=-UP, size=(1, UP + HW, 1), color=WALL, tex="@tijolo")
    else:                                         # só do porão: do fundo até o nível do chão
        add(c, "wall", elev=-UP, size=(1, UP, 1), color=WALL, tex="@tijolo")
for c in doors:
    horiz = (c[0] - 1, c[1]) in walls or (c[0] + 1, c[1]) in walls
    vert = (c[0], c[1] - 1) in walls or (c[0], c[1] + 1) in walls
    add(c, "door", orient=0 if horiz and not vert else 1 if vert else 0, size=(1.0, 2.1, 0.25),
        elev=0 if level(c) else -UP, color=(0.45, 0.28, 0.14), tex="@madeira")

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "porao_boteco.json")
s.save(out)
print("props", len(s.props), "grid", W, H, "->", out)
