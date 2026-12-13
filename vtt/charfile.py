"""Arquivo de personagem (.json): nome, camadas e tamanhos, com as imagens embutidas.

Serve pra levar o mesmo token de uma mesa pra outra (e entre versões do Tifão) sem refazer nada: o arquivo
carrega as imagens dentro dele, então não quebra se a pasta mudar de lugar. Quem importa nunca confia no
arquivo: tudo é conferido (formato, tamanho, imagens de verdade) antes de entrar no programa.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os

from . import models
from .images import ROOT, TOKENS_DIR, load_frames, normalize_path
from .session import UPLOAD_MAX, _clean_name, _webp_bytes

FORMAT = "tifao-personagem"
FORMATOS_ACEITOS = (FORMAT, "lichal-personagem")   # nome antigo do projeto: arquivos já feitos continuam abrindo
VERSION = 1
MAX_JSON = 40 * 1024 * 1024
MAX_LAYERS = 12
SIZE_RANGE = (0.3, 4.0)
IMPORT_DIR = os.path.join(TOKENS_DIR, "importados")
MODEL_DIR = os.path.join(ROOT, "objects", "importados")
SLOTS = (("frente", "front"), ("costas", "back"), ("mini", "mini"), ("caido", "down"))


def clamp_size(v, default=1.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:                                   # NaN
        return default
    return min(max(v, SIZE_RANGE[0]), SIZE_RANGE[1])


def _embed(path):
    try:
        raw = _webp_bytes(load_frames(path))
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"não consegui abrir {os.path.basename(path)}") from e
    if len(raw) > UPLOAD_MAX:
        raise ValueError(f"{os.path.basename(path)} ficou pesada demais pro arquivo")
    return {"nome": os.path.basename(path), "dados": base64.b64encode(raw).decode("ascii")}


def _embed_model(info):
    """info: {"path": .lmesh, "mscale", "yaw", "flip"} -> bloco "modelo3d" do arquivo (o .lmesh vai dentro)."""
    src = info["path"]
    models.load_lmesh(src)                                     # confere que presta antes de embutir
    with open(src, "rb") as f:
        raw = f.read()
    return {"nome": os.path.basename(src), "dados": base64.b64encode(raw).decode("ascii"),
            "mscale": float(info.get("mscale", 1.0)), "yaw": float(info.get("yaw", 0.0)),
            "flip": 1 if info.get("flip") else 0}


def _store_model(entry, dest_dir):
    if not isinstance(entry, dict) or not isinstance(entry.get("dados"), str):
        raise ValueError("modelo 3D faltando no arquivo")
    if len(entry["dados"]) > models.MAX_FILE * 4 // 3 + 16:
        raise ValueError("modelo 3D grande demais")
    try:
        raw = base64.b64decode(entry["dados"], validate=True)
    except Exception as e:
        raise ValueError("o modelo 3D está corrompido") from e
    if len(raw) > models.MAX_FILE:
        raise ValueError("modelo 3D grande demais")
    os.makedirs(dest_dir, exist_ok=True)
    local = os.path.join(dest_dir, hashlib.sha1(raw).hexdigest()[:20] + models.LMESH_EXT)
    if not os.path.isfile(local):
        with open(local, "wb") as f:
            f.write(raw)
    try:
        pos, _col = models.load_lmesh(local)
        if len(pos) // 3 > models.MAX_TRIS:
            raise models.ModelError("modelo 3D pesado demais")
    except models.ModelError as e:
        try:
            os.remove(local)
        except OSError:
            pass
        raise ValueError(f"modelo 3D inválido: {e}") from e
    try:
        scale = min(max(float(entry.get("mscale", 1.0)), 0.05), 40.0)
        yaw = float(entry.get("yaw", 0.0)) % 360.0
    except (TypeError, ValueError):
        scale, yaw = 1.0, 0.0
    return {"path": local, "mscale": scale, "yaw": yaw, "flip": 1 if entry.get("flip") else 0}


def export_character(path, name, layers, sizes=None, model=None):
    """layers: objetos com name/front/back/mini/visible (Layer). sizes: (sx, sy, s2) ou None.
    model: {"path": .lmesh, "mscale", "yaw", "flip"} (opcional): o ser vivo em 3D que acompanha o token."""
    sx, sy, s2 = sizes or (1.0, 1.0, 1.0)
    out = {"formato": FORMAT, "versao": VERSION, "nome": _clean_name(name, "Personagem"),
           "tamanho": {"sx": clamp_size(sx), "sy": clamp_size(sy), "s2": clamp_size(s2)}, "camadas": []}
    for layer in list(layers)[:MAX_LAYERS]:
        item = {"nome": _clean_name(layer.name, "Normal"), "visivel": bool(layer.visible)}
        for key, attr in SLOTS:
            src = getattr(layer, attr)
            if src:
                from .images import resolve
                item[key] = _embed(resolve(src))
        if "frente" not in item:
            raise ValueError(f"a camada {layer.name} não tem imagem de frente")
        out["camadas"].append(item)
    if not out["camadas"]:
        raise ValueError("esse personagem não tem imagens")
    if model:
        out["modelo3d"] = _embed_model(model)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    return path


def _store(entry, dest_dir):
    if not isinstance(entry, dict) or not isinstance(entry.get("dados"), str):
        raise ValueError("imagem faltando no arquivo")
    b64 = entry["dados"]
    if len(b64) > UPLOAD_MAX * 4 // 3 + 16:
        raise ValueError("imagem grande demais")
    try:
        raw = base64.b64decode(b64, validate=True)
        data = _webp_bytes(load_frames(io.BytesIO(raw)))      # confere que é imagem e regrava limpo
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("uma das imagens está corrompida") from e
    os.makedirs(dest_dir, exist_ok=True)
    local = os.path.join(dest_dir, hashlib.sha1(data).hexdigest()[:20] + ".webp")
    if not os.path.isfile(local):
        with open(local, "wb") as f:
            f.write(data)
    return normalize_path(local)


def import_character(path, dest_dir=IMPORT_DIR, model_dir=MODEL_DIR):
    """Lê o .json e devolve {"name", "sx", "sy", "s2", "layers": [...], "model": None ou {"path", "mscale", "yaw", "flip"}}.
    Levanta ValueError (com a razão em português) se não for um arquivo de personagem bom."""
    try:
        if os.path.getsize(path) > MAX_JSON:
            raise ValueError("arquivo grande demais")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError("não consegui ler o arquivo") from e
    except json.JSONDecodeError as e:
        raise ValueError("isso não é um .json válido") from e
    if not isinstance(data, dict) or data.get("formato") not in FORMATOS_ACEITOS:
        raise ValueError("não é um arquivo de personagem do Tifão")
    ver = data.get("versao")
    if not isinstance(ver, int) or ver < 1:
        raise ValueError("versão do arquivo inválida")
    if ver > VERSION:
        raise ValueError("arquivo feito numa versão mais nova do Tifão")
    raw_layers = data.get("camadas")
    if not isinstance(raw_layers, list) or not raw_layers or len(raw_layers) > MAX_LAYERS:
        raise ValueError("o arquivo não tem camadas (ou tem demais)")
    size = data.get("tamanho") if isinstance(data.get("tamanho"), dict) else {}
    layers = []
    for item in raw_layers:
        if not isinstance(item, dict):
            raise ValueError("camada inválida")
        layer = {"name": _clean_name(item.get("nome"), "Normal"), "visible": bool(item.get("visivel", True))}
        for key, attr in SLOTS:
            layer[attr] = _store(item[key], dest_dir) if item.get(key) else ""
        if not layer["front"]:
            raise ValueError("uma camada ficou sem imagem de frente")
        layers.append(layer)
    model = _store_model(data["modelo3d"], model_dir) if data.get("modelo3d") else None
    return {"name": _clean_name(data.get("nome"), "Personagem"), "layers": layers, "model": model,
            "sx": clamp_size(size.get("sx")), "sy": clamp_size(size.get("sy")), "s2": clamp_size(size.get("s2"))}
