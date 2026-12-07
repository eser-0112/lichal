"""Gera os tokens de exemplo do Lichal (arte original, desenhada por código, sem direitos de terceiros).

Uso: python3 tools/make_tokens.py
Escreve em tokens/: aventureira.webp, aventureira_armadura.webp, mago.webp, mago_arcano.webp
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "tokens")
S = 512          # tamanho final
K = 2            # supersampling


def canvas():
    return Image.new("RGBA", (S * K, S * K), (0, 0, 0, 0))


def P(v):
    return int(v * K)


def finish(im, name):
    im = im.resize((S, S), Image.LANCZOS)
    os.makedirs(OUT, exist_ok=True)
    im.save(os.path.join(OUT, name), "WEBP", quality=88, method=6)


def shadow(d):
    d.ellipse([P(150), P(470), P(362), P(504)], fill=(0, 0, 0, 70))


def outline(im, color=(25, 20, 30, 255), w=5):
    """Contorno simples: dilata o alfa e pinta atrás."""
    a = im.split()[3]
    big = a.filter(ImageFilter.MaxFilter(w * K * 2 + 1))
    bg = Image.new("RGBA", im.size, color)
    bg.putalpha(big)
    return Image.alpha_composite(bg, im)


def head(d, cx, cy, r, skin, hair, face_dir=1):
    d.ellipse([P(cx - r), P(cy - r), P(cx + r), P(cy + r)], fill=skin)
    # olhos
    for ex in (-0.38, 0.38):
        x = cx + ex * r
        d.ellipse([P(x - 7), P(cy - 6), P(x + 7), P(cy + 14)], fill=(30, 25, 35, 255))
        d.ellipse([P(x - 3), P(cy - 2), P(x + 2), P(cy + 3)], fill=(255, 255, 255, 255))
    d.arc([P(cx - 18), P(cy + 18), P(cx + 18), P(cy + 42)], 20, 160, fill=(120, 50, 50, 255), width=P(3))


def aventureira(armor):
    im = canvas()
    d = ImageDraw.Draw(im)
    shadow(d)
    cloak = (40, 110, 80, 255) if not armor else (90, 100, 120, 255)
    cloak2 = (28, 80, 58, 255) if not armor else (65, 72, 88, 255)
    tunic = (196, 150, 70, 255) if not armor else (170, 175, 190, 255)
    # capa
    d.polygon([(P(160), P(250)), (P(352), P(250)), (P(392), P(470)), (P(120), P(470))], fill=cloak2)
    # pernas
    d.rounded_rectangle([P(208), P(400), P(250), P(480)], P(10), fill=(70, 50, 40, 255))
    d.rounded_rectangle([P(262), P(400), P(304), P(480)], P(10), fill=(70, 50, 40, 255))
    # corpo
    d.rounded_rectangle([P(186), P(246), P(326), P(412)], P(28), fill=tunic)
    d.rectangle([P(186), P(350), P(326), P(366)], fill=(80, 55, 35, 255))
    d.rectangle([P(246), P(346), P(266), P(370)], fill=(235, 200, 90, 255))
    # braços
    d.rounded_rectangle([P(150), P(256), P(190), P(366)], P(18), fill=cloak)
    d.rounded_rectangle([P(322), P(256), P(362), P(366)], P(18), fill=cloak)
    # arco
    d.arc([P(340), P(200), P(450), P(430)], 270, 90, fill=(120, 80, 40, 255), width=P(8))
    d.line([P(395), P(205), P(395), P(425)], fill=(235, 235, 220, 255), width=P(2))
    # cabeça e cabelo
    d.ellipse([P(168), P(98), P(344), P(274)], fill=(150, 70, 40, 255))
    head(d, 256, 190, 70, (240, 200, 165, 255), None)
    d.pieslice([P(176), P(110), P(336), P(240)], 180, 360, fill=(150, 70, 40, 255))
    # capuz / elmo
    if armor:
        d.pieslice([P(172), P(100), P(340), P(250)], 180, 360, fill=(150, 158, 175, 255))
        d.rectangle([P(172), P(172), P(340), P(182)], fill=(120, 128, 145, 255))
        d.polygon([(P(256), P(88)), (P(272), P(130)), (P(240), P(130))], fill=(200, 60, 60, 255))
    else:
        d.pieslice([P(170), P(96), P(342), P(250)], 180, 360, fill=cloak)
    return outline(im)


def mago(arcane):
    im = canvas()
    d = ImageDraw.Draw(im)
    shadow(d)
    robe = (60, 70, 160, 255) if not arcane else (110, 60, 170, 255)
    robe2 = (42, 50, 120, 255) if not arcane else (78, 40, 128, 255)
    trim = (230, 200, 90, 255)
    # túnica
    d.polygon([(P(190), P(240)), (P(322), P(240)), (P(372), P(480)), (P(140), P(480))], fill=robe)
    d.polygon([(P(240), P(250)), (P(272), P(250)), (P(300), P(480)), (P(212), P(480))], fill=robe2)
    d.rectangle([P(150), P(462), P(362), P(480)], fill=trim)
    d.rectangle([P(190), P(330), P(322), P(344)], fill=trim)
    # mangas
    d.rounded_rectangle([P(148), P(246), P(196), P(350)], P(20), fill=robe)
    d.rounded_rectangle([P(316), P(246), P(364), P(350)], P(20), fill=robe)
    # cajado
    d.line([P(414), P(120), P(414), P(480)], fill=(110, 75, 40, 255), width=P(10))
    d.ellipse([P(392), P(86), P(436), P(130)], fill=(120, 230, 255, 255) if not arcane else (255, 130, 255, 255))
    # barba e cabeça
    d.polygon([(P(204), P(210)), (P(308), P(210)), (P(256), P(330))], fill=(235, 235, 235, 255))
    head(d, 256, 188, 66, (235, 195, 160, 255), None)
    d.polygon([(P(200), P(230)), (P(312), P(230)), (P(256), P(300))], fill=(235, 235, 235, 255))
    # chapéu
    d.ellipse([P(150), P(112), P(362), P(160)], fill=robe2)
    d.polygon([(P(190), P(138)), (P(322), P(138)), (P(262), P(10))], fill=robe)
    d.rectangle([P(194), P(124), P(318), P(142)], fill=trim)
    out = outline(im)
    if arcane:
        glow = Image.new("RGBA", out.size, (0, 0, 0, 0))
        g = ImageDraw.Draw(glow)
        g.ellipse([P(372), P(66), P(456), P(150)], fill=(255, 140, 255, 120))
        glow = glow.filter(ImageFilter.GaussianBlur(P(10)))
        out = Image.alpha_composite(glow, out)
    return out


def main():
    finish(aventureira(False), "aventureira.webp")
    finish(aventureira(True), "aventureira_armadura.webp")
    finish(mago(False), "mago.webp")
    finish(mago(True), "mago_arcano.webp")
    print("tokens gerados em", OUT)


if __name__ == "__main__":
    sys.exit(main())
