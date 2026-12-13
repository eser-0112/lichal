"""Seletor de imagens usando o diálogo do sistema (kdialog no KDE, zenity no GNOME, tkinter como último caso).
Roda numa thread pra não congelar a janela; o resultado vem por poll()."""
import os
import queue
import shutil
import subprocess
import sys
import threading

EXTS = "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.webm *.mp4 *.mov *.mkv"

_TK_SCRIPT = (
    "import tkinter as tk\n"
    "from tkinter import filedialog\n"
    "r = tk.Tk(); r.withdraw()\n"
    "ps = filedialog.askopenfilenames(title='Escolha a imagem', filetypes=[('Imagens', '" + EXTS + "')])\n"
    "print('\\n'.join(ps))\n"
)


JSON_EXTS = "*.json"


def build_command(start_dir=None, multiple=False, title="Escolha a imagem", kind="image", save=False, filename=""):
    """Comando do primeiro diálogo disponível no sistema. kind: "image" ou "json"; save=True pergunta onde salvar."""
    start = start_dir or os.path.expanduser("~")
    if save and filename:
        start = os.path.join(start, filename)       # o nome já vem preenchido no campo de salvar
    exts, label = {"json": (JSON_EXTS, "Cenas do VTT (.json)"),
                   "model": ("*.stl *.obj *.ply *.glb", "Modelos 3D (STL, OBJ, PLY, GLB)"),
                   "dd2vtt": ("*.dd2vtt *.df2vtt *.uvtt", "Mapas Dungeondraft (.dd2vtt)"),
                   "pdf": ("*.pdf", "Arquivos PDF")}.get(kind, (EXTS, "Imagens"))
    if shutil.which("kdialog"):
        if save:
            return ["kdialog", "--getsavefilename", start, f"{exts}|{label}", "--title", title]
        cmd = ["kdialog", "--getopenfilename", start, f"{exts}|{label}", "--title", title]
        if multiple:
            cmd += ["--multiple", "--separate-output"]
        return cmd
    if shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", f"--title={title}", f"--filename={start}" + ("" if save else "/"),
               f"--file-filter={label} | {exts}", "--separator=\n"]
        if save:
            cmd += ["--save", "--confirm-overwrite"]
        elif multiple:
            cmd.append("--multiple")
        return cmd
    fn = "asksaveasfilename" if save else "askopenfilenames"
    script = ("import tkinter as tk\nfrom tkinter import filedialog\nr = tk.Tk(); r.withdraw()\n"
              f"ps = filedialog.{fn}(title={title!r}, filetypes=[({label!r}, {exts!r})]" + (f", initialfile={filename!r}" if save and filename else "") + ")\n"
              "print('\\n'.join(ps) if isinstance(ps, (list, tuple)) else ps)\n")
    return [sys.executable, "-c", script]


class FilePicker:
    def __init__(self):
        self._q = queue.Queue()
        self._thread = None

    @property
    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, tag=None, start_dir=None, multiple=False, title="Escolha a imagem", kind="image", save=False, filename=""):
        """Abre o diálogo. `tag` volta junto do resultado (diz pra que era a escolha). False se já tem um aberto."""
        if self.busy:
            return False
        cmd = build_command(start_dir, multiple, title, kind, save, filename)
        self._thread = threading.Thread(target=self._run, args=(tag, cmd, save), daemon=True)
        self._thread.start()
        return True

    def _run(self, tag, cmd, save=False):
        paths = []
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            paths = [p.strip() for p in res.stdout.split("\n") if p.strip()]
            if not save:  # ao salvar o arquivo ainda não existe
                paths = [p for p in paths if os.path.isfile(p)]
        except Exception as e:
            print(f"[seletor de arquivo] falhou: {e}")
        self._q.put((tag, paths))

    def poll(self):
        """(tag, caminhos) quando um diálogo terminou (caminhos vazio = cancelou); senão None."""
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
