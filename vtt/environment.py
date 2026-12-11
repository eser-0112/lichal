"""Ciclo dia/noite: a partir da hora (0-24) calcula céu, luz principal e ambiente."""
import math

import numpy as np


def _lerp(a, b, t):
    return a + (b - a) * t


def _smooth(e0, e1, x):
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


NIGHT_SKY = np.array([0.015, 0.02, 0.06])
DAY_SKY = np.array([0.50, 0.70, 0.95])
DUSK_SKY = np.array([0.95, 0.50, 0.30])
NIGHT_AMB = np.array([0.07, 0.08, 0.16])
DAY_AMB = np.array([0.40, 0.42, 0.50])


def environment(hour):
    a = (hour - 6.0) / 12.0 * math.pi
    sun = np.array([math.cos(a), math.sin(a), 0.35])
    sun /= np.linalg.norm(sun)
    h = math.sin(a)  # altura do sol: 1 ao meio-dia, -1 à meia-noite

    day = _smooth(-0.12, 0.35, h)
    dusk = math.exp(-((h / 0.25) ** 2))

    sky = _lerp(NIGHT_SKY, DAY_SKY, day)
    sky = _lerp(sky, DUSK_SKY, dusk * 0.6)

    ambient = _lerp(NIGHT_AMB, DAY_AMB, day) + dusk * np.array([0.22, 0.10, 0.04])

    if h >= 0:
        strength = min(h * 4.0, 1.0)
        warm = 1.0 - min(h * 2.5, 1.0)
        light_dir = sun
        light_color = _lerp(np.array([1.0, 0.96, 0.88]), np.array([1.0, 0.55, 0.28]), warm) * strength * 0.95
    else:  # lua
        strength = min(-h * 4.0, 1.0) * 0.22
        light_dir = -sun
        light_color = np.array([0.45, 0.55, 1.0]) * strength

    tint = np.clip(ambient * 1.4 + light_color * 0.55, 0.25, 1.15)

    return {
        "night": 1.0 - day,
        "sky": sky,
        "ambient": ambient,
        "light_dir": light_dir,
        "light_color": light_color,
        "tint": tint,
    }


WEATHER_FX = ["rain", "storm", "snow", "fog", "sand", "ash", "fireflies", "aurora", "blood"]
SAND_SKY = np.array([0.80, 0.62, 0.36])
ASH_SKY = np.array([0.30, 0.24, 0.23])
BLOOD_SKY = np.array([0.34, 0.02, 0.04])      # céu da Lua de Sangue (a Hexatombe de Ordem Paranormal)
BLOOD_TOP = np.array([0.10, 0.0, 0.02])


def apply_weather(env, rain=0.0, snow=0.0, fog=0.0, storm=0.0, sand=0.0, ash=0.0, fireflies=0.0, aurora=0.0,
                  flash=0.0, blood=0.0):
    """Modifica o ambiente conforme o clima (valores 0..1). Devolve um dict novo.
    `flash` é o clarão de um relâmpago (0..1)."""
    e = dict(env)
    night = float(env.get("night", 0.0))
    k = ((1.0 - 0.55 * rain) * (1.0 - 0.30 * snow) * (1.0 - 0.60 * fog) * (1.0 - 0.75 * storm)
         * (1.0 - 0.45 * sand) * (1.0 - 0.55 * ash))
    e["light_color"] = env["light_color"] * k
    e["ambient"] = env["ambient"] * (1.0 + 0.20 * snow + 0.10 * fog) * (1.0 - 0.25 * storm) * (1.0 - 0.15 * ash)
    gray_amt = max(rain * 0.5, snow * 0.35, fog * 0.85, storm * 0.8)
    lum = float(np.mean(env["sky"]))
    gray = np.array([lum * 1.05 + 0.02] * 3)
    sky = _lerp(env["sky"], gray, gray_amt) * (1.0 - 0.25 * rain) * (1.0 - 0.45 * storm)
    if sand > 0:
        sky = _lerp(sky, SAND_SKY * (0.25 + 0.75 * (1.0 - night)), sand * 0.85)
        e["ambient"] = e["ambient"] + sand * np.array([0.10, 0.07, 0.02]) * (1.0 - night)
    if ash > 0:
        sky = _lerp(sky, ASH_SKY * (0.3 + 0.7 * (1.0 - night)), ash * 0.75)
        e["ambient"] = e["ambient"] + ash * np.array([0.08, 0.03, 0.02])
    if aurora > 0:  # só aparece de noite; dá um brilho verde-azulado no ambiente
        e["ambient"] = e["ambient"] + aurora * night * np.array([0.02, 0.07, 0.06])
    if flash > 0:
        sky = np.clip(sky + flash * np.array([0.55, 0.58, 0.70]), 0.0, 1.0)
        e["ambient"] = e["ambient"] + flash * np.array([0.55, 0.58, 0.75])
        e["light_color"] = e["light_color"] + flash * np.array([0.5, 0.55, 0.8])
    sky_top_k = 0.55 + 0.45 * max(fog, sand, ash)
    if blood > 0:          # Lua de Sangue: tudo avermelhado, escuro e abafado, com a lua enorme no céu
        e["light_color"] = _lerp(e["light_color"], np.array([0.42, 0.05, 0.05]), blood * 0.85)
        e["ambient"] = _lerp(e["ambient"], np.array([0.30, 0.045, 0.06]), blood * 0.9)
        sky = _lerp(sky, BLOOD_SKY, blood * 0.92)
    e["sky"] = sky
    e["sky_top"] = _lerp(sky * sky_top_k, BLOOD_TOP, blood * 0.9) if blood > 0 else sky * sky_top_k
    e["fog_density"] = (0.00018 + fog * 0.0035 + snow * 0.0004 + rain * 0.0003 + storm * 0.0009
                        + sand * 0.0045 + ash * 0.0018)
    e["fog_density"] += blood * 0.0012
    e["blood"] = blood
    e["aurora"] = aurora * night
    e["fireflies_night"] = fireflies * night
    return e


def format_hour(hour):
    h = int(hour) % 24
    m = int((hour % 1.0) * 60)
    return f"{h:02d}:{m:02d}"
