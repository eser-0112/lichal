"""Configurações do usuário (settings.json na pasta do programa): FPS na tela, último personagem etc.

Tudo opcional e à prova de falha: se o arquivo não existe, está corrompido ou a pasta é só leitura,
o programa segue com os padrões.
"""
from __future__ import annotations

import json
import os

from .images import ROOT

SETTINGS_FILE = os.environ.get("TIFAO_SETTINGS") or os.environ.get("LICHAL_SETTINGS") or os.path.join(ROOT, "settings.json")
DEFAULTS = {"show_fps": False, "show_msgs": True, "max_image_side": 2000, "render_scale": 1.0, "light_quality": 0, "draw_distance": 0, "last_character": "", "last_dirs": {}, "terrain_2d": True, "mods_off": [], "mods_ok": []}


class Settings:
    def __init__(self, path=SETTINGS_FILE):
        self.path = path
        self.data = dict(DEFAULTS)
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k, default in DEFAULTS.items():
                    if k in raw and isinstance(raw[k], type(default)):
                        self.data[k] = raw[k]
        except (OSError, ValueError):
            pass

    def get(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        if key not in DEFAULTS or not isinstance(value, type(DEFAULTS[key])):
            return
        self.data[key] = value
        self.save()

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass
