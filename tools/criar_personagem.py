"""Cria um arquivo de personagem (.json) do Lichal, com as imagens 2D e, se quiser, o modelo 3D dentro.

Uso (na pasta do programa):

  uv run --with pillow --with numpy python tools/criar_personagem.py "Quibungo" \\
      --imagens de_lado.webp costas.webp frente.webp agachado.png \\
      --modelo quibungo.obj --escala 4 -o Quibungo.json

  --imagens   uma ou mais imagens; cada uma vira uma camada do token (nome = nome do arquivo, ou use --camadas)
  --camadas   nomes das camadas, na mesma ordem das imagens (opcional)
  --modelo    modelo 3D (STL, OBJ, PLY ou GLB, até 150 mil triângulos); vira ser vivo ao importar
  --escala    largura do modelo em células (padrão 4)
  --giro      giro inicial do modelo em graus (padrão 0)
  --deitar    use se o modelo veio deitado de lado
  --tamanho   tamanho do token (0.3 a 4, padrão 1.5)
  -o          arquivo de saída (padrão: <nome>.json)

Depois é só importar em Meus > Importar. Se o modelo tiver cores (OBJ com cor por vértice, PLY ou GLB), elas vão junto.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vtt import charfile, models  # noqa: E402
from vtt.images import pretty_name  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cria um personagem .json do Lichal (2D + 3D opcional)")
    ap.add_argument("nome")
    ap.add_argument("--imagens", nargs="+", required=True)
    ap.add_argument("--camadas", nargs="*", default=[])
    ap.add_argument("--modelo")
    ap.add_argument("--escala", type=float, default=4.0)
    ap.add_argument("--giro", type=float, default=0.0)
    ap.add_argument("--deitar", action="store_true")
    ap.add_argument("--tamanho", type=float, default=1.5)
    ap.add_argument("-o", "--saida")
    a = ap.parse_args(argv)

    for p in a.imagens + ([a.modelo] if a.modelo else []):
        if not os.path.isfile(p):
            ap.error(f"não achei o arquivo: {p}")
    nomes = list(a.camadas) + [pretty_name(os.path.basename(p)) for p in a.imagens[len(a.camadas):]]
    layers = [types.SimpleNamespace(name=nomes[i], front=p, back="", mini=p, down="", visible=(i == 0))
              for i, p in enumerate(a.imagens)]
    out = a.saida or (a.nome.strip().replace(" ", "_") + ".json")
    model = None
    with tempfile.TemporaryDirectory() as tmp:
        if a.modelo:
            try:
                lm, tris = models.import_model(a.modelo, tmp)
            except models.ModelError as e:
                sys.exit(f"modelo não serve: {e}")
            print(f"modelo: {tris:,} triângulos".replace(",", "."))
            model = {"path": lm, "mscale": a.escala, "yaw": a.giro, "flip": 1 if a.deitar else 0}
        try:
            charfile.export_character(out, a.nome, layers, sizes=(a.tamanho,) * 3, model=model)
        except ValueError as e:
            sys.exit(f"não deu: {e}")
    print(f"pronto: {out} ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
