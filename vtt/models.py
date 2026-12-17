"""Modelos 3D (STL, OBJ, PLY, GLB): leitores com limites, formato interno compacto (.lmesh) e malha pronta pro render.

Tudo vira uma "sopa de triângulos" Y-pra-cima: posições (n, 3) float32 + cor por vértice (n, 3) uint8, n múltiplo de 3.
Sem animação, sem luz própria: a cor do material/vértice/textura é assada nos vértices. Leitura é feita só com
numpy (sem executar nada do arquivo) e com tetos de tamanho e de triângulos, pra um arquivo ruim não travar nada.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct

import numpy as np

MAX_FILE = 24 * 1024 * 1024
MAX_TRIS = 150_000
MODEL_EXTS = (".stl", ".obj", ".ply", ".glb")
LMESH_EXT = ".lmesh"
GRAY = (178, 178, 184)
Z_UP = (".stl", ".ply")                 # esses formatos costumam vir com o Z pra cima (impressão 3D)


class ModelError(ValueError):
    pass


def is_model(path):
    return str(path).lower().endswith(MODEL_EXTS)


def _mesh(pos, col=None):
    pos = np.ascontiguousarray(pos, dtype="f4").reshape(-1, 3)
    if len(pos) == 0 or len(pos) % 3:
        raise ModelError("o modelo não tem triângulos")
    if len(pos) // 3 > MAX_TRIS:
        raise ModelError(f"modelo pesado demais ({len(pos) // 3:,} triângulos; o máximo é {MAX_TRIS:,}). "
                         "Simplifique no Blender (modificador Decimate) e importe de novo".replace(",", "."))
    if not np.isfinite(pos).all():
        raise ModelError("o modelo tem números inválidos")
    if col is None:
        col = np.tile(np.array(GRAY, dtype="u1"), (len(pos), 1))
    return pos, np.ascontiguousarray(col, dtype="u1").reshape(-1, 3)


def _read(path):
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise ModelError("arquivo grande demais (máx. 24 MB)")
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise ModelError(f"não consegui abrir: {e}") from e


def _tri_index(faces):
    """Lista de polígonos (listas de índices) -> índices de triângulos (leque a partir do 1º vértice)."""
    out = []
    for f in faces:
        for k in range(1, len(f) - 1):
            out.append((f[0], f[k], f[k + 1]))
            if len(out) > MAX_TRIS:
                raise ModelError(f"modelo pesado demais (máx. {MAX_TRIS // 1000} mil triângulos)")
    return np.asarray(out, dtype=np.int64).reshape(-1, 3)


# ------------------------------------------------------------------ STL
def load_stl(path):
    raw = _read(path)
    if len(raw) >= 84:
        n = struct.unpack("<I", raw[80:84])[0]
        if 84 + 50 * n == len(raw) and n > 0:
            if n > MAX_TRIS:
                raise ModelError(f"modelo pesado demais ({n} triângulos; máx. {MAX_TRIS})")
            rec = np.frombuffer(raw, dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=n, offset=84)
            return _mesh(rec["v"].reshape(-1, 3))
    txt = raw.decode("latin-1")
    nums = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", txt)
    if not nums:
        raise ModelError("não parece um STL")
    try:
        return _mesh(np.array(nums, dtype="f8")[: len(nums) // 3 * 3])
    except ValueError as e:
        raise ModelError("STL com números inválidos") from e


# ------------------------------------------------------------------ OBJ
def _mtl_colors(path):
    cols, cur = {}, None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                p = line.split()
                if not p:
                    continue
                if p[0] == "newmtl" and len(p) > 1:
                    cur = " ".join(p[1:])
                elif p[0] == "Kd" and cur and len(p) >= 4:
                    try:
                        cols[cur] = tuple(int(round(min(max(float(v), 0.0), 1.0) * 255)) for v in p[1:4])
                    except ValueError:
                        pass
    except OSError:
        pass
    return cols


def load_obj(path):
    raw = _read(path).decode("utf-8", errors="replace")
    verts, vcols, faces, fcols = [], [], [], []
    mats, cur = {}, None
    for line in raw.splitlines():
        if not line or line[0] == "#":
            continue
        p = line.split()
        t = p[0]
        if t == "v" and len(p) >= 4:
            try:
                verts.append((float(p[1]), float(p[2]), float(p[3])))
                if len(p) >= 7:
                    vcols.append(tuple(min(max(float(v), 0.0), 1.0) * 255 for v in p[4:7]))
            except ValueError:
                raise ModelError("OBJ com números inválidos") from None
        elif t == "f" and len(p) >= 4:
            idx = []
            for tok in p[1:]:
                try:
                    i = int(tok.split("/")[0])
                except ValueError:
                    raise ModelError("OBJ com face inválida") from None
                idx.append(i - 1 if i > 0 else len(verts) + i)
            faces.append(idx)
            fcols.append(cur)
        elif t == "mtllib" and len(p) > 1:
            mats.update(_mtl_colors(os.path.join(os.path.dirname(path), " ".join(p[1:]))))
        elif t == "usemtl" and len(p) > 1:
            cur = " ".join(p[1:])
        if len(faces) > MAX_TRIS * 2:
            raise ModelError("modelo pesado demais")
    if not verts or not faces:
        raise ModelError("OBJ sem triângulos")
    v = np.asarray(verts, dtype="f4")
    tri = _tri_index(faces)
    if tri.size == 0 or tri.min() < 0 or tri.max() >= len(v):
        raise ModelError("OBJ com índices fora do lugar")
    pos = v[tri].reshape(-1, 3)
    if len(vcols) == len(verts):
        col = np.asarray(vcols, dtype="f4")[tri].reshape(-1, 3)
    elif mats:
        per_face = []
        for f, m in zip(faces, fcols):
            per_face.extend([mats.get(m, GRAY)] * max(0, len(f) - 2))
        col = np.repeat(np.asarray(per_face, dtype="u1"), 3, axis=0)
    else:
        col = None
    return _mesh(pos, col)


# ------------------------------------------------------------------ PLY
_PLY_T = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2",
          "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4",
          "double": "f8", "float64": "f8"}


def load_ply(path):
    raw = _read(path)
    end = raw.find(b"end_header")
    if not raw.startswith(b"ply") or end < 0:
        raise ModelError("não parece um PLY")
    nl = raw.find(b"\n", end)
    head = raw[:end].decode("latin-1").replace("\r", "").split("\n")
    body = raw[nl + 1:]
    fmt, elements = None, []
    for line in head:
        p = line.split()
        if not p:
            continue
        if p[0] == "format":
            fmt = p[1]
        elif p[0] == "element" and len(p) >= 3:
            elements.append({"name": p[1], "n": int(p[2]), "props": []})
        elif p[0] == "property" and elements:
            if p[1] == "list" and len(p) >= 5:
                elements[-1]["props"].append(("list", p[4], p[2], p[3]))
            elif len(p) >= 3:
                elements[-1]["props"].append(("scalar", p[2], p[1]))
    if fmt not in ("ascii", "binary_little_endian", "binary_big_endian"):
        raise ModelError("formato de PLY desconhecido")
    for el in elements:
        if el["n"] < 0 or el["n"] > 6_000_000:
            raise ModelError("PLY grande demais")
    vertex = next((e for e in elements if e["name"] == "vertex"), None)
    face = next((e for e in elements if e["name"] == "face"), None)
    if vertex is None or face is None:
        raise ModelError("PLY sem vértices ou faces")
    names = [p[1] for p in vertex["props"] if p[0] == "scalar"]
    if not {"x", "y", "z"} <= set(names):
        raise ModelError("PLY sem posição x y z")
    try:
        if fmt == "ascii":
            verts, vcol, faces = _ply_ascii(body, elements, vertex, face)
        else:
            verts, vcol, faces = _ply_binary(body, elements, vertex, face, "<" if "little" in fmt else ">")
    except (ValueError, IndexError, struct.error) as e:
        if isinstance(e, ModelError):
            raise
        raise ModelError("PLY corrompido ou fora do que sei ler") from e
    tri = _tri_index(faces) if not isinstance(faces, np.ndarray) else faces
    if tri.size == 0 or tri.min() < 0 or tri.max() >= len(verts):
        raise ModelError("PLY com índices fora do lugar")
    pos = verts[tri].reshape(-1, 3)
    col = vcol[tri].reshape(-1, 3) if vcol is not None else None
    return _mesh(pos, col)


def _ply_colors(names, get):
    if all(c in names for c in ("red", "green", "blue")):
        return np.stack([get("red"), get("green"), get("blue")], axis=1).astype("f4")
    return None


def _ply_ascii(body, elements, vertex, face):
    lines = body.decode("latin-1").split("\n")
    pos = 0
    verts = vcol = faces = None
    for el in elements:
        chunk = lines[pos:pos + el["n"]]
        pos += el["n"]
        if el is vertex:
            names = [p[1] for p in el["props"] if p[0] == "scalar"]
            if len(names) != len(el["props"]):
                raise ModelError("PLY com listas em vértices")
            arr = np.array([l.split()[:len(names)] for l in chunk], dtype="f8")
            col = {n: arr[:, i] for i, n in enumerate(names)}
            verts = np.stack([col["x"], col["y"], col["z"]], axis=1).astype("f4")
            vcol = _ply_colors(names, lambda c: col[c])
        elif el is face:
            faces = []
            for l in chunk:
                p = l.split()
                k = int(p[0])
                faces.append([int(v) for v in p[1:1 + k]])
    return verts, vcol, faces


def _ply_binary(body, elements, vertex, face, end):
    off = 0
    verts = vcol = faces = None
    for el in elements:
        n = el["n"]
        if all(p[0] == "scalar" for p in el["props"]):
            dt = np.dtype([(p[1], end + _PLY_T[p[2]]) for p in el["props"]])
            arr = np.frombuffer(body, dtype=dt, count=n, offset=off)
            off += dt.itemsize * n
            if el is vertex:
                verts = np.stack([arr["x"], arr["y"], arr["z"]], axis=1).astype("f4")
                vcol = _ply_colors(dt.names, lambda c: arr[c])
            continue
        if el is not face:
            raise ModelError("PLY com elemento que não sei ler")
        lp = [p for p in el["props"] if p[0] == "list"]
        sc = [p for p in el["props"] if p[0] == "scalar"]
        if len(lp) != 1 or sc and el["props"].index(lp[0]) != len(el["props"]) - 1 and False:
            raise ModelError("PLY com faces num formato que não sei ler")
        _k, name, ct, it = lp[0]
        before = [p for p in el["props"][:el["props"].index(lp[0])]]
        if any(p[0] != "scalar" for p in before) or len(sc) != len(before):
            raise ModelError("PLY com faces num formato que não sei ler")
        pre = np.dtype([(p[1], end + _PLY_T[p[2]]) for p in before]).itemsize if before else 0
        cdt, idt = np.dtype(end + _PLY_T[ct]), np.dtype(end + _PLY_T[it])
        # caminho rápido: todo mundo triângulo
        fast = np.dtype([(f"p{i}", "u1") for i in range(pre)] + [("n", cdt), ("i", idt, (3,))]) if pre == 0 else None
        if fast is not None and off + fast.itemsize * n <= len(body):
            arr = np.frombuffer(body, dtype=fast, count=n, offset=off)
            if (arr["n"] == 3).all():
                faces = arr["i"].astype("i8")
                off += fast.itemsize * n
                continue
        out = []
        for _ in range(n):
            off += pre
            k = int(np.frombuffer(body, dtype=cdt, count=1, offset=off)[0])
            off += cdt.itemsize
            if k < 0 or k > 64:
                raise ModelError("PLY corrompido")
            out.append(np.frombuffer(body, dtype=idt, count=k, offset=off).astype("i8").tolist())
            off += idt.itemsize * k
        faces = out
    return verts, vcol, faces


# ------------------------------------------------------------------ GLB (glTF 2.0 binário)
_CT = {5120: "i1", 5121: "u1", 5122: "i2", 5123: "u2", 5125: "u4", 5126: "f4"}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_NORM = {"i1": 127.0, "u1": 255.0, "i2": 32767.0, "u2": 65535.0}


def _accessor(js, binchunk, idx):
    acc = js["accessors"][idx]
    if "sparse" in acc:
        raise ModelError("GLB com acessor esparso (sparse) não é suportado")
    dt = np.dtype("<" + _CT[acc["componentType"]])
    nc, count = _NCOMP[acc["type"]], int(acc["count"])
    if "bufferView" not in acc:
        return np.zeros((count, nc), dtype="f4")
    bv = js["bufferViews"][acc["bufferView"]]
    start = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    stride = int(bv.get("byteStride", 0)) or dt.itemsize * nc
    if stride == dt.itemsize * nc:
        arr = np.frombuffer(binchunk, dtype=dt, count=count * nc, offset=start).reshape(count, nc)
    else:
        if start + stride * (count - 1) + dt.itemsize * nc > len(binchunk):
            raise ModelError("GLB corrompido")
        raw = np.frombuffer(binchunk, dtype="u1", count=stride * count, offset=start) if start + stride * count <= len(
            binchunk) else np.frombuffer(binchunk[start:] + b"\0" * stride, dtype="u1")[: stride * count]
        arr = np.lib.stride_tricks.as_strided(raw, shape=(count, dt.itemsize * nc), strides=(stride, 1))
        arr = np.ascontiguousarray(arr).view(dt).reshape(count, nc)
    if acc.get("normalized") and dt.str[1:] in _NORM:
        return np.maximum(arr.astype("f4") / _NORM[dt.str[1:]], -1.0)
    return arr


def _node_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], dtype="f8").reshape(4, 4).T
    t = node.get("translation", [0, 0, 0])
    q = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    x, y, z, w = q
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = r * np.array(s)[None, :]
    m[:3, 3] = t
    return m


def _texture_pixels(js, binchunk, tex_idx, cache):
    if tex_idx in cache:
        return cache[tex_idx]
    px = None
    try:
        from io import BytesIO

        from PIL import Image
        src = js["textures"][tex_idx]["source"]
        img = js["images"][src]
        if "bufferView" in img:
            bv = js["bufferViews"][img["bufferView"]]
            data = binchunk[int(bv.get("byteOffset", 0)): int(bv.get("byteOffset", 0)) + int(bv["byteLength"])]
            im = Image.open(BytesIO(data))
            im.draft("RGB", (512, 512))
            im = im.convert("RGB")
            im.thumbnail((256, 256))
            px = np.asarray(im, dtype="f4") / 255.0
    except Exception:                       # textura ruim: fica só a cor do material
        px = None
    cache[tex_idx] = px
    return px


def load_glb(path):
    raw = _read(path)
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ModelError("não parece um GLB")
    ver, total = struct.unpack("<II", raw[4:12])
    if ver != 2:
        raise ModelError("só aceito glTF 2.0")
    js = binchunk = None
    off = 12
    while off + 8 <= min(len(raw), total):
        ln, ctype = struct.unpack("<II", raw[off:off + 8])
        data = raw[off + 8: off + 8 + ln]
        if ctype == 0x4E4F534A:
            try:
                js = json.loads(data.decode("utf-8"))
            except ValueError as e:
                raise ModelError("GLB com JSON inválido") from e
        elif ctype == 0x004E4942 and binchunk is None:
            binchunk = data
        off += 8 + ((ln + 3) & ~3)
    if js is None or binchunk is None:
        raise ModelError("GLB incompleto")
    if "KHR_draco_mesh_compression" in js.get("extensionsRequired", []) or \
            "EXT_meshopt_compression" in js.get("extensionsRequired", []):
        raise ModelError("GLB comprimido (Draco/Meshopt) não é suportado; exporte sem compressão")
    nodes, meshes, mats = js.get("nodes", []), js.get("meshes", []), js.get("materials", [])
    scene_i = js.get("scene", 0)
    roots = js.get("scenes", [{}])[scene_i].get("nodes", []) if js.get("scenes") else list(range(len(nodes)))
    pos_out, col_out, tris = [], [], 0
    tex_cache = {}

    def visit(i, parent, depth=0):
        nonlocal tris
        if depth > 64 or not (0 <= i < len(nodes)):
            return
        node = nodes[i]
        m = parent @ _node_matrix(node)
        if "mesh" in node and 0 <= node["mesh"] < len(meshes):
            for prim in meshes[node["mesh"]].get("primitives", []):
                if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                    continue
                at = prim["attributes"]
                p = _accessor(js, binchunk, at["POSITION"]).astype("f8")
                p = p @ m[:3, :3].T + m[:3, 3]
                if "indices" in prim:
                    ix = _accessor(js, binchunk, prim["indices"]).reshape(-1).astype("i8")
                else:
                    ix = np.arange(len(p), dtype="i8")
                ix = ix[: len(ix) // 3 * 3]
                if len(ix) and (ix.min() < 0 or ix.max() >= len(p)):
                    raise ModelError("GLB com índices fora do lugar")
                tris += len(ix) // 3
                if tris > MAX_TRIS:
                    raise ModelError(f"modelo pesado demais (máx. {MAX_TRIS} triângulos)")
                col = np.ones((len(p), 3), dtype="f4")
                mat = mats[prim["material"]] if "material" in prim and prim["material"] < len(mats) else {}
                pbr = mat.get("pbrMetallicRoughness", {})
                base = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1])[:3], dtype="f4")
                if "baseColorTexture" in pbr and "TEXCOORD_0" in at:
                    px = _texture_pixels(js, binchunk, pbr["baseColorTexture"]["index"], tex_cache)
                    if px is not None:
                        uv = _accessor(js, binchunk, at["TEXCOORD_0"]).astype("f4")
                        h, w = px.shape[:2]
                        u = np.mod(uv[:, 0], 1.0) * (w - 1)
                        v = np.mod(uv[:, 1], 1.0) * (h - 1)
                        col = px[v.astype(int), u.astype(int)]
                if "COLOR_0" in at:
                    c0 = _accessor(js, binchunk, at["COLOR_0"]).astype("f4")
                    col = col * (c0[:, :3] if c0.shape[1] >= 3 else 1.0)
                col = np.clip(col * base[None, :], 0.0, 1.0) * 255.0
                pos_out.append(p[ix].astype("f4"))
                col_out.append(col[ix])
        for ch in node.get("children", []):
            visit(ch, m, depth + 1)

    try:
        for r in roots:
            visit(r, np.eye(4))
    except (KeyError, IndexError, TypeError, ValueError, struct.error) as e:
        if isinstance(e, ModelError):
            raise
        raise ModelError("GLB corrompido ou fora do que sei ler") from e
    if not pos_out:
        raise ModelError("GLB sem triângulos")
    return _mesh(np.concatenate(pos_out), np.concatenate(col_out).astype("u1"))


# ------------------------------------------------------------------ entrada / formato interno
def load_any(path):
    """Lê STL/OBJ/PLY/GLB e devolve (posições, cores) já com o Y pra cima."""
    ext = os.path.splitext(path)[1].lower()
    loader = {".stl": load_stl, ".obj": load_obj, ".ply": load_ply, ".glb": load_glb}.get(ext)
    if loader is None:
        raise ModelError("formato não suportado (use STL, OBJ, PLY ou GLB)")
    pos, col = loader(path)
    if ext in Z_UP:
        pos = np.stack([pos[:, 0], pos[:, 2], -pos[:, 1]], axis=1)        # Z pra cima -> Y pra cima
    return np.ascontiguousarray(pos, dtype="f4"), col


def save_lmesh(pos, col, dest):
    tmp = dest + ".tmp"
    with open(tmp, "wb") as f:
        np.savez_compressed(f, pos=pos, col=col)
    os.replace(tmp, dest)


def load_lmesh(path):
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise ModelError("modelo grande demais")
        with np.load(path, allow_pickle=False) as z:
            pos, col = z["pos"], z["col"]
    except (OSError, ValueError, KeyError) as e:
        if isinstance(e, ModelError):
            raise
        raise ModelError(f"modelo ilegível: {e}") from e
    if pos.dtype != np.float32 or col.dtype != np.uint8 or pos.shape != col.shape or pos.ndim != 2 or pos.shape[1] != 3:
        raise ModelError("modelo corrompido")
    return _mesh(pos, col)


def import_model(src, dest_dir):
    """Converte o arquivo pro formato interno dentro de `dest_dir`. Devolve (caminho absoluto, nº de triângulos)."""
    pos, col = load_any(src)
    os.makedirs(dest_dir, exist_ok=True)
    base = re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(src))[0])[:40] or "modelo"
    name, n = base + LMESH_EXT, 2
    while os.path.exists(os.path.join(dest_dir, name)):
        name, n = f"{base}-{n}{LMESH_EXT}", n + 1
    dest = os.path.join(dest_dir, name)
    save_lmesh(pos, col, dest)
    return dest, len(pos) // 3


_cache = {}


def prepared(path, flip=0):
    """Malha normalizada pra caber em 1 célula: base em y=0, centrada em x/z, maior lado horizontal = 1.
    `flip` 1 = deita o eixo (Z <-> Y), pra modelos que vieram de lado. Guardada em cache."""
    key = (path, int(flip), os.path.getmtime(path))
    hit = _cache.get(key)
    if hit is not None:
        return hit
    pos, col = load_lmesh(path)
    pos = pos.astype("f4")
    if flip:
        pos = np.stack([pos[:, 0], pos[:, 2], -pos[:, 1]], axis=1)
    lo, hi = pos.min(axis=0), pos.max(axis=0)
    side = max(float(hi[0] - lo[0]), float(hi[2] - lo[2]), 1e-6)
    pos = (pos - np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2], dtype="f4")) / side
    res = (pos.astype("f4"), col)
    if len(_cache) > 24:
        _cache.pop(next(iter(_cache)))
    _cache[key] = res
    return res


def extent(path, flip, scale, yaw, stretch=(1.0, 1.0, 1.0)):
    """Tamanho (x, y, z) do modelo depois de escala, esticar (largura, altura, profundidade) e giro."""
    pos, _ = prepared(path, flip)
    sx, sy, sz = stretch
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    px, pz = pos[:, 0] * sx, pos[:, 2] * sz
    xs = px * c + pz * s
    zs = -px * s + pz * c
    return (float(xs.max() - xs.min()) * scale, float(pos[:, 1].max()) * sy * scale, float(zs.max() - zs.min()) * scale)


def vertices(path, flip, scale, yaw, cx, y0, cz, tint=None, stretch=(1.0, 1.0, 1.0)):
    """Vértices prontos pro render (n, 9): posição, normal plana por face e cor. O centro do modelo vai pra (cx, cz)."""
    pos, col = prepared(path, flip)
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    x, y, z = pos[:, 0] * stretch[0], pos[:, 1] * stretch[1], pos[:, 2] * stretch[2]
    # centro do retângulo girado, pra bater com `extent` (a pegada é a caixa do modelo girado)
    xs, zs = x * c + z * s, -x * s + z * c
    ox, oz = (xs.max() + xs.min()) / 2, (zs.max() + zs.min()) / 2
    w = np.stack([(xs - ox) * scale + cx, y * scale + y0, (zs - oz) * scale + cz], axis=1).astype("f4")
    tri = w.reshape(-1, 3, 3)
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.where(ln > 1e-12, nrm / np.maximum(ln, 1e-12), np.array([[0.0, 1.0, 0.0]]))
    out = np.empty((len(w), 9), dtype="f4")
    out[:, 0:3] = w
    out[:, 3:6] = np.repeat(nrm, 3, axis=0)
    out[:, 6:9] = col.astype("f4") / 255.0
    if tint is not None:
        out[:, 6:9] *= np.asarray(tint, dtype="f4")[None, :]
    return out
