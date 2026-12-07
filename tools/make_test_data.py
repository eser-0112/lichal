"""Gera as imagens de teste (arte sintética, sem direitos de terceiros). Uso: python3 tools/make_test_data.py"""
import os
import random

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data")
TOK = os.path.join(ROOT, "tokens")


def masmorra():
    w, h, ppc = 4725, 4620, 70
    im = Image.new("RGBA", (w, h), (38, 34, 44, 255))
    d = ImageDraw.Draw(im)
    rnd = random.Random(7)
    for _ in range(40):
        rw, rh = rnd.randint(4, 12) * ppc, rnd.randint(4, 10) * ppc
        x, y = rnd.randrange(0, w - rw, ppc), rnd.randrange(0, h - rh, ppc)
        d.rectangle([x, y, x + rw, y + rh], fill=(120, 112, 100, 255), outline=(20, 18, 24, 255), width=6)
    for x in range(0, w, ppc):
        d.line([x, 0, x, h], fill=(0, 0, 0, 90), width=2)
    for y in range(0, h, ppc):
        d.line([0, y, w, y], fill=(0, 0, 0, 90), width=2)
    im.save(os.path.join(DATA, "masmorra.png"), optimize=True)


def tokens():
    base = Image.open(os.path.join(TOK, "mago.webp")).convert("RGBA")
    for name, size, tint in (("teste_frente", 2000, None), ("teste_costas", 2000, (90, 60, 40)), ("teste_mini", 900, None)):
        im = base.resize((size, size), Image.LANCZOS)
        if tint:
            ov = Image.new("RGBA", im.size, tint + (110,))
            ov.putalpha(Image.eval(im.split()[3], lambda a: 110 if a else 0))
            im = Image.alpha_composite(im, ov)
        im.save(os.path.join(DATA, name + ".png"), optimize=True)


if __name__ == "__main__":
    masmorra()
    tokens()
    print("ok")
