"""Biblioteca de personagens do usuário (nome + imagens de frente, costas e mini), salva em tokens/characters.json."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from .folders import FolderMixin, clean_folder
from .images import ROOT, TOKENS_DIR, normalize_path
from .scene import Layer

CHAR_FILE = os.path.join(TOKENS_DIR, "characters.json")


@dataclass
class Character:
    name: str
    layers: list = field(default_factory=list)  # list[Layer]
    sx: float = 1.0      # tamanhos que o token ganha ao entrar na mesa (3D largura/altura e 2D)
    sy: float = 1.0
    s2: float = 1.0
    folder: str = ""     # pasta da biblioteca ("" = sem pasta)

    @property
    def preview(self):
        """Imagem pra miniatura da lista: frente da primeira camada."""
        return self.layers[0].front if self.layers else ""


class CharacterLibrary(FolderMixin):
    def __init__(self, path=CHAR_FILE, seed=True):
        self.path = path
        self.items: list[Character] = []
        self.folders: list[str] = []
        if os.path.exists(path):
            self.load()
        elif seed:
            self._seed_samples()

    # ------------------------------------------------------------------
    def add(self, name, front, back="", mini="", layer_name="Normal", down=""):
        layer = Layer(layer_name, normalize_path(front),
                      normalize_path(back) if back else "",
                      normalize_path(mini) if mini else "", True,
                      normalize_path(down) if down else "")
        ch = Character(name.strip(), [layer])
        self.items.append(ch)
        self.save()
        return ch

    def add_imported(self, data):
        """Personagem vindo de um arquivo .json (já conferido por charfile.import_character)."""
        layers = [Layer(l["name"], l["front"], l["back"], l["mini"], l["visible"], l.get("down", ""))
                  for l in data["layers"]]
        ch = Character(data["name"], layers, data["sx"], data["sy"], data["s2"])
        self.items.append(ch)
        self.save()
        return ch

    def remove(self, index):
        if 0 <= index < len(self.items):
            del self.items[index]
            self.save()

    # ------------------------------------------------------------------
    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        data = {
            "version": 1,
            "folders": self.folders,
            "characters": [
                {
                    "name": c.name,
                    "sx": c.sx, "sy": c.sy, "s2": c.s2, "folder": c.folder,
                    "layers": [
                        {"name": l.name, "front": l.front, "back": l.back, "mini": l.mini, "visible": l.visible,
                         "down": l.down}
                        for l in c.layers
                    ],
                }
                for c in self.items
            ],
        }
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"[personagens] não consegui ler {self.path}: {e}")
            self.items = []
            return
        self.items = [
            Character(
                c["name"],
                [Layer(l["name"], l["front"], l.get("back", ""), l.get("mini", ""), bool(l.get("visible", True)),
                       l.get("down", ""))
                 for l in c.get("layers", [])],
                float(c.get("sx", 1.0)), float(c.get("sy", 1.0)), float(c.get("s2", 1.0)),
                clean_folder(c.get("folder", "")),
            )
            for c in data.get("characters", [])
        ]
        self.folders = [clean_folder(x) for x in data.get("folders", []) if clean_folder(x)]

    def _seed_samples(self):
        """Primeira execução: cadastra os exemplos se as imagens de teste estiverem na pasta tokens/."""
        def have(rel):
            return os.path.exists(os.path.join(ROOT, rel))

        if have("tokens/aventureira.webp"):
            layers = [Layer("Normal", "tokens/aventureira.webp", visible=True)]
            if have("tokens/aventureira_armadura.webp"):
                layers.append(Layer("Armadura", "tokens/aventureira_armadura.webp", visible=False))
            self.items.append(Character("Aventureira", layers))
        if have("tokens/mago.webp"):
            layers = [Layer("Normal", "tokens/mago.webp", visible=True)]
            if have("tokens/mago_arcano.webp"):
                layers.append(Layer("Arcano", "tokens/mago_arcano.webp", visible=False))
            self.items.append(Character("Mago", layers))
        if self.items:
            self.save()
