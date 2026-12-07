import sys
import os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vtt.scene import Scene, Prop

s = Scene()
s.hour = 15.0
fails = []
def add(cell, kind, **kw):
    size = kw.pop("size", None)
    p = s.add_prop(cell, size=size, kind=kind, **kw)
    if p is None:
        fails.append((cell, kind, kw))
    return p

X0, X1, Z0, Z1 = 0, 15, 0, 11            # casa 16 x 12 células
H1, SL, H2 = 2.8, 0.2, 2.8
UP = H1 + SL                              # chão do andar de cima = 3.0
ROOF = UP + H2
WALL = (0.95, 0.9, 0.8)
INW = (0.92, 0.9, 0.85)
WOOD = (0.8, 0.6, 0.4)
FRONT = Z1
DOOR_X = 8

# ---- quintal e caminho
for x in range(-4, 20):
    for z in range(-4, 16):
        if not (X0 <= x <= X1 and Z0 <= z <= Z1):
            add((x, z), "floor", color=(0.6, 0.85, 0.5), tex="@grama", size=(1, 0.05, 1))
for z in range(Z1 + 1, 16):
    for x in (DOOR_X - 1, DOOR_X):
        add((x, z), "floor", color=(0.9, 0.9, 0.9), tex="@pedra", elev=0.02, size=(1, 0.05, 1))
for x in range(X0 - 1, X1 + 2):                                   # varanda de pedra na frente
    for z in (Z1 + 1,):
        add((x, z), "floor", color=(0.85, 0.85, 0.85), tex="@pedra", elev=0.02, size=(1, 0.05, 1))

stairwell = {(x, z) for x in (7, 8) for z in range(3, 8)}          # escada: x 7-8, z 3-7, sobe pro +z; embaixo (z 1-2) e ao lado (x=9) é térreo livre

# ---- pisos do térreo por cômodo
def room_floor(x0, z0, x1, z1, tex, color):
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            add((x, z), "floor", color=color, tex=tex, size=(1, 0.05, 1))
room_floor(1, 6, 5, 10, "@madeira", (1.0, 0.95, 0.85))     # sala
room_floor(1, 1, 5, 5, "@ladrilho", (0.95, 0.95, 0.9))     # cozinha
room_floor(6, 1, 10, 10, "@pedra", (0.95, 0.92, 0.88))     # hall + escada (inclui paredes x=6 e x=10)
room_floor(11, 6, 14, 10, "@madeira", (0.95, 0.85, 0.7))   # jantar
room_floor(11, 1, 14, 5, "@madeira", (0.85, 0.75, 0.65))   # escritório
for x in range(X0, X1 + 1):                                         # chão sob as paredes externas
    for z in range(Z0, Z1 + 1):
        if x in (X0, X1) or z in (Z0, Z1):
            add((x, z), "floor", color=(0.8, 0.8, 0.8), tex="@pedra", size=(1, 0.05, 1))
        # laje do andar de cima: pisável (slab)
        if (x, z) not in stairwell:
            inner = X0 < x < X1 and Z0 < z < Z1
            add((x, z), "slab", color=(0.95, 0.88, 0.75) if inner else (0.85, 0.85, 0.8),
                tex="@madeira" if inner else "@reboco", elev=H1, size=(1, SL, 1))

# ---- paredes
def wall(c, elev, h, color=WALL, tex="@reboco"):
    add(c, "wall", size=(1, h, 1), elev=elev, color=color, tex=tex)
def door(c, elev, orient):
    add(c, "door", orient=orient, size=(1.0, 2.1, 0.25), elev=elev, color=WOOD, tex="@madeira")
def solid_or_window(c, elev, h, window, color=WALL, tex="@reboco"):
    if window:
        wall(c, elev, 0.9, color, tex)                       # peitoril
        wall(c, elev + 1.9, h - 1.9, color, tex)             # verga; o vão fica no meio
    else:
        wall(c, elev, h, color, tex)

ext = [(x, z) for x in range(X0, X1 + 1) for z in range(Z0, Z1 + 1) if x in (X0, X1) or z in (Z0, Z1)]
win_g = {(3, FRONT), (5, FRONT), (11, FRONT), (13, FRONT), (0, 3), (0, 8), (15, 3), (15, 8), (3, 0), (12, 0)}
win_u = {(3, FRONT), (5, FRONT), (8, FRONT), (11, FRONT), (13, FRONT), (0, 3), (0, 8), (15, 3), (15, 8), (3, 0), (12, 0)}
for c in ext:
    if c == (DOOR_X, FRONT):
        door(c, 0, 0)
    else:
        solid_or_window(c, 0, H1, c in win_g, tex="@tijolo" if c[1] != FRONT else "@reboco")
    solid_or_window(c, UP, H2, c in win_u)

# internas, térreo
for z in range(1, 11):                                # x=6: sala | hall, porta em (6,8)
    door((6, z), 0, 1) if z == 8 else wall((6, z), 0, H1, INW)
for z in range(1, 11):                                # x=10: hall | jantar/escritório, porta em (10,8) e (10,3)
    door((10, z), 0, 1) if z in (8, 3) else wall((10, z), 0, H1, INW)
for x in range(1, 6):                                 # z=5: cozinha | sala, porta em (3,5)
    door((x, 5), 0, 0) if x == 3 else wall((x, 5), 0, H1, INW)
for x in range(11, 15):                               # z=5: escritório | jantar, porta em (12,5)
    door((x, 5), 0, 0) if x == 12 else wall((x, 5), 0, H1, INW)
# internas, andar de cima
for z in range(1, 11):                                # x=6: quarto casal | hall, porta (6,8)
    door((6, z), UP, 1) if z == 8 else wall((6, z), UP, H2, INW)
for z in range(1, 11):                                # x=10: hall | quartos, portas (10,8) e (10,3)
    door((10, z), UP, 1) if z in (8, 3) else wall((10, z), UP, H2, INW)
for x in range(11, 15):                               # z=5: banheiro | quarto 2, porta (12,5)
    door((x, 5), UP, 0) if x == 12 else wall((x, 5), UP, H2, INW)
for c in [(9, z) for z in range(3, 8)] + [(7, 2), (8, 2)]:   # guarda-corpo do vão da escada
    wall(c, UP, 1.0, (0.6, 0.45, 0.3), "@madeira")

# ---- escada: 2 de largura x 5 de comprimento, sobe pro +z e chega no patamar (z=8); pé dela em z=3, com espaço livre atrás (z 1-2)
add((7, 3), "stairs", size=(2.0, UP, 5.0), orient=0, color=(0.9, 0.8, 0.65), tex="@madeira")

# ---- teto/telhado
for x in range(X0, X1 + 1):
    for z in range(Z0, Z1 + 1):
        add((x, z), "ceiling", elev=ROOF, size=(1, 0.2, 1), color=(0.75, 0.4, 0.3), tex="@tijolo")

# ---- móveis
def furn(cell, size, color, elev=0.0, tex="@madeira"):
    add(cell, "box", size=size, color=color, elev=elev, tex=tex)
# térreo: sala
furn((2, 9), (3.0, 0.5, 1.0), (0.45, 0.5, 0.7), tex="@reboco")      # sofá
furn((3, 7), (2.0, 0.4, 1.0), (0.7, 0.5, 0.35))                     # mesa de centro
furn((1, 6), (1.0, 1.8, 2.0), (0.55, 0.4, 0.3))                     # estante
# cozinha
furn((1, 1), (5.0, 0.9, 1.0), (0.85, 0.85, 0.9), tex="@metal")      # bancada
furn((2, 3), (2.0, 0.85, 1.0), (0.8, 0.65, 0.5))                    # ilha
# jantar
furn((12, 7), (2.0, 0.8, 3.0), (0.7, 0.5, 0.35))                    # mesa grande
# escritório
furn((12, 1), (2.0, 0.8, 1.0), (0.6, 0.45, 0.3))                    # mesa de trabalho
furn((14, 2), (1.0, 1.8, 3.0), (0.5, 0.38, 0.28))                   # estante
# andar de cima: quarto do casal
furn((2, 2), (2.0, 0.6, 2.0), (0.6, 0.7, 0.95), elev=UP, tex="@reboco")   # cama
furn((1, 8), (1.0, 2.0, 2.0), (0.55, 0.4, 0.3), elev=UP)                  # guarda-roupa
furn((4, 2), (1.0, 0.5, 1.0), (0.6, 0.45, 0.3), elev=UP)                  # criado-mudo
# banheiro
furn((14, 1), (1.0, 0.6, 3.0), (0.9, 0.95, 1.0), elev=UP, tex="@ladrilho")  # banheira
# quarto 2
furn((12, 8), (2.0, 0.6, 1.0), (0.7, 0.55, 0.4), elev=UP)                 # cama
furn((14, 10), (1.0, 0.8, 1.0), (0.6, 0.45, 0.3), elev=UP)                # mesinha

# ---- luzes
for c, e in (((3, 8), 0.0), ((3, 3), 0.0), ((8, 8), 0.0), ((12, 8), 0.0), ((12, 3), 0.0),
             ((3, 5), UP), ((8, 8), UP), ((12, 8), UP), ((12, 3), UP)):
    s.props.append(Prop(cell=c, kind="light", elev=e, radius=7.0, color=(1.0, 0.8, 0.5), flicker=False, size=(1, 1, 1)))
# ---- plantas
for c in ((-2, 2), (-2, 8), (17, 2), (17, 8), (3, 14), (13, 14), (-2, 13), (17, 13)):
    add(c, "plant", color=(0.2, 0.55, 0.25), size=(1.2, 1.8, 1.2))
s.save(sys.argv[1])
print("falhas:", fails)
print(len(s.props), "objetos")
