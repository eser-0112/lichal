"""Mods do Lichal: pastas em mods/<nome>/ com um mod.json (e, se tiver código, um mod.py).

O programa não sabe nada de nenhum mod específico: ele só carrega a pasta e entrega ao mod uma "API" com os
encaixes (botão na barra, janela/painel por cima, teclado, arrastar arquivo, chat, dados guardados).

Segurança:
- o código do mod roda só no computador de quem o instalou e NUNCA viaja pela rede;
- a 1ª vez que um mod com código vai carregar (e toda vez que o mod.py mudar), o programa pede permissão;
- mod com erro (ao carregar ou durante o uso) é desligado e o jogo continua.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os

from .images import ROOT

MODS_DIR = os.path.join(ROOT, "mods")
DATA_DIR = os.path.join(ROOT, "mods_data")     # dados pessoais dos mods (ficam fora da pasta do mod)
API_VERSION = 1
REQUIRED = ("name", "version")


class Mod:
    def __init__(self, folder, data=None, error=""):
        self.folder = folder
        self.id = os.path.basename(folder)
        self.data = data or {}
        self.error = error
        self.name = str(self.data.get("name") or self.id)
        self.version = str(self.data.get("version", "?"))
        self.author = str(self.data.get("author", ""))
        self.description = str(self.data.get("description", ""))
        self.code = os.path.join(folder, "mod.py")
        self.has_code = os.path.isfile(self.code)
        self.api = None            # ModAPI, depois de carregado
        self.state = "off"         # off | pending (falta permissão) | loaded | error
        self.runtime_error = ""

    @property
    def ok(self):
        return not self.error

    def code_hash(self):
        try:
            with open(self.code, "rb") as f:
                return hashlib.sha1(f.read()).hexdigest()[:12]
        except OSError:
            return ""


def _check(data):
    if not isinstance(data, dict):
        return "mod.json precisa ser um objeto"
    for k in REQUIRED:
        if not data.get(k):
            return f"falta o campo '{k}'"
    try:
        if int(str(data.get("min_version", "1")).split(".")[0]) > API_VERSION:
            return "pede uma versão mais nova do Lichal"
    except ValueError:
        return "min_version inválido"
    return ""


def scan(mods_dir=MODS_DIR):
    out = []
    try:
        names = sorted(os.listdir(mods_dir))
    except OSError:
        return out
    for n in names:
        folder = os.path.join(mods_dir, n)
        f = os.path.join(folder, "mod.json")
        if not os.path.isfile(f):
            continue
        try:
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            out.append(Mod(folder, data, _check(data)))
        except (OSError, ValueError) as e:
            out.append(Mod(folder, None, f"mod.json ilegível ({e.__class__.__name__})"))
    return out


class Colors:
    """Cores do tema, pra o mod não precisar importar do programa."""

    def __init__(self):
        from . import ui as _ui
        for k in ("TEXT", "DIM", "ACCENT", "TRACK"):
            setattr(self, k, getattr(_ui, k))


class ModAPI:
    """O que o mod enxerga do programa. Tudo que o mod pode fazer passa por aqui."""

    def __init__(self, manager, mod):
        self._m, self._mod = manager, mod
        self.id = mod.id
        self.folder = mod.folder
        self.meta = mod.data
        self.data_dir = os.path.join(manager.data_dir, mod.id)
        self.colors = Colors()
        self.overlay = None
        self.bar_label = ""
        self.exports = None
        self._picks = {}

    # --- interface
    @property
    def app(self):
        return self._m.app

    def add_bar_button(self, label, on_click):
        """Botão na barra de baixo."""
        self.bar_label, self._bar_cb = str(label)[:14], on_click

    def set_overlay(self, obj):
        """Janela/painel do mod. O objeto tem: open (bool), modal (bool, opcional), draw(ui, W, H) e, se quiser,
        wants_keys(), on_char(ch), on_key(key, mods, win), on_drop(paths), on_scroll(dy, ctrl), on_cursor(x, y),
        on_release()."""
        self.overlay = obj

    def say(self, text, secs=3.0):
        self._m.app.say(str(text), secs)

    def open_link(self, url):
        from .links import open_link
        return open_link(url)

    def pick_file(self, title, kind, callback):
        """Abre o seletor de arquivos; callback(caminho) é chamado se a pessoa escolher."""
        key = f"{self.id}:{len(self._picks)}"
        self._picks[key] = callback
        return self._m.app.picker.start(tag=("mod", key), kind=kind, title=title)

    # --- construir no mapa (só o mestre, ou quem joga sozinho)
    BUILD_KINDS = ("wall", "floor", "slab", "ceiling", "door", "stairs", "ramp", "box")
    BUILD_EXTRA = ("size", "color", "elev", "orient", "win", "open", "double")
    BUILD_MAX = 6000

    def view_cell(self):
        """Célula no centro da vista (onde o mod coloca o que constrói)."""
        t = getattr(getattr(self._m.app, "camera", None), "target", (0.0, 0.0, 0.0))
        return (int(math.floor(t[0])), int(math.floor(t[2])))

    def ground_at(self, cell):
        """Altura do chão numa célula (terreno ou peça andável)."""
        try:
            return float(self._m.app.scene.ground_at(cell[0] + 0.5, cell[1] + 0.5))
        except Exception:
            return 0.0

    def place_props(self, groups, origin=None):
        """Acrescenta peças ao mapa, num passo só que o Ctrl+Z desfaz. `groups` = lista de
        {"kind": "wall", "cells": [(dx, dz), ...], "elev": 0.0, "size": (1, 2.25, 1), ...} com células relativas a
        `origin` (padrão: centro da vista). Só tipos de construção (parede, chão, laje, teto, porta, escada, rampa,
        caixa). Devolve quantas peças entraram (0 se não for o mestre)."""
        app = self._m.app
        if getattr(app, "is_player", False) or app is None:
            return 0
        ox, oz = origin if origin is not None else self.view_cell()
        total = sum(len(g.get("cells", ())) for g in groups)
        if total > self.BUILD_MAX:
            self.say(f"Muita coisa de uma vez ({total}); o limite é {self.BUILD_MAX}", 4.0)
            return 0
        before = app.snap()
        made = 0
        for g in groups:
            kind = g.get("kind")
            if kind not in self.BUILD_KINDS:
                continue
            extra = {k: g[k] for k in self.BUILD_EXTRA if k in g}
            if "size" in extra:
                extra["size"] = tuple(float(v) for v in extra["size"])
            if "color" in extra:
                extra["color"] = tuple(float(v) for v in extra["color"])
            cells = [(ox + int(c[0]), oz + int(c[1])) for c in g.get("cells", ())]
            made += len(app.scene.add_props_bulk(cells, kind, **extra))
        app.commit(before)
        return made

    def images(self):
        """Cache de imagens do programa (images.big = caminhos carregados em alta resolução)."""
        return self._m.app.images

    # --- mesa
    def room_open(self):
        return getattr(getattr(self._m.app, "net", None), "chat", None) is not None

    def my_name(self):
        return str(getattr(getattr(self._m.app, "net", None), "name", "") or "Eu")

    def is_player(self):
        return bool(getattr(self._m.app, "is_player", False))

    def chat_post(self, text, img_path=""):
        """Fala no chat da sala (todos veem, mesmo sem o mod); `img_path` anexa uma imagem do computador de quem
        fala. False se não há sala aberta ou a imagem não serviu."""
        net = getattr(self._m.app, "net", None)
        if getattr(net, "chat", None) is None:
            return False
        try:
            net.post_chat(text, img_path) if img_path else net.post_chat(text)
        except (ValueError, OSError):
            return False
        return True

    def chat_messages(self):
        net = getattr(self._m.app, "net", None)
        return list(getattr(net, "chat", None) or [])

    # --- dados pessoais do mod (mods_data/<id>/data.json)
    def load_data(self, default=None):
        try:
            with open(os.path.join(self.data_dir, "data.json"), "r", encoding="utf-8") as f:
                v = json.load(f)
            return v if isinstance(v, type(default)) or default is None else default
        except (OSError, ValueError):
            return default

    def save_data(self, value):
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            tmp = os.path.join(self.data_dir, "data.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(value, f, indent=1, ensure_ascii=False)
            os.replace(tmp, os.path.join(self.data_dir, "data.json"))
        except OSError:
            pass

    # --- falar com outros mods
    def export(self, obj):
        """Deixa outros mods usarem isto (ex.: o Modificadores oferece a lista pro Dados)."""
        self.exports = obj

    def other(self, mod_id):
        m = self._m.get(mod_id)
        return m.api.exports if m is not None and m.state == "loaded" and m.api is not None else None


class ModManager:
    def __init__(self, settings, app=None, mods_dir=MODS_DIR, data_dir=DATA_DIR):
        self.settings = settings
        self.app = app
        self.data_dir = data_dir
        self.mods_dir = mods_dir
        self.mods = scan(mods_dir)

    def rescan(self):
        """Procura mods de novo sem fechar o programa. Os já carregados ficam como estão; os novos entram (mod com
        código espera a permissão) e os que sumiram da pasta saem. Devolve (novos, removidos)."""
        found = scan(self.mods_dir)
        old = {m.id: m for m in self.mods}
        new_ids = {m.id for m in found}
        keep = [old[m.id] if m.id in old and old[m.id].folder == m.folder else m for m in found]
        added = [m.id for m in keep if m.id not in old]
        gone = [i for i in old if i not in new_ids]
        for i in gone:
            self._unload(old[i])
        self.mods = keep
        for m in keep:
            if m.id in added:
                self._update(m)
        return added, gone

    # ------------------------------------------------------------ estado
    def get(self, mod_id):
        return next((m for m in self.mods if m.id == mod_id), None)

    def _list(self, key):
        v = self.settings.get(key) if self.settings else []
        return v if isinstance(v, list) else []

    def enabled(self, mod_id):
        m = self.get(mod_id)
        return m is not None and m.ok and mod_id not in self._list("mods_off")

    def approved(self, m):
        return f"{m.id}:{m.code_hash()}" in self._list("mods_ok")

    def start(self):
        for m in self.mods:
            self._update(m)

    def _update(self, m):
        if not m.ok or not self.enabled(m.id):
            self._unload(m)
            return
        if not m.has_code:
            m.state = "loaded"
        elif m.state in ("loaded", "error"):
            return
        elif self.approved(m):
            self._load(m)
        else:
            m.state = "pending"

    def _unload(self, m):
        m.api = None
        m.state = "off"

    def _load(self, m):
        api = ModAPI(self, m)
        try:
            spec = importlib.util.spec_from_file_location(f"lichal_mod_{m.id}", m.code)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            m.api = api
            module.register(api)
            m.state = "loaded"
        except BaseException as e:           # mod quebrado não derruba o programa
            if isinstance(e, (KeyboardInterrupt, SystemExit)):
                raise
            self._fail(m, f"erro ao carregar: {e.__class__.__name__}: {e}")

    def _fail(self, m, why):
        m.api = None
        m.state = "error"
        m.runtime_error = why[:160]
        if self.app is not None:
            try:
                self.app.say(f"Mod {m.name} desligado: {why[:80]}", 5.0)
            except Exception:
                pass

    def set_enabled(self, mod_id, on):
        m = self.get(mod_id)
        if m is None or not m.ok or self.settings is None:
            return
        off = [x for x in self._list("mods_off") if x != mod_id]
        if not on:
            off.append(mod_id)
        self.settings.set("mods_off", off)
        if on and m.state == "error":
            m.state = "off"
        self._update(m)

    def toggle(self, mod_id):
        self.set_enabled(mod_id, not self.enabled(mod_id))

    def approve(self, mod_id):
        m = self.get(mod_id)
        if m is None or not m.has_code:
            return
        ok = [x for x in self._list("mods_ok") if not x.startswith(m.id + ":")]
        ok.append(f"{m.id}:{m.code_hash()}")
        self.settings.set("mods_ok", ok)
        self._update(m)

    # ------------------------------------------------------------ chamadas protegidas
    def _safe(self, m, fn, *args, default=None):
        try:
            return fn(*args)
        except Exception as e:
            self._fail(m, f"{e.__class__.__name__}: {e}")
            return default

    def _live(self):
        return [m for m in self.mods if m.state == "loaded" and m.api is not None]

    def bar_items(self):
        return [(f"mod:{m.id}", m.api.bar_label) for m in self._live() if m.api.bar_label]

    def click(self, key):
        m = self.get(key.split(":", 1)[1]) if key.startswith("mod:") else None
        if m is not None and m.api is not None and getattr(m.api, "_bar_cb", None):
            self._safe(m, m.api._bar_cb)

    def picked(self, key, path):
        mid = key.split(":", 1)[0]
        m = self.get(mid)
        cb = m.api._picks.pop(key, None) if m is not None and m.api is not None else None
        if cb is not None:
            self._safe(m, cb, path)

    def _overlays(self):
        return [(m, m.api.overlay) for m in self._live() if m.api.overlay is not None]

    def draw(self, ui, W, H):
        for m, ov in self._overlays():
            if getattr(ov, "open", False):
                if getattr(ov, "modal", False):
                    ui.disable_widgets()
                    ui.panel(0, 0, W, H)          # nada atrás recebe clique
                self._safe(m, ov.draw, ui, W, H)

    def active(self):
        """O overlay que está recebendo entrada: um modal aberto, ou o que pediu o teclado."""
        found = None
        for m, ov in self._overlays():
            if not getattr(ov, "open", False):
                continue
            if getattr(ov, "modal", False):
                return m, ov
            wk = getattr(ov, "wants_keys", None)
            if wk is not None and self._safe(m, wk, default=False):
                found = (m, ov)
        return found

    def has_modal(self):
        return any(getattr(ov, "open", False) and getattr(ov, "modal", False) for _m, ov in self._overlays())

    def _forward(self, name, *args):
        a = self.active()
        if a is None:
            return False
        m, ov = a
        fn = getattr(ov, name, None)
        if fn is not None:
            self._safe(m, fn, *args)
        return True

    def on_char(self, ch):
        return self._forward("on_char", ch)

    def on_key(self, key, mods, win):
        return self._forward("on_key", key, mods, win)

    def on_drop(self, paths):
        a = self.active()
        if a is None:
            return False
        return self._forward("on_drop", paths)

    def on_scroll(self, dy, ctrl):
        if not self.has_modal():
            return False
        return self._forward("on_scroll", dy, ctrl)

    def on_cursor(self, x, y):
        if not self.has_modal():
            return False
        return self._forward("on_cursor", x, y)

    def on_release(self):
        for m, ov in self._overlays():
            fn = getattr(ov, "on_release", None)
            if fn is not None and getattr(ov, "open", False):
                self._safe(m, fn)
