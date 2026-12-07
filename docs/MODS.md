# Mods do Lichal

Mod = pasta em `mods/<nome>/` com um `mod.json` e, se tiver código, um `mod.py`. O programa não sabe nada de nenhum
mod específico (nem de fichas, nem de dados): apagar a pasta do mod tira a função inteira.

Botão **Mods** na barra de baixo: lista, liga e desliga cada mod. Cada mod com código também põe um botão próprio na barra.

## Segurança
- O código do mod roda só no computador de quem o instalou e **nunca viaja pela rede**.
- Na 1ª vez que um mod com código vai carregar, o programa pede permissão (botão "Permitir e carregar"). Se o
  `mod.py` mudar, pede de novo.
- Mod com erro (ao carregar ou durante o uso) é desligado sozinho e o jogo continua. `mod.json` quebrado aparece com o erro.
- Mod instalado é código que roda no seu PC: só instale de quem você confia.

## Estrutura mínima

```
mods/oi/
  mod.json   {"name": "Oi", "version": "1.0", "author": "eu", "description": "..."}
  mod.py
```

```python
class Janela:
    open = False
    modal = False               # True = tela cheia que prende o teclado/mouse (como a das fichas)
    def draw(self, ui, W, H):   # desenha com o `ui` do programa (ui.panel, ui.button, ui.text...)
        ui.panel(100, 100, 200, 80)
        ui.text(110, 110, "Oi!")

def register(api):
    j = Janela()
    def abrir():
        j.open = not j.open
    api.set_overlay(j)
    api.add_bar_button("Oi", abrir)
```

Campos opcionais do overlay: `wants_keys()`, `on_char(ch)`, `on_key(key, mods, win)`, `on_drop(paths)`,
`on_scroll(dy, ctrl)`, `on_cursor(x, y)`, `on_release()`.

## O que a `api` oferece
`add_bar_button(label, fn)`, `set_overlay(obj)`, `say(texto)`, `open_link(url)`, `pick_file(titulo, tipo, fn)`,
`images()` (cache de imagens; `.big` = alta resolução), `colors` (TEXT, DIM, ACCENT, TRACK), `room_open()`,
`my_name()`, `is_player()`, `chat_post(texto, caminho_da_imagem='')`, `chat_messages()`, `load_data(padrão)` / `save_data(valor)`
(guarda em `mods_data/<mod>/`), `export(obj)` / `other("id-do-mod")` (um mod usar outro), `data_dir`, `meta` (o mod.json).

Construir no mapa (só o mestre): `view_cell()` (célula no centro da vista), `ground_at(célula)` e
`place_props(grupos, origem)`, que acrescenta peças num passo só (Ctrl+Z desfaz). Cada grupo é
`{"kind": "wall", "cells": [(dx, dz), ...], "elev": 0.0, "size": (1, 2.25, 1), "win": True, ...}`; tipos aceitos: parede, chão,
laje, teto, porta, escada, rampa e caixa.

## Mods que acompanham o Lichal (cada um é um zip à parte)

**Casa** — monta uma casa oca de 1 a 6 andares no centro da tela: chão, paredes, janelas, porta na frente, uma laje por andar,
escada ligando os andares (com vão na laje) e teto. Você escolhe largura, profundidade e andares, e se quer janelas, escada e teto.
Só o mestre constrói. Ctrl+Z desfaz a casa inteira.

**Pistas** — biblioteca de pistas (título, texto de até 280 letras e uma imagem). "Ver em tela grande" abre a pista
pra mostrar na chamada; "Mandar pro chat" envia título, texto e imagem pra sala (quem não tem o mod vê no chat normal).

**Painel do Mestre** — iniciativa, rodada e vida (HP) dos combatentes. "Pegar tokens do mapa" puxa os nomes dos tokens,
"Rolar d20 pra todos" sorteia e ordena, "Próximo turno" passa a vez, seleciona o token e avisa no chat da sala.

**Criador de Tokens** — monta o personagem `.json` dentro do programa (nome, mini 2D, frente, costas, caído, modelo 3D opcional
com escala/giro e tamanho) e já importa em Meus. Faz o mesmo que `tools/criar_personagem.py`. Os arquivos ficam em `mods_data/criador_tokens/personagens/`.

**Gerador de Mapas** — masmorra (salas, corredores de 1 casa e portas nas entradas) ou caverna, de 16x16 a 48x48, com semente,
prévia no painel e "Colocar no centro da tela" (Ctrl+Z desfaz). Só o mestre constrói.

**Fichas** — importa o PDF da sua ficha e mostra como imagem (só lê, nunca altera o PDF). Zoom, arrastar, páginas,
"Descrição da alteração da ficha" (escreva ou solte um `.txt`) e fichas em branco que vêm no próprio mod (pasta `modelos/`: D&D 5.5, D&D 5E, Tormenta20, Ordem Paranormal e Ordem Paranormal Selo);
o botão abre o PDF no seu leitor/navegador pra preencher e salvar. No `mod.json` cada sistema tem `"file"` (arquivo dentro do mod),
ou `"url"`, ou `"search"` (abre uma busca na web). É pessoal: fica em `mods_data/fichas/`, não vai pra
sala, não liga em token. Precisa do `pypdfium2`: com uv, acrescente `--with pypdfium2` no comando de abrir o Lichal (`uv run --with moderngl --with glfw --with numpy --with pillow --with pypdfium2 main.py`); com pip, `pip install -r requirements.txt`. Já vai no pacote do Windows.

**Modificadores** (em andamento) — escolha o sistema (D&D 5E/5.5, Tormenta20, Ordem Paranormal, Outro) e escreva seus bônus de
atributos, resistências, perícias e bônus de proficiência (D&D) (clique no número e digite, ou -/+). Dá pra criar modificadores seus. Só local.

**Dados** — d4, d6, d8, d10, d12, d20, d100 com quantidade, e campo pra escrever (`1d20+5`, `3d6-1`, `2d20kh1`
= maior de dois d20, `kl` = menor). Com o Modificadores instalado dá pra marcar bônus (Destreza, Furtividade...) e
eles são somados. O resultado vai pro chat da sala como frase ("rolou 1d20+5: [14] +5 = 19 (Destreza)"), então quem não
tem o mod vê no chat normal. O histórico do painel é lido do chat. O mestre joga escondido (só ele vê) a não ser
que ligue "Mostrar meus dados". Sem sala aberta, a jogada aparece só pra você.
