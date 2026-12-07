"""Matemática 3D mínima (numpy). Convenção: matrizes 4x4 linha-maior, vetor coluna (M @ v)."""
import math

import numpy as np


def normalize(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def perspective(fovy, aspect, near, far):
    f = 1.0 / math.tan(fovy / 2.0)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2.0 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def look_at(eye, target, up=(0.0, 1.0, 0.0)):
    eye = np.asarray(eye, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    up = np.asarray(up, dtype=np.float64)
    f = normalize(target - eye)
    s = normalize(np.cross(f, up))
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


def model_from_columns(c0, c1, c2, t):
    """Monta uma matriz modelo a partir dos eixos locais (já escalados) e da translação."""
    m = np.eye(4)
    m[:3, 0] = c0
    m[:3, 1] = c1
    m[:3, 2] = c2
    m[:3, 3] = t
    return m


def ray_plane_y(origin, direction, y=0.0):
    """Interseção do raio com o plano horizontal y=const. None se não acertar."""
    if abs(direction[1]) < 1e-9:
        return None
    t = (y - origin[1]) / direction[1]
    if t < 0:
        return None
    return origin + direction * t


def ray_sphere(origin, direction, center, radius):
    """Distância t até a esfera (ou None)."""
    oc = origin - center
    b = float(np.dot(oc, direction))
    c = float(np.dot(oc, oc)) - radius * radius
    disc = b * b - c
    if disc < 0:
        return None
    s = math.sqrt(disc)
    t = -b - s
    if t < 0:
        t = -b + s
    return t if t >= 0 else None


def ray_aabb(origin, direction, lo, hi):
    """Distância t até uma caixa alinhada aos eixos (ou None)."""
    tmin, tmax = 0.0, float("inf")
    for i in range(3):
        d = direction[i]
        if abs(d) < 1e-12:
            if origin[i] < lo[i] or origin[i] > hi[i]:
                return None
            continue
        t1, t2 = (lo[i] - origin[i]) / d, (hi[i] - origin[i]) / d
        if t1 > t2:
            t1, t2 = t2, t1
        tmin, tmax = max(tmin, t1), min(tmax, t2)
        if tmin > tmax:
            return None
    return tmin
