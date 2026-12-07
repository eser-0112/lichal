"""Biblioteca de prefabs: grupos de peças salvos pra reusar em qualquer mapa (prefabs/prefabs.json)."""
from __future__ import annotations

import json
import math
import os

from .images import ROOT
from .scene import Prop

PREF_DIR = os.path.join(ROOT, "prefabs")
PREF_FILE = os.path.join(PREF_DIR, "prefabs.json")
MAX_PREFABS = 300
MAX_PROPS = 3000


class PrefabLibrary:
    def __init__(self, path=PREF_FILE):
        self.path = path
        self.items: list[dict] = []        # {"name": str, "props": [[dx, dz, prop_dict], ...]}
        if os.path.exists(path):
            self.load()

    def add(self, name, clip):
        """Guarda uma cópia (lista [(dx, dz, Prop)]) com esse nome. Nome repetido ganha número. Devolve o nome usado."""
        name = (name or "").strip()[:28]
        if not name or not clip or len(self.items) >= MAX_PREFABS:
            return None
        base, n = name, 2
        while any(i["name"] == name for i in self.items):
            name, n = f"{base} {n}", n + 1
        self.items.append({"name": name, "props": [[dx, dz, p.to_dict()] for dx, dz, p in clip[:MAX_PROPS]]})
        self.save()
        return name

    def remove(self, i):
        if 0 <= i < len(self.items):
            del self.items[i]
            self.save()

    def clip(self, i):
        """Prefab como lista [(dx, dz, Prop)], igual à área de transferência."""
        if not 0 <= i < len(self.items):
            return []
        out = []
        for dx, dz, d in self.items[i]["props"]:
            try:
                out.append((int(dx), int(dz), Prop.from_dict(d)))
            except Exception:
                continue
        return out

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "prefabs": self.items}, f, ensure_ascii=False)
        except OSError:
            pass

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.items = [{"name": str(p["name"])[:28], "props": list(p["props"])[:MAX_PROPS]}
                          for p in data.get("prefabs", []) if isinstance(p, dict) and p.get("props")][:MAX_PREFABS]
        except Exception as e:
            print(f"[prefabs] não consegui ler {self.path}: {e}")
            self.items = []


def rotate_clip(items):
    """Gira 90° (horário, visto de cima) uma cópia [(dx, dz, Prop)]: posições e peças. Devolve lista nova."""
    if not items:
        return []
    ext = []
    for dx, dz, p in items:
        w, d = _extent(p)
        ext.append((dx, dz, w, d))
    depth = max(dz + d for dx, dz, w, d in ext)
    out = []
    for (dx, dz, w, d), (_a, _b, p) in zip(ext, items):
        q = p.copy()
        if q.kind in ("box", "wall", "floor", "relief", "slab", "ceiling", "stairs", "ramp"):
            q.size = (q.size[2], q.size[1], q.size[0])
            if q.kind in ("stairs", "ramp"):
                q.orient = (q.orient + 1) % 4
        elif q.kind == "door":
            q.orient = 1 - q.orient
        else:
            q.yaw = (q.yaw + 90.0) % 360.0
        out.append((int(round(depth - dz - d)), dx, q))
    return out


def _extent(p):
    if p.kind in ("box", "wall", "floor", "relief", "slab", "ceiling", "stairs", "ramp"):
        return max(1, int(math.ceil(p.size[0]))), max(1, int(math.ceil(p.size[2])))
    if p.kind == "door":
        n = max(1, int(math.ceil(p.size[0])))
        return (n, 1) if p.orient == 0 else (1, n)
    return 1, 1
