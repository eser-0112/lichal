"""Importar mapas: copia a imagem pra pasta da sala (limitando o tamanho) e tenta adivinhar o tamanho da grade."""
import os
import shutil

import numpy as np

from .images import normalize_path

MAX_IMPORT_SIDE = 4096     # imagens maiores que isso são reduzidas (a grade é recalculada junto)
PPC_RANGE = (8.0, 400.0)   # pixels por célula aceitos


def _period(signal, lo=7, hi=300):
    """Período dominante de um sinal 1D (autocorrelação). None se não achar nada convincente."""
    s = signal - signal.mean()
    n = len(s)
    if n < lo * 4 or not s.any():
        return None
    f = np.fft.rfft(s, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    ac = ac / max(ac[0], 1e-9)
    hi = min(hi, n // 3)
    if hi <= lo:
        return None
    seg = ac[lo:hi]
    best = float(seg.max())
    if best < 0.05:
        return None
    for i, v in enumerate(seg):  # o primeiro pico forte é o período fundamental (os outros são múltiplos)
        lag = i + lo
        if v >= 0.7 * best and 0 < i < len(seg) - 1 and v >= seg[i - 1] and v >= seg[i + 1]:
            # refina com os vizinhos (interpolação parabólica)
            a, b, c = ac[lag - 1], ac[lag], ac[lag + 1]
            d = a - 2 * b + c
            return lag + (0.5 * (a - c) / d if d else 0.0)
    return None


def guess_ppc(img):
    """Pixels por célula, chutado a partir das linhas da grade desenhadas na imagem. None se não achar."""
    gray = img.convert("L")
    k = max(1, max(gray.size) // 1600)
    if k > 1:
        gray = gray.reduce(k)  # média por blocos: não perde as linhas finas da grade
    g = np.asarray(gray, dtype=np.float32)
    px = _period(np.abs(np.diff(g, axis=1)).sum(axis=0))
    pz = _period(np.abs(np.diff(g, axis=0)).sum(axis=1))
    found = [p * k for p in (px, pz) if p]
    if not found:
        return None
    if len(found) == 2 and abs(found[0] - found[1]) / max(found) > 0.12:
        return None   # eixos discordam: melhor não chutar
    return float(sum(found) / len(found))


def import_image(src, dest_dir):
    """Copia `src` pra `dest_dir` (reduzindo se for enorme). Devolve (caminho normalizado, px_w, px_h, fator, ppc_chutado)."""
    from PIL import Image

    os.makedirs(dest_dir, exist_ok=True)
    base, ext = os.path.splitext(os.path.basename(src))
    name, n = base + ".png", 2
    while os.path.exists(os.path.join(dest_dir, name)):
        name, n = f"{base}-{n}.png", n + 1
    dest = os.path.join(dest_dir, name)
    img = Image.open(src)
    animated = int(getattr(img, "n_frames", 1) or 1) > 1
    if animated:                    # GIF/WebP/APNG animado: guarda o arquivo como está pra continuar animando
        ext = os.path.splitext(src)[1].lower()
        if ext not in (".gif", ".webp", ".apng", ".png"):
            ext = ".gif"
        name, n = base + ext, 2
        while os.path.exists(os.path.join(dest_dir, name)):
            name, n = f"{base}-{n}{ext}", n + 1
        dest = os.path.join(dest_dir, name)
        img.seek(0)
        size = img.size
        shutil.copyfile(src, dest)
        return normalize_path(dest), size[0], size[1], 1.0, None
    img.load()
    factor = 1.0
    if max(img.size) > MAX_IMPORT_SIDE:
        factor = MAX_IMPORT_SIDE / max(img.size)
        img = img.resize((max(1, round(img.size[0] * factor)), max(1, round(img.size[1] * factor))), Image.LANCZOS)
    ppc = guess_ppc(img)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")
    if factor == 1.0 and ext.lower() == ".png":
        shutil.copyfile(src, dest)
    else:
        img.save(dest)
    return normalize_path(dest), img.size[0], img.size[1], factor, ppc
