"""Salas salvas: cada sala é uma pasta em rooms/ com scene.json (a cena) e room.json (nome, datas, modelo)."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import unicodedata
from dataclasses import dataclass

from .images import ROOT
from .scene import Scene

ROOMS_DIR = os.path.join(ROOT, "rooms")

# modelos pra "Sala nova": (chave, título, descrição, construtor)
TEMPLATES = [
    ("blank", "Sala vazia", "Só o chão. Pra construir tudo do zero.", Scene.blank),
    ("tavern", "Taverna de exemplo", "Tokens, luzes, porta e plantas já no lugar.", Scene.demo),
    ("test", "Mapa de testes", "Cada canto testa uma função (portas, luzes, plantas, texto...).",
     Scene.test_map),
]


def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s or "sala"


@dataclass
class Room:
    name: str
    path: str            # pasta da sala
    created: float = 0.0
    template: str = ""
    n_tokens: int = 0
    n_props: int = 0

    @property
    def scene_path(self):
        return os.path.join(self.path, "scene.json")

    @property
    def meta_path(self):
        return os.path.join(self.path, "room.json")

    @property
    def modified(self):
        try:
            return os.path.getmtime(self.scene_path)
        except OSError:
            return self.created

    def describe(self):
        when = time.strftime("%d/%m %H:%M", time.localtime(self.modified))
        return f"{self.n_tokens} tokens, {self.n_props} objetos  |  salva em {when}"


class RoomStore:
    def __init__(self, root=ROOMS_DIR):
        self.root = root

    def _read(self, path):
        meta = os.path.join(path, "room.json")
        scene = os.path.join(path, "scene.json")
        if not os.path.isfile(scene):
            return None
        info = {}
        try:
            with open(meta, "r", encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError):
            pass
        n_t = n_p = 0
        try:
            with open(scene, "r", encoding="utf-8") as f:
                data = json.load(f)
            n_t, n_p = len(data.get("tokens", [])), len(data.get("props", []))
        except (OSError, ValueError):
            return None  # cena quebrada: não lista
        name = info.get("name") or os.path.basename(path)
        return Room(name, path, float(info.get("created", 0.0)), info.get("template", ""), n_t, n_p)

    def list(self):
        """Salas salvas, a mais recente primeiro."""
        if not os.path.isdir(self.root):
            return []
        rooms = [r for r in (self._read(os.path.join(self.root, d)) for d in sorted(os.listdir(self.root))) if r]
        rooms.sort(key=lambda r: -r.modified)
        return rooms

    def create(self, name, template="blank"):
        name = name.strip()
        if not name:
            raise ValueError("A sala precisa de um nome")
        builder = next((t[3] for t in TEMPLATES if t[0] == template), Scene.blank)
        base = slugify(name)
        slug, n = base, 2
        os.makedirs(self.root, exist_ok=True)
        while os.path.exists(os.path.join(self.root, slug)):
            slug, n = f"{base}-{n}", n + 1
        path = os.path.join(self.root, slug)
        os.makedirs(path)
        room = Room(name, path, time.time(), template)
        builder().save(room.scene_path)
        self._write_meta(room)
        return self._read(path)

    def _write_meta(self, room):
        with open(room.meta_path, "w", encoding="utf-8") as f:
            json.dump({"name": room.name, "created": room.created, "template": room.template}, f,
                      ensure_ascii=False, indent=2)

    def load_scene(self, room):
        scene = Scene()
        scene.load(room.scene_path)
        return scene

    def save_scene(self, room, scene):
        os.makedirs(room.path, exist_ok=True)
        tmp = room.scene_path + ".tmp"
        scene.save(tmp)
        os.replace(tmp, room.scene_path)  # não deixa a sala pela metade se o programa cair no meio

    def delete(self, room):
        root = os.path.realpath(self.root)
        target = os.path.realpath(room.path)
        if os.path.dirname(target) != root:  # só apaga pastas direto dentro de rooms/
            raise ValueError("Pasta fora de rooms/")
        shutil.rmtree(target)
