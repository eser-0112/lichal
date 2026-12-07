"""Texturas de paredes e construções: algumas embutidas (geradas por código, sem arquivos) e as importadas
(imagem reduzida pra 256x256 e guardada em textures/)."""
import os

import numpy as np

from .images import ROOT, normalize_path, resolve

SIZE = 256
TEX_DIR = os.path.join(ROOT, "textures")
PRESETS = [("@tijolo", "Tijolo"), ("@pedra", "Pedra"), ("@madeira", "Madeira"), ("@ladrilho", "Ladrilho"),
           ("@reboco", "Reboco"), ("@terra", "Terra"), ("@metal", "Metal"), ("@grama", "Grama")]
LABELS = dict(PRESETS)


def _noise(rng, n, octaves=4):
    """Ruído suave que repete nas bordas (soma de grades pequenas esticadas)."""
    out = np.zeros((SIZE, SIZE), dtype="f4")
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        k = 4 * 2 ** o
        g = rng.random((k, k)).astype("f4")
        big = np.kron(g, np.ones((SIZE // k, SIZE // k), dtype="f4"))
        # suaviza (borda circular) pra não ficar em blocos
        for _ in range(2 + o):
            big = (big + np.roll(big, 1, 0) + np.roll(big, -1, 0) + np.roll(big, 1, 1) + np.roll(big, -1, 1)) / 5.0
        out += big * amp
        tot += amp
        amp *= 0.5
    return out / tot


def _rgb(base, v):
    return np.clip(np.asarray(base, dtype="f4")[None, None, :] * v[:, :, None], 0, 1)


def generate(name):
    """(256, 256, 3) uint8 da textura embutida; None se o nome não existe."""
    rng = np.random.default_rng(sum(map(ord, name)))
    y, x = np.mgrid[0:SIZE, 0:SIZE]
    n = _noise(rng, 4)
    if name == "@tijolo":
        rows, bw, bh = 8, 64, 32
        r = y // bh
        xs = (x + (r % 2) * (bw // 2)) % bw
        mortar = (xs < 3) | ((y % bh) < 3)
        tone = 0.8 + 0.35 * rng.random((rows, 8))[r % rows, ((x + (r % 2) * (bw // 2)) // bw) % 8]
        v = np.where(mortar, 0.55, tone * (0.85 + 0.3 * n)).astype("f4")
        img = _rgb((0.70, 0.36, 0.26), v)
        img[mortar] = (0.62, 0.60, 0.56)
    elif name == "@pedra":
        bw, bh = 128, 64
        r = y // bh
        xs = (x + (r % 2) * 40) % bw
        edge = (xs < 3) | ((y % bh) < 3)
        tone = 0.75 + 0.3 * rng.random((4, 3))[r % 4, ((x + (r % 2) * 40) // bw) % 3]
        v = np.where(edge, 0.45, tone * (0.8 + 0.4 * n))
        img = _rgb((0.55, 0.55, 0.57), v.astype("f4"))
    elif name == "@madeira":
        pw = 64
        p = x // pw
        grain = 0.85 + 0.15 * np.sin((y * 0.07 + n * 9.0 + p * 2.3))
        gap = (x % pw) < 2
        v = np.where(gap, 0.4, grain * (0.85 + 0.25 * rng.random(4)[p % 4])).astype("f4")
        img = _rgb((0.62, 0.42, 0.24), v)
    elif name == "@ladrilho":
        t = 64
        edge = ((x % t) < 3) | ((y % t) < 3)
        chk = ((x // t + y // t) % 2).astype("f4")
        v = np.where(edge, 0.5, 0.82 + 0.16 * chk) * (0.96 + 0.08 * n)
        img = _rgb((0.78, 0.76, 0.70), v.astype("f4"))
    elif name == "@reboco":
        img = _rgb((0.86, 0.82, 0.74), (0.88 + 0.22 * n).astype("f4"))
    elif name == "@terra":
        img = _rgb((0.46, 0.34, 0.24), (0.7 + 0.6 * n).astype("f4"))
    elif name == "@metal":
        streak = 0.9 + 0.1 * np.sin(y * 0.9 + n * 6.0)
        rivet = (((x % 64) - 32) ** 2 + ((y % 64) - 32) ** 2 < 25)
        v = (streak * (0.9 + 0.15 * n)).astype("f4")
        img = _rgb((0.62, 0.65, 0.70), v)
        img[rivet] = (0.35, 0.37, 0.40)
    elif name == "@grama":
        blades = rng.random((SIZE, SIZE)).astype("f4")
        v = 0.65 + 0.5 * (0.5 * n + 0.5 * blades)
        img = _rgb((0.30, 0.55, 0.24), v)
    else:
        return None
    return (np.clip(img, 0, 1) * 255).astype("u1")


def load(name):
    """(256, 256, 3) uint8 da textura `name` (embutida ou arquivo); None se não deu."""
    if not name:
        return None
    if name.startswith("@"):
        return generate(name)
    try:
        from PIL import Image
        with Image.open(resolve(name)) as im:
            im = im.convert("RGB").resize((SIZE, SIZE), Image.LANCZOS)
            return np.asarray(im, dtype="u1")
    except Exception:
        return None


def label(name):
    if not name:
        return "nenhuma"
    if name in LABELS:
        return LABELS[name]
    return os.path.splitext(os.path.basename(name))[0][:14]


def imported():
    if not os.path.isdir(TEX_DIR):
        return []
    return [normalize_path(os.path.join(TEX_DIR, f)) for f in sorted(os.listdir(TEX_DIR))
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp"))]


def options():
    return [""] + [n for n, _ in PRESETS] + imported()


def import_texture(src):
    """Reduz a imagem pra 256x256 e guarda em textures/. Devolve o caminho normalizado."""
    from PIL import Image
    os.makedirs(TEX_DIR, exist_ok=True)
    base = os.path.splitext(os.path.basename(src))[0] or "textura"
    dest = os.path.join(TEX_DIR, base + ".png")
    i = 2
    while os.path.exists(dest):
        dest = os.path.join(TEX_DIR, f"{base}_{i}.png")
        i += 1
    with Image.open(src) as im:
        im.convert("RGB").resize((SIZE, SIZE), Image.LANCZOS).save(dest)
    return normalize_path(dest)
