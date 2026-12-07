import math

import numpy as np

from .mathx import look_at, normalize, perspective


class OrbitCamera:
    """Câmera orbital em volta de um alvo no chão. yaw = giro, pitch = tilt."""

    def __init__(self):
        self.target = np.zeros(3)
        self.distance = 14.0
        self.yaw = math.radians(35)
        self.pitch = math.radians(42)
        self.fov = math.radians(50)
        self.aspect = 16 / 9
        self.near = 0.1
        self.far = 400.0
        self.min_distance = 0.8       # zoom máximo (bem perto)
        self.max_distance = 80.0      # zoom mínimo: o app ajusta pro mapa inteiro caber
        self.fly = False              # câmera livre: voa pelo mapa em vez de orbitar um ponto
        self.eye = np.array([0.0, 6.0, 12.0])

    # --- estado derivado -------------------------------------------------
    @property
    def forward3(self):
        """Direção completa pra onde a câmera olha (pitch positivo = olhando pra baixo)."""
        cp = math.cos(self.pitch)
        return -np.array([cp * math.sin(self.yaw), math.sin(self.pitch), cp * math.cos(self.yaw)])

    def toggle_fly(self):
        """Alterna entre orbitar e voar mantendo exatamente o mesmo enquadramento."""
        if not self.fly:
            self.eye = self.position.copy()
            self.fly = True
        else:
            fwd = self.forward3
            if fwd[1] < -0.05 and self.eye[1] > 0:       # olhando pro chão: o alvo é onde o olhar bate
                dist = min(self.eye[1] / -fwd[1], self.max_distance)
            else:
                dist = min(max(self.distance, 3.0), self.max_distance)
            self.distance = max(dist, 3.0)
            self.target = self.eye + fwd * self.distance
            self.target[1] = max(self.target[1], 0.0)
            self.fly = False
        return self.fly

    def fly_move(self, right, forward, up):
        """Voo: forward segue o olhar (inclusive pra cima/baixo), right é o lado, up é vertical."""
        self.eye = self.eye + self.forward3 * forward + self.right_h * right + np.array([0.0, up, 0.0])
        self.eye[1] = min(max(self.eye[1], 0.3), max(150.0, self.max_distance))

    @property
    def position(self):
        if self.fly:
            return self.eye
        cp = math.cos(self.pitch)
        offset = np.array([cp * math.sin(self.yaw), math.sin(self.pitch), cp * math.cos(self.yaw)])
        return self.target + offset * self.distance

    @property
    def forward_h(self):
        """Direção horizontal para onde a câmera olha."""
        return np.array([-math.sin(self.yaw), 0.0, -math.cos(self.yaw)])

    @property
    def right_h(self):
        """Direita da câmera, no plano horizontal (usada nos billboards)."""
        return np.array([math.cos(self.yaw), 0.0, -math.sin(self.yaw)])

    @property
    def view(self):
        if self.fly:
            return look_at(self.eye, self.eye + self.forward3)
        return look_at(self.position, self.target)

    @property
    def proj(self):
        return perspective(self.fov, self.aspect, self.near, self.far)

    @property
    def vp(self):
        return self.proj @ self.view

    def fit_limits(self, radius):
        """Ajusta o zoom pro tamanho do mapa: dá pra afastar até o mapa inteiro caber e chegar bem perto."""
        self.max_distance = max(80.0, radius * 2.4)
        self.far = max(400.0, self.max_distance * 4.0)

    # --- controles -------------------------------------------------------
    def orbit(self, dx, dy):
        self.yaw -= dx * 0.005
        lo = -1.45 if self.fly else 0.12
        self.pitch = min(max(self.pitch + dy * 0.005, lo), 1.5)

    def zoom(self, amount):
        if self.fly:
            self.fly_move(0.0, amount * 1.2, 0.0)
            return
        self.distance = min(max(self.distance * (0.9 ** amount), self.min_distance), self.max_distance)

    def pan(self, right, forward):
        """right/forward em unidades de mundo."""
        if self.fly:
            self.eye = self.eye + self.right_h * right + self.forward_h * forward
            return
        self.target = self.target + self.right_h * right + self.forward_h * forward

    # --- picking ---------------------------------------------------------
    def ray(self, mx, my, width, height):
        """Raio (origem, direção) que passa pelo pixel (mx, my) da janela."""
        x = 2.0 * mx / width - 1.0
        y = 1.0 - 2.0 * my / height
        inv = np.linalg.inv(self.vp)
        far = inv @ np.array([x, y, 1.0, 1.0])
        far = far[:3] / far[3]
        origin = self.position
        return origin, normalize(far - origin)
