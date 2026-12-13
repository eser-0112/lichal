"""Cache de imagens -> texturas OpenGL (compartilhado entre o mundo 3D e a UI).
As texturas ficam com alfa pré-multiplicado, pra mipmaps não deixarem halo claro nas bordas."""
import bisect
import os
import time

import moderngl
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TOKENS_DIR = os.path.join(ROOT, "tokens")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".apng", ".jfif")
MAX_SIDE = 2000           # lado máximo (px) de cada imagem; dá pra mudar em settings.json ("max_image_side")
SIDE_MIN, SIDE_MAX = 256, 4096
BIG_SIDE = 2600           # imagens que um mod marcou como 'grandes' (ex.: páginas de ficha) mantêm mais resolução
ANIM_SIDE = 384          # quadros de animações são reduzidos mais (memória: tudo fica em texturas)
ANIM_MAX_FRAMES = 120
MAX_PIXELS = 60_000_000  # recusa imagens enormes (decodificar estoura a memória)
MAX_FILE = 64 * 1024 * 1024
MIN_FRAME_MS = 20


side_limit = MAX_SIDE


def set_max_side(n):
    """Muda o lado máximo das imagens (vale pras que forem carregadas daqui pra frente)."""
    global side_limit
    try:
        side_limit = max(SIDE_MIN, min(SIDE_MAX, int(n)))
    except (TypeError, ValueError):
        side_limit = MAX_SIDE
    return side_limit


def resolve(path):
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


# Cópia de segurança das imagens que já foram carregadas: se o arquivo original for apagado ou mudar de pasta,
# o token continua aparecendo (e dá pra exportar o personagem em .json) usando a cópia guardada aqui.
KEEP_DIR = os.path.join(ROOT, "imagens_guardadas")


def _keep_path(full):
    import hashlib
    key = hashlib.sha1(os.path.abspath(full).encode("utf-8", "replace")).hexdigest()[:24]
    return os.path.join(KEEP_DIR, key + os.path.splitext(full)[1].lower())


def guardar(path):
    """Copia a imagem pra pasta de segurança (uma vez só). Nunca levanta erro: guardar é só um bônus."""
    try:
        full = resolve(str(path))
        dest = _keep_path(full)
        if os.path.abspath(full).startswith(KEEP_DIR) or os.path.exists(dest) or not os.path.isfile(full):
            return
        if os.path.getsize(full) > MAX_FILE:
            return
        import shutil
        os.makedirs(KEEP_DIR, exist_ok=True)
        shutil.copyfile(full, dest + ".tmp")
        os.replace(dest + ".tmp", dest)
    except OSError:
        pass


def recuperar(path):
    """Caminho da cópia guardada de uma imagem que sumiu (ou None)."""
    try:
        dest = _keep_path(resolve(str(path)))
    except Exception:
        return None
    return dest if os.path.isfile(dest) else None


def normalize_path(path):
    """Caminhos dentro do projeto viram relativos (a pasta pode ser movida); o resto fica absoluto."""
    absp = os.path.abspath(os.path.expanduser(path))
    if absp.startswith(ROOT + os.sep):
        return os.path.relpath(absp, ROOT)
    return absp


def is_image(path):
    return path.lower().endswith(IMAGE_EXTS)


def open_image(src):
    """Abre com o PIL conferindo tamanho e integridade. `src` = caminho ou arquivo em memória.
    Levanta ValueError com uma frase em português."""
    from PIL import Image, UnidentifiedImageError

    if isinstance(src, (str, os.PathLike)):
        full = resolve(str(src))
        if not os.path.isfile(full):
            full = recuperar(full)           # original apagado: usa a cópia guardada
            if full is None:
                raise ValueError("o arquivo não existe")
        if os.path.getsize(full) > MAX_FILE:
            raise ValueError("arquivo grande demais (máx. 64 MB)")
        src = full
    try:
        img = Image.open(src)
        w, h = img.size
        if w < 1 or h < 1:
            raise ValueError("imagem vazia")
        if w * h > MAX_PIXELS:
            raise ValueError(f"imagem grande demais ({w}x{h}); reduza antes")
        img.load()                       # pega arquivo cortado/corrompido agora, não na hora de desenhar
        if hasattr(src, "seek"):
            src.seek(0)
        img = Image.open(src)
    except ValueError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError) as e:
        raise ValueError("não é uma imagem válida (ou está corrompida)") from e
    except (OSError, SyntaxError, EOFError) as e:
        raise ValueError("arquivo de imagem corrompido ou cortado") from e
    return img


def check_image(path):
    """Levanta ValueError (frase em português) se o arquivo não serve como imagem de token/mapa."""
    if not is_image(str(path)):
        raise ValueError("formato não suportado (use png, jpg, webp, gif...)")
    open_image(path)


def _rgba(frame):
    """Qualquer modo do PIL -> RGBA 8 bits (PNG de 16 bits e cinza não ficam estourados)."""
    from PIL import Image

    if frame.mode in ("I", "I;16", "I;16L", "I;16B", "F"):
        arr = np.asarray(frame, dtype=np.float32)
        top = 65535.0 if arr.max() > 255 else 255.0
        frame = Image.fromarray(np.clip(arr / top * 255.0, 0, 255).astype("u1"), "L")
    return frame.convert("RGBA")


def load_frames(src, max_side=None, anim_side=ANIM_SIDE, max_frames=ANIM_MAX_FRAMES):
    """[(imagem RGBA, duração em ms)]: um quadro pra imagem parada, vários pra GIF/WebP/APNG animado.
    Respeita a rotação do EXIF (foto de celular) e reduz pra caber na textura."""
    from PIL import ImageOps, ImageSequence

    max_side = max_side or side_limit
    img = open_image(src)
    n = int(getattr(img, "n_frames", 1) or 1)
    out = []
    if n > 1:
        step = max(1, -(-n // max_frames))  # animações longas pulam quadros (somando o tempo deles)
        acc = 0
        for i, fr in enumerate(ImageSequence.Iterator(img)):
            ms = max(int(fr.info.get("duration", 100) or 100), MIN_FRAME_MS)
            acc += ms
            if i % step == 0:
                f = _rgba(fr.copy())
                f.thumbnail((anim_side, anim_side))
                out.append((f, acc))
                acc = 0
    if len(out) <= 1:
        try:
            img.seek(0)
        except EOFError:
            pass
        f = _rgba(ImageOps.exif_transpose(img) if n == 1 else img)
        f.thumbnail((max_side, max_side))
        return [(f, 0)]
    return out


def scan_folder(folder=TOKENS_DIR):
    if not os.path.isdir(folder):
        return []
    names = sorted(n for n in os.listdir(folder) if is_image(n))
    return [normalize_path(os.path.join(folder, n)) for n in names]


def pretty_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Imagem"


class ImageCache:
    def __init__(self, ctx):
        self.ctx = ctx
        self._tex = {}
        self._anim = {}
        self._warned = set()
        self.big = set()         # caminhos carregados em resolução maior (um mod preenche)
        self.bytes = 0           # estimativa da memória de vídeo gasta com as imagens (com mipmaps)
        self._sizes = {}

    def _make(self, img):
        arr = np.asarray(img, dtype=np.float32) / 255.0
        arr[..., :3] *= arr[..., 3:4]
        data = (arr * 255.0 + 0.5).astype("u1")
        tex = self.ctx.texture(img.size, 4, data.tobytes())
        self.bytes += int(img.size[0] * img.size[1] * 4 * 1.34)
        self._sizes[id(tex)] = int(img.size[0] * img.size[1] * 4 * 1.34)
        tex.build_mipmaps()
        tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        tex.repeat_x = False
        tex.repeat_y = False
        try:
            tex.anisotropy = 4.0
        except Exception:
            pass
        return tex

    def get(self, path):
        """Textura (ou None se não der pra carregar). Em imagem animada devolve o quadro do momento."""
        if not path:
            return None
        if path in self._tex:
            anim = self._anim.get(path)
            if anim is not None:
                texs, ends = anim
                t = (time.monotonic() * 1000.0) % ends[-1]
                return texs[min(bisect.bisect_right(ends, t), len(texs) - 1)]
            return self._tex[path]
        tex = None
        try:
            frames = load_frames(path, max_side=max(BIG_SIDE, side_limit)) if path in self.big else load_frames(path)
            texs = [self._make(f) for f, _ in frames]
            tex = texs[0]
            guardar(path)
            if len(texs) > 1:
                ends, acc = [], 0
                for _, ms in frames:
                    acc += ms
                    ends.append(acc)
                self._anim[path] = (texs, ends)
        except Exception as e:  # arquivo sumiu, corrompido, formato estranho...
            if path not in self._warned:
                print(f"[imagens] não consegui carregar {path}: {e}")
                self._warned.add(path)
        self._tex[path] = tex
        return self.get(path) if tex is not None else None

    def is_animated(self, path):
        return path in self._anim

    def forget(self, path):
        anim = self._anim.pop(path, None)
        tex = self._tex.pop(path, None)
        for t in (anim[0] if anim else [tex]):
            if t is not None:
                self.bytes -= self._sizes.pop(id(t), 0)
                t.release()
        self._warned.discard(path)


FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts")
# chave -> (nome na lista, arquivo na pasta fonts/). "" = fonte padrão do programa.
TEXT_FONTS = {
    "": ("Padrão", "DejaVuSans.ttf"),
    "bold": ("Negrito", "DejaVuSans-Bold.ttf"),
    "serif": ("Serifada", "DejaVuSerif-Bold.ttf"),
    "classica": ("Clássica", "Caladea-Bold.ttf"),
    "italica": ("Itálica", "LiberationSerif-BoldItalic.ttf"),
    "mono": ("Máquina", "DejaVuSansMono-Bold.ttf"),
    "moderna": ("Moderna", "Inter-Bold.otf"),
    "suave": ("Suave", "Carlito-Bold.ttf"),
}
FONT_KEYS = list(TEXT_FONTS)


def clean_font(key):
    return key if key in TEXT_FONTS else ""


class TextCache:
    """Texturas de texto (branco com contorno escuro, alfa pré-multiplicado) pros textos do mapa 3D."""

    def __init__(self, ctx):
        self.ctx = ctx
        self._tex = {}
        self._fonts = {}

    def _font_for(self, key):
        f = self._fonts.get(key)
        if f is None:
            from PIL import ImageFont
            from .ui import _load_font

            try:
                f = ImageFont.truetype(os.path.join(FONTS_DIR, TEXT_FONTS[key][1]), 52)
            except Exception:
                f = _load_font(52)                       # arquivo da fonte sumiu: cai na padrão
            self._fonts[key] = f
        return f

    def get(self, text, font=""):
        text = text.strip() or " "
        font = clean_font(font)
        if (font, text) in self._tex:
            return self._tex[(font, text)]
        from PIL import Image, ImageDraw

        self._font = self._font_for(font)
        pad = 8
        probe = ImageDraw.Draw(Image.new("L", (4, 4)))
        l, t, r, b = probe.textbbox((0, 0), text, font=self._font, stroke_width=4)
        w, h = max(r - l, 4) + 2 * pad, max(b - t, 4) + 2 * pad
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((pad - l, pad - t), text, font=self._font, fill=(255, 255, 255, 255),
                                 stroke_width=4, stroke_fill=(10, 10, 14, 255))
        arr = np.asarray(img, dtype=np.float32) / 255.0
        arr[..., :3] *= arr[..., 3:4]
        data = (arr * 255.0 + 0.5).astype("u1")
        tex = self.ctx.texture(img.size, 4, data.tobytes())
        tex.build_mipmaps()
        tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        if len(self._tex) > 200:  # não deixa crescer pra sempre
            for old in list(self._tex)[:50]:
                self._tex.pop(old).release()
        self._tex[(font, text)] = tex
        return tex
