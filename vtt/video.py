"""Vídeos curtos (.webm, .mp4...) viram WebP animado, que o resto do programa já sabe usar.
Precisa do ffmpeg instalado (no Linux: `sudo pacman -S ffmpeg`; no Windows: ffmpeg.exe no PATH ou ao lado do Lichal.exe).
Preserva a transparência de .webm VP8/VP9 com canal alfa."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from .images import ROOT, normalize_path

VIDEO_EXTS = (".webm", ".mp4", ".mov", ".mkv", ".m4v")
MEDIA_DIR = os.path.join(ROOT, "media")
MAX_SECS = 10.0        # o que passar disso é cortado
FPS = 12
SIDE = 384
MAX_FILE = 200 * 1024 * 1024
TIMEOUT = 90


def is_video(path):
    return str(path).lower().endswith(VIDEO_EXTS)


def find_ffmpeg():
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    for base in (os.path.dirname(os.path.abspath(sys.argv[0] or ".")), ROOT, os.path.dirname(ROOT)):
        cand = os.path.join(base, exe)
        if os.path.isfile(cand):
            return cand
    return shutil.which("ffmpeg")


class VideoCancelled(ValueError):
    pass


def _run_ffmpeg(cmd, progress, cancel):
    """Roda o ffmpeg lendo o progresso dele (out_time). Devolve (código de saída, texto de erro)."""
    proc = subprocess.Popen(cmd + ["-progress", "pipe:1", "-nostats"], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    err = []
    t = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    t.start()
    deadline = time.time() + TIMEOUT
    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                proc.kill()
                raise VideoCancelled("cancelado")
            if time.time() > deadline:
                proc.kill()
                raise ValueError("o ffmpeg demorou demais nesse vídeo")
            key, _, val = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and progress is not None:
                try:
                    progress(min(float(val) / 1e6 / MAX_SECS, 1.0) * 0.7, "Lendo o vídeo")
                except ValueError:
                    pass
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
    t.join(timeout=2)
    return proc.returncode, "".join(err)


def convert_video(path, dest_dir=MEDIA_DIR, progress=None, cancel=None):
    """Converte o vídeo em WebP animado (até 10 s, 12 quadros/s, 384 px) e devolve o caminho normalizado.
    `progress(fração 0..1, texto)` e `cancel` (threading.Event) são opcionais, pra rodar numa thread.
    Levanta ValueError com uma frase em português se não der (VideoCancelled se cancelou)."""
    from PIL import Image

    src = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isfile(src):
        raise ValueError("o arquivo não existe")
    if os.path.getsize(src) > MAX_FILE:
        raise ValueError("vídeo grande demais (máx. 200 MB)")
    ff = find_ffmpeg()
    if ff is None:
        raise ValueError("pra usar vídeo precisa do ffmpeg instalado; ou converta pra GIF/WebP animado")
    with open(src, "rb") as f:
        key = hashlib.sha1(f.read(1 << 20) + str(os.path.getsize(src)).encode()).hexdigest()[:16]
    os.makedirs(dest_dir, exist_ok=True)
    out = os.path.join(dest_dir, f"{key}.webp")
    if os.path.isfile(out):
        return normalize_path(out)
    tmp = tempfile.mkdtemp(prefix="lichal-vid-")
    try:
        vf = f"fps={FPS},scale='min({SIDE},iw)':'min({SIDE},ih)':force_original_aspect_ratio=decrease,format=rgba"
        base = [ff, "-hide_banner", "-loglevel", "error", "-y"]
        tail = ["-t", str(MAX_SECS), "-vf", vf, "-vsync", "0", os.path.join(tmp, "f_%04d.png")]
        # primeiro tenta o decodificador libvpx (único que lê o alfa de .webm); se não existir, o padrão
        for pre in (["-c:v", "libvpx-vp9"], ["-c:v", "libvpx"], []):
            for name in os.listdir(tmp):
                os.remove(os.path.join(tmp, name))
            if pre and not src.lower().endswith(".webm"):
                continue
            code, _err = _run_ffmpeg(base + pre + ["-i", src] + tail, progress, cancel)
            if code == 0 and os.listdir(tmp):
                break
        else:
            raise ValueError("o ffmpeg não conseguiu ler esse vídeo")
        names = sorted(os.listdir(tmp))
        frames = []
        for i, n in enumerate(names):
            if cancel is not None and cancel.is_set():
                raise VideoCancelled("cancelado")
            frames.append(Image.open(os.path.join(tmp, n)).convert("RGBA"))
            if progress is not None:
                progress(0.7 + 0.2 * (i + 1) / len(names), "Preparando os quadros")
        if not frames:
            raise ValueError("vídeo sem quadros")
        if progress is not None:
            progress(0.92, "Gravando a animação")
        dur = int(round(1000 / FPS))
        frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], duration=dur, loop=0,
                       quality=80, method=2, lossless=False)
        if progress is not None:
            progress(1.0, "Pronto")
    except OSError as e:
        raise ValueError(f"não consegui converter o vídeo: {e}") from e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return normalize_path(out)


class VideoJob:
    """Uma conversão rodando numa thread: a tela continua viva e dá pra cancelar. `poll()` diz se terminou."""

    def __init__(self, path, then, dest_dir=MEDIA_DIR):
        self.path, self.then = path, then
        self.frac, self.msg = 0.0, "Começando"
        self.result = self.error = None
        self.cancel = threading.Event()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(dest_dir,), daemon=True)
        self._thread.start()

    @property
    def name(self):
        return os.path.basename(str(self.path))

    def _progress(self, frac, msg):
        self.frac, self.msg = frac, msg

    def _run(self, dest_dir):
        try:
            self.result = convert_video(self.path, dest_dir, self._progress, self.cancel)
        except VideoCancelled:
            self.error = "cancelado"
        except ValueError as e:
            self.error = str(e)
        except Exception as e:                      # nada daqui pode matar o programa
            self.error = f"erro inesperado: {e}"
        finally:
            self._done.set()

    def poll(self):
        return self._done.is_set()


