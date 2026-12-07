"""Biblioteca de objetos 3D do usuário (modelos já convertidos), salva em objects/objects.json."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass

from .folders import FolderMixin, clean_folder
from .images import ROOT, normalize_path, pretty_name

OBJ_DIR = os.path.join(ROOT, "objects")
OBJ_FILE = os.path.join(OBJ_DIR, "objects.json")
LIVING_FOLDER = "Seres vivos"


@dataclass
class ObjectItem:
    name: str
    model: str            # caminho (relativo ao programa) do .lmesh
    folder: str = ""
    mscale: float = 1.0   # tamanho que ganha ao ser colocado
    yaw: float = 0.0
    flip: int = 0
    alive: bool = False   # ser vivo: ao colocar, ganha um token que acompanha
    char: str = ""        # nome do personagem (Meus) que vira o token dele ao colocar; vazio = pergunta


class ObjectLibrary(FolderMixin):
    def __init__(self, path=OBJ_FILE):
        self.path = path
        self.items: list[ObjectItem] = []
        self.folders: list[str] = []
        if os.path.exists(path):
            self.load()

    def add_file(self, src, name=None, mscale=1.0, yaw=0.0, flip=0, folder="", alive=False, char=""):
        """Copia o .lmesh pra pasta de objetos (assim o objeto vale em qualquer sala) e cadastra."""
        d = os.path.dirname(self.path)
        os.makedirs(d, exist_ok=True)
        base = os.path.basename(src)
        dest, n = os.path.join(d, base), 2
        while os.path.exists(dest) and os.path.abspath(dest) != os.path.abspath(src):
            stem, ext = os.path.splitext(base)
            dest, n = os.path.join(d, f"{stem}-{n}{ext}"), n + 1
        if os.path.abspath(dest) != os.path.abspath(src):
            shutil.copyfile(src, dest)
        if alive and not folder:
            folder = LIVING_FOLDER
        if folder and folder not in self.folders and clean_folder(folder):
            self.folders.append(clean_folder(folder))
        it = ObjectItem(name or pretty_name(base), normalize_path(dest), clean_folder(folder), mscale, yaw, flip, bool(alive), str(char or ""))
        self.items.append(it)
        self.save()
        return it

    def remove(self, index):
        if 0 <= index < len(self.items):
            del self.items[index]
            self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            data = {"version": 1, "folders": self.folders,
                    "objects": [{"name": o.name, "model": o.model, "folder": o.folder, "mscale": o.mscale,
                                 "yaw": o.yaw, "flip": o.flip, "alive": o.alive, "char": o.char} for o in self.items]}
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.folders = [clean_folder(x) for x in data.get("folders", []) if clean_folder(x)]
            self.items = [ObjectItem(str(o["name"]), str(o["model"]), clean_folder(o.get("folder", "")),
                                     float(o.get("mscale", 1.0)), float(o.get("yaw", 0.0)),
                                     1 if o.get("flip") else 0, bool(o.get("alive", False)), str(o.get("char", ""))) for o in data.get("objects", [])]
        except Exception as e:
            print(f"[objetos] não consegui ler {self.path}: {e}")
            self.items, self.folders = [], []
