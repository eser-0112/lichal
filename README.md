# Tifão V2 — VTT 2.5D (sem engine)

Mesa virtual de RPG em Python: OpenGL (moderngl) + GLFW + numpy + Pillow. Mapa em 3D/2.5D com clima e
luz, e um tabuleiro 2D visto de cima só com os minis. Interface com painéis nas bordas, no estilo Owlbear.

Esta é a **V2**. A próxima versão grande vem quando a parte gráfica for melhorada.

## Rodar (fish)

Com uv, sem mexer em pip nem venv:

    uv run --with moderngl --with glfw --with numpy --with pillow --with pypdfium2 main.py

Ou com venv:

    python -m venv .venv
    source .venv/bin/activate.fish
    pip install -r requirements.txt
    python main.py

Pacote pro Windows (gera o `Tifão.exe` numa pasta; rode dentro da pasta do projeto):

    uv run --with ziglang python tools/build_windows.py ~/tifao-win

Detalhes na seção "Pacote para Windows" mais abaixo.

## Tela inicial e salas

Ao abrir o programa aparece a tela inicial, com a taverna girando ao fundo:

- **Criar uma sala nova:** nome + modelo (sala vazia, taverna de exemplo ou **mapa de testes**)
- **Abrir uma sala existente:** lista das salas salvas (setas, Enter abre). Tem a caixa "Abrir pra LAN", ainda desligada
- **Entrar na sala de outro mestre:** campos de IP e código de 4 caracteres. Já dá pra digitar, ainda não conecta

Cada sala é uma pasta em `rooms/` (`scene.json` + `room.json`). Salva sozinha a cada minuto (se mudou), ao sair pelo
botão **Menu** (canto de cima à esquerda) e ao fechar a janela. **F5** salva na hora, **F9** volta ao último salvo
(o Ctrl+Z desfaz o F9).

O **mapa de testes** tem seis cantos, cada um com uma placa: portas (fechada, aberta, de lado), luzes e sombras,
plantas e objetos, tokens com camadas e link, texto e links (web e pasta), tamanhos diferentes. Dá pra apagar e
recriar a sala quando bagunçar.

## Seus próprios personagens

Painel da esquerda, aba **Meus**, botão **+ Personagem** (ou solte imagens na janela):

- **Nome**
- **Frente** (obrigatória): o personagem visto de frente
- **Costas** (opcional): visto por trás; sem ela usa a frente
- **Mini 2D** (opcional): visto de cima, pro tabuleiro 2D; sem ele usa a frente

Imagens PNG (ou webp/jpg) com fundo transparente ficam melhores. Ao soltar várias imagens de uma vez, elas
preenchem frente, costas e mini nessa ordem. O personagem fica salvo em `tokens/characters.json`; depois é só
clicar nele e no tabuleiro, ou arrastar do painel pro mapa.

## Frente e costas

Todo token tem uma direção. No mapa 3D, se a câmera vê o token pela frente aparece a imagem de frente, se vê
por trás aparece a de costas. Ao mover, o token vira pra direção do movimento. Manualmente: **R** gira 45°
(Shift+R no outro sentido), **F** vira 180°. No tabuleiro 2D a bolinha branca na borda do mini mostra pra
onde ele olha; o mini em si não gira.

## Camadas

Com um token selecionado, o painel da direita lista as camadas dele (formas do personagem: normal,
transformado, de máscara...). Cada camada tem a sua frente, costas e mini.

- caixinha: mostra/esconde a camada (várias visíveis ficam empilhadas)
- clique no nome: mostra só aquela camada (troca instantânea)
- **Q / E**: camada anterior / próxima
- **x**: apaga a camada; **+ Nova camada**: mesma janela de criação

## Vistas

**Tab** (ou os botões no topo) alterna: Mapa 3D, Dividido, Tabuleiro 2D. É a mesma cena nas duas: mover um
token em uma vista move na outra. No 2D: botão direito ou do meio arrasta, scroll dá zoom.

## Controles

- clique esquerdo: usa a ferramenta atual (V selecionar, T token, B construir, X apagar)
- selecionar: clique num token ou objeto; clique de novo, Esc ou clique curto com o direito desmarca; com um
  token selecionado, clique numa célula pra mover (parede/caixa selecionam o objeto)
- **girar o token com o mouse**: arraste o token selecionado, ele olha pra onde o cursor aponta (Shift = de
  45° em 45°). R / Shift+R / F continuam funcionando
- construir/apagar: segure e arraste pra pintar várias células
- Ctrl+clique num token ou objeto abre o link dele
- 3D: botão direito + arrastar gira, do meio ou WASD move, scroll dá zoom
- 1 a 9: clima; [ e ]: hora; Espaço: tempo automático
- Delete: remove o selecionado; F5 / F9: salvar a sala / voltar ao último salvo (F9 dá pra desfazer)

## Desfazer e refazer

**Ctrl+Z** desfaz, **Ctrl+Y** (ou Ctrl+Shift+Z) refaz; também tem os botões Desfazer/Refazer no painel da
esquerda. Vale pra colocar, mover, apagar, girar, camadas, tamanho, cor, texto, link, carregar cena... (100 passos).
Mexer num slider ou arrastar o token é um passo só. Hora do dia, clima e camadas visíveis do mapa não entram.

## Mapa: caixas, paredes, portas, chão, plantas, luzes e texto

Ferramenta **Construir** (B) e aba **Mapa** na esquerda escolhem o tipo. Clique ou arraste pra pintar.

- **Caixa** (caixa de madeira em 3D) **/ Bloco** (cubo liso que aceita cor, giro e cor do topo) **/ Parede / Chão**: sólidos (menos o chão). Selecione e use os sliders (largura, altura, profundidade),
  as setas do teclado (largura/profundidade) e PgUp/PgDn (altura). Passam de 1 célula: cobrem várias e bloqueiam todas
- **Porta**: acompanha a parede automaticamente. **O** abre/fecha; fechada bloqueia token e luz, aberta deixa passar.
  **R** troca o lado do vão
- **Planta**: decoração (tamanho e cor)
- **Luz**: tocha com sombra de verdade (paredes, caixas e portas fechadas bloqueiam). Alcance e cor no cartão;
  **O** liga/desliga. Até 8 luzes por vez (as mais perto da câmera). Aparecem mais à noite (hora no slider)
- **Texto**: clique, digite, Enter. Flutua no 3D e aparece no tabuleiro 2D. "Editar texto" no cartão
- **Camadas do mapa** (painel direito): esconde/mostra chão, paredes e portas, objetos, plantas, luzes e textos

## Modo Jogar x Modo Editar (tecla M)

O botão no canto de cima (ou **M**) alterna. No **Jogar** o mapa fica travado: paredes, caixas e afins não
se selecionam, somem Construir/Apagar, a aba Mapa, as camadas do mapa e o cartão de objeto. Dá pra selecionar e
mover tokens e clicar numa porta pra abrir/fechar. No **Editar** aparece tudo isso, mais:

- **Mover**: arraste um objeto (encaixa na grade; não entra em cima de sólidos)
- **Selecionar vários**: arraste um retângulo no chão, Shift+clique soma/tira, Ctrl+A pega tudo. Mover, girar, duplicar,
  apagar, copiar e trocar a cor valem pro grupo
- **Copiar/colar**: Ctrl+C, depois Ctrl+V. A cópia acompanha o cursor (verde cabe, vermelho não); cada clique cola, Esc termina
- **Girar 90°**: **R** (parede 5x1 vira 1x5; grupos giram juntos). Não gira se bater em algo
- **Números**: no cartão tem caixinhas L/A/P (largura, altura, profundidade) e X/Z (posição em células); clique, digite, Enter
- **Porta dupla**: duas folhas, cada uma metade do vão (aba Mapa ou botão "Dupla" no cartão da porta). "Lado A / Lado B / Os dois"
  escolhe pra onde abre (os dois = cada folha pro seu lado). Tem uma no mapa de testes
- Tudo isso entra no Ctrl+Z

## Importar mapas e tamanho dos tokens

Na aba **Mapa** (modo Editar): **Importar mapa (imagem)** abre o seletor do sistema (ou solte a imagem na janela
com a aba Mapa aberta). A imagem é copiada pra `rooms/<sala>/maps/` (a sala fica autossuficiente; acima de 4096 px
é reduzida) e vira o chão no meio da vista. O programa tenta **achar a grade desenhada na imagem** sozinho; se
errar, ajuste **Px/célula** (slider ou número) até a grade vermelha do VTT, que aparece por cima enquanto o mapa
está selecionado, bater com a do desenho. L/P mudam o tamanho em células mantendo a proporção. Tem teste com
`tests/data/masmorra.png`. **Abrir .json / Salvar .json** importam e exportam a cena inteira (Ctrl+Z desfaz a
importação). Clicar num mapa (ou chão) seleciona; arrastar numa área assim faz retângulo de seleção, e arrastar
um mapa já selecionado move ele. Camada "Chão" esconde/mostra os mapas.

**Tamanho do token**: selecione e use os sliders Largura, Altura e Tamanho (proporcional), ou PgUp/PgDn;
"Tamanho normal" volta ao 1x. É só visual: o token continua ocupando 1 célula.

## Câmera livre, visão limpa e imagens

- **C**: câmera livre (W/S/A/D voam, E sobe, Q desce, botão direito olha, Shift acelera, roda aproxima). C de novo volta pra órbita.
- **F1**: esconde/mostra os painéis (visão limpa; o mapa ocupa a janela toda).
- Tamanho do token: **Largura/Altura/Tamanho 3D** e **Tamanho no 2D** são independentes.
- Imagens: png, jpg, webp, bmp, **gif e webp animados** (tokens animados). Arquivo corrompido, cortado ou grande demais é
  recusado com aviso. Fotos de celular giram pelo EXIF; PNG de 16 bits e paleta com transparência funcionam.

## Relevo, escadas, rampas e tetos

Na aba **Mapa** (ferramenta Construir): **Relevo** (plataforma de altura ajustável; pinte várias células pra montar colinas),
**Escada** (degraus de 0,25), **Rampa** (inclinação suave) e **Teto**. Tokens sobem e descem no terreno, inclusive com a
animação do movimento. Nada disso bloqueia o movimento; paredes e caixas continuam bloqueando.
- Todo objeto tem **Altura da base**: caixas, paredes, plantas, luzes etc. colocados em cima de relevo já nascem apoiados e
  ficam apoiados quando você os move. Escada/rampa giram com R ou Girar 90 (a seta no 2D mostra pra onde sobe).
- **Teto**: a "Altura do teto" é ajustável; no 3D só aparece quando a câmera está abaixo dele (de cima você vê o interior) e
  pode ser escondido na camada "Tetos". No 2D só o mestre editando enxerga, como sombra translúcida.
- O clique do mouse no 3D acerta o topo do relevo (não o chão atrás dele).

### Prédios com andares

- **Andar (laje)**: é o teto do andar de baixo e o piso do de cima: sempre visível, dá pra pisar em cima. A "Altura do andar"
  (base) é ajustável (padrão 2,4; precisa ser maior que a parede do térreo). Deixe espessura de 0,15.
- Paredes, caixas, portas, plantas e luzes colocados em cima da laje já nascem apoiados nela (altura base automática) e
  **não colidem** com as do andar de baixo: um prédio de dois andares pode ter paredes nas mesmas células.
- Escada/rampa ligam os andares: faça a **Altura** dela igual ao topo da laje (altura do andar + espessura). Cada token
  sabe em que andar está; sobe/desce sozinho até 1,25 de altura por célula (escadas), mas não "atravessa" a laje.
- O mestre arrastando/clicando o topo da laje no 3D leva o token direto pra lá (o clique escolhe o andar). Jogadores só
  chegam a outro andar por escada/rampa.
- Painel direito **Andares (ver até)**: "Todos", "Térreo", "Andar 1"... corta o prédio (some tudo acima, inclusive tokens e
  luzes) pra ver o interior. Os jogadores veem o mesmo corte.


## Vídeos (.webm) e GIFs nos tokens

GIF e WebP animado funcionam direto. **.webm/.mp4/.mov/.mkv**: o programa converte em animação (até 10 s, 12 quadros/s,
384 px) guardando em `media/`. **Precisa do ffmpeg** (Linux: `sudo pacman -S ffmpeg`; Windows: coloque `ffmpeg.exe` ao lado
do `Tifão.exe`). WebM com transparência (VP8/VP9 com alfa) mantém o fundo transparente. Funciona em personagens, camadas,
tokens de jogador e no chat.

## Cores, pincel, balde e área

- **Roda de cores:** anel de matiz + triângulo de saturação/brilho + campo hex (`#RRGGBB` ou `#RGB`). Aparece no painel esquerdo com o Pincel/Balde e na janela "Cor livre..." do objeto selecionado. Clique no campo hex e digite; Enter confirma.
- **Pincel (P):** clique ou arraste sobre os objetos pra pintá-los com a cor escolhida.
- **Balde (G):** pinta o objeto e todos os vizinhos do mesmo tipo, andar e cor.
- **Área (K):** arraste um retângulo no tabuleiro (2D ou 3D) e aperte **Enter**: constrói o tipo escolhido na aba Mapa em todas as células de uma vez (um só Ctrl+Z; até 40000 células).
- **Camadas travadas:** a caixinha "trava" ao lado de cada camada do mapa deixa ela visível mas impossível de selecionar ou apagar.
- **Zoom:** 3D e 2D afastam até o mapa inteiro caber (mapas grandes) e aproximam bem de perto.
- **Alinhar vistas:** "2D vai pro 3D" e "3D vai pro 2D" (no topo) levam uma vista pro ponto da outra.
- **FPS:** F3 (ou o botão "Mostrar FPS") mostra o FPS; a escolha fica salva em `settings.json`.
- **Qualidade das imagens:** cada imagem é reduzida pra no máximo 2000 px de lado (e gravada sem perda quando é desenho chapado). Pra mudar, edite `max_image_side` no `settings.json` (256 a 4096). Quanto maior, mais nítido e mais memória de vídeo: uma imagem de 2000 px gasta uns 21 MB. F3 mostra o total das imagens carregadas.
- **Avisos das ações:** F4 (ou o botão "Avisos das ações na tela" na aba Ambiente) liga e desliga as mensagens curtas da barra de baixo ("Célula ocupada", "Tipo pego"...). Fica salvo em `settings.json`; a dica da ferramenta continua aparecendo.
- **Uma janela só:** abrir o Tifão de novo traz a janela que já está aberta pra frente em vez de abrir outra. Pra abrir duas de propósito (mestre e jogador no mesmo PC), use `python main.py --multi` (ou `TIFAO_MULTI=1`).

## Personagem em arquivo (.json)

Em **Meus**: *Importar* / *Exportar*; no cartão do token: *Exportar personagem* (leva o nome, as camadas e os tamanhos 3D/2D). O arquivo carrega as imagens dentro, então não quebra ao mover a pasta nem ao atualizar o Tifão. O jogador conectado também importa (e "Usar o último" repete o último arquivo). Imagens importadas ficam em `tokens/importados/`.

## Mapas grandes (cidades)

Pensado pra mapas com dezenas de milhares de objetos: o tabuleiro 2D só desenha o que cabe na janela (índice em baldes), a geometria 3D é montada em bloco com numpy (editar um objeto numa cidade de 15 mil peças fica ~40% mais rápido e o 2D ~4x mais), a grade de sombras das luzes acompanha a câmera em vez de ficar presa na origem, o chão 3D vai bem mais longe e o desfazer guarda menos passos quando o mapa é enorme (cada passo copia o mapa). Pra construir muita coisa de uma vez use a ferramenta **Área** (K).

## Chat

Em sala aberta pra jogadores, **Enter** abre o chat (Enter envia, Esc fecha). O botão **Imagem** (ou arrastar um arquivo
enquanto o chat está aberto) manda imagem ou GIF animado. Mensagens do mestre aparecem em dourado e ninguém consegue se
passar por ele; quem entra depois vê as últimas 30 mensagens. Limites: 300 caracteres, uma mensagem a cada 0,4 s, uma imagem
a cada 3 s.

## Jogar em rede (mestre + 4 a 8 jogadores)

**Mestre:** na tela inicial, "Abrir uma sala existente", marque **Abrir pra jogadores**, escolha a sala e abra. Aparece o
**código de 4 caracteres** (sem 0/O/1/I) e o IP; o painel "Sala online" no canto do tabuleiro mostra os dois e a lista de
jogadores. Porta TCP **47800** (se estiver ocupada usa a próxima): libere no firewall se precisar. Jogando à distância
use uma **VPN** (Tailscale, ZeroTier, Radmin) e passe o IP da VPN; na mesma rede Wi-Fi vale o IP local.

Qual VPN usar (testado pelo Eser):
- mesmo sistema operacional dos dois lados: use uma VPN nativa do sistema — Windows com Windows: **Radmin VPN**; Linux com Linux: **Haguichi**;
- sistemas diferentes (Windows com Linux): use **ZeroTier**.
- O ZeroTier no Windows já deu timeout (adaptador travado, par não encontrado); o Radmin VPN conectou de primeira.

**Jogador:** "Entrar na sala de outro mestre", digite IP (pode ser `ip:porta`), código e seu nome. Linux, Windows e macOS
se entendem. O código errado 5 vezes bloqueia aquele IP por 1 minuto.

**O que cada um pode:**
- Mestre: tudo (editar o mapa, clima, hora, criar/apagar tokens, Ctrl+Z). A sala é salva no computador dele.
- Jogador: ver o 3D e o 2D, selecionar qualquer token e **clicar numa célula pra pedir o movimento** (o mestre valida:
  parede e célula ocupada recusam), **girar tokens** (arrastar o token selecionado, R ou os botões Girar) e **trazer o
  próprio token** ("+ Meu token": escolhe frente/costas/mini, clica numa célula; até 4 por jogador, o mestre pode apagar).
  Não mexe em mapa, clima, hora nem apaga nada. Travar o movimento também trava o giro.
- Tamanho: a **largura** do token é a pegada no 2D (quantas casas ocupa); a **altura** só muda o 3D.
- **Travar movimento**: botão "Travar todos" e, por jogador, "Livre/Travado" (e "x" remove o jogador).
- **Ocultar (tecla H ou botão Ocultar)**: token ou objeto some pros jogadores; o mestre vê esmaecido/arroxeado. O servidor
  **nunca envia** o que está oculto (nem o nome), então não dá pra espiar mexendo no programa.
- As imagens dos tokens e mapas que o jogador não tem são baixadas do mestre na hora (só as que a cena pública usa).

Tudo está em `vtt/net.py` (sockets) e `vtt/session.py` (regras do mestre e do jogador), com testes em `tests/test_net.py`.

## Duplicar, links e camadas do token

- **Ctrl+D** (ou o botão Duplicar) copia o token ou objeto selecionado pra célula livre mais perto
- **Link** no cartão do selecionado: http(s), arquivo ou pasta (dá pra colar com Ctrl+V ou soltar um arquivo na janela).
  Ctrl+clique abre. Uma bolinha azul marca quem tem link. Só abre endereço web e arquivos que existem, nada de comando
- Camadas do token: setas **^** e **v** na linha de cada camada mudam a ordem (a de cima desenha por cima)

## Clima

1 Limpo, 2 Chuva, 3 Trovoada (chuva de lado com relâmpagos), 4 Neve, 5 Neblina, 6 Tempestade de areia,
7 Cinzas (flocos e brasas), 8 Vagalumes (só de noite), 9 Aurora (só de noite).

## Pacote para Windows (Tifão.exe)

`uv run --with ziglang python tools/build_windows.py ~/tifao-win` (fish, dentro da pasta do projeto; sem uv:
`pip install ziglang` e `python3 tools/build_windows.py ~/tifao-win`) monta o pacote a partir de qualquer sistema:
baixa o Python 3.12 para Windows (confere o SHA256), instala as rodas win64 de moderngl, glfw, numpy, pillow e
pypdfium2 (usado pelo mod Fichas), compila o lançador `tools/launcher.c` com o Zig e zipa tudo. Quem recebe descompacta e abre `Tifão.exe`,
sem instalar nada. Erros ficam em `tifao.log`. Caminhos absolutos do Linux salvos em salas não existem no Windows:
use imagens dentro de `tokens/`.

## Estrutura

    vtt/scene.py        tokens, camadas, objetos do mapa (caixa, parede, porta...), JSON (sem GL)
    vtt/links.py        valida e abre links com segurança
    vtt/rooms.py        salas salvas em rooms/ e modelos (vazia, taverna, mapa de testes)
    vtt/start.py        tela inicial (nova, abrir, entrar)
    vtt/characters.py   biblioteca de personagens (tokens/characters.json)
    vtt/images.py       cache de texturas (alfa pré-multiplicado)
    vtt/camera.py       câmera orbital 3D e picking por raio
    vtt/renderer.py     mundo 3D: chão, caixas, tokens, chuva, neve, neblina
    vtt/board2d.py      tabuleiro 2D visto de cima + câmera 2D
    vtt/environment.py  ciclo dia/noite e efeitos do clima
    vtt/ui.py           UI 2D (retângulos, texto, miniaturas, campo de texto)
    vtt/panels.py       painéis, vistas e janela "novo personagem"
    vtt/filedialog.py   seletor de arquivo do sistema (kdialog, zenity ou tkinter)
    main.py             janela, input, ferramentas, loop
    tools/              build_windows.py e launcher.c (Tifão.exe, compilado com Zig)
    fonts/              DejaVu Sans (vai junto, pra interface igual em qualquer sistema)
    tests/              lógica, modelo, UI e render offscreen

## Próximos passos

1. Névoa de guerra / linha de visão por luz (reaproveita a grade de ocupação) e importar `.dd2vtt`.
2. Shadow map de verdade.
3. Importar modelos glTF e editor de props.
4. Servidor WebSocket: o tabuleiro 2D vira a tela dos jogadores (outra janela/máquina) e o mestre fica com o 3D.

## Modelos 3D, mapas do Dungeondraft e vídeos

**Modelos 3D (STL, OBJ, PLY, GLB).** Aba Mapa → "Importar modelo 3D", ou solte o arquivo na janela (modo edição).
O modelo é convertido numa thread pro formato interno `.lmesh` (pasta `models/` da sala) e cai no meio da vista,
cabendo numa célula. No cartão do objeto: Tamanho (em células), Giro, Girar 90, Deitar/Em pé (pra modelos que
vieram de lado) e altura da base. Cor vem do material (.mtl / baseColorFactor / textura GLB amostrada por vértice)
ou das cores por vértice; sem cor fica cinza. Sem animação. STL/PLY são lidos com Z pra cima, OBJ/GLB com Y pra cima.
Limite: 24 MB e 150 mil triângulos (acima disso, simplifique no Blender com Decimate). GLB com compressão Draco/Meshopt
não é suportado. .blend e FBX não são lidos: exporte pra GLB. Jogadores recebem o modelo pela rede como as imagens.

**.dd2vtt (Dungeondraft).** Aba Mapa → "Importar .dd2vtt", ou solte o arquivo. A imagem entra no chão a partir da
célula (0, 0) com a grade certa; as paredes (linhas) viram células de parede, as portais viram portas e as luzes
viram luzes. Ctrl+Z desfaz tudo de uma vez.

**Vídeos.** A conversão (ffmpeg) agora roda numa thread, com barra de progresso e botão Cancelar no topo da tela.

**Geometria em blocos.** O 3D fixo é dividido em blocos de 16x16 células: editar refaz só os blocos que mudaram, e
blocos além do alcance da câmera nem são desenhados.


**Casas com andares.** Cada andar pode ser um modelo separado (térreo, andar, telhado): empilhe pela altura (Subir/Descer) e ligue **Colisão** em cada um. A colisão é por altura: a parede do térreo só bloqueia quem está no térreo, a do andar de cima só quem está lá em cima. Só conta como parede o que tem 75 cm ou mais de altura; degraus, peitoris baixos e laterais de escada não bloqueiam.

Botão **Andares/escadas** (cartão do modelo): liga o chão que vem do desenho do modelo. O token sobe em pisos, lajes e escadas do próprio modelo (degraus de até 1 m por casa) e, embaixo de uma laje, não pula pro andar de cima; só sobe por escada. Pra esconder telhado e andares de cima, use o corte por altura.

## Terreno, paredes unidas e medidas

**Relevo = terreno (tecla N, botão "Relevo").** Pincel que modela o chão como num programa 3D: Elevar e Baixar (morros e valas,
até -8 e +16 células de altura), Nivelar (leva tudo pra uma altura alvo, com borda suave: planaltos; Shift+clique pega a altura
do ponto como alvo), Suavizar (alisa). Dá pra mudar tamanho do pincel, força e cor do terreno. Tokens e objetos em cima
sobem e descem junto; tokens andam no terreno e o clique do mouse acerta a superfície. Ctrl+Z desfaz a pincelada inteira.
No 2D o terreno aparece em tons (mais claro = mais alto, azulado = depressão). O terreno é salvo na sala e vai pros jogadores.
O objeto "Relevo" antigo continua funcionando nas salas já feitas, mas saiu da lista de construção.

**Paredes e caixas vizinhas se fundem** numa peça só (3D e 2D) quando têm mesmo tipo, cor, altura e andar: sem emendas.

**Medidas livres.** Largura, altura e profundidade (e espessura de portas/tetos) por slider ou número, até 40 células.

**Selecionar escadas, rampas e outros objetos sem parede com um token selecionado:** clique seleciona o objeto; Alt+clique
leva o token até lá (antes o clique movia o token e o objeto nunca era selecionado).

**Ferramentas reorganizadas** em grupos: SELEÇÃO (Selecionar, Token) e CONSTRUÇÃO (Construir, Apagar, Relevo, Área, Pincel, Balde).
Atalhos: V T B X N K P G.

## Imagens (PNG) com terreno, e o novo visual

**Mapas de imagem agora acompanham o terreno.** Antes o terreno cobria a imagem (ela sumia no 3D e no 2D onde havia relevo).
Agora a imagem é esticada sobre morros e valas no 3D, e no 2D o terreno aparece como uma película translúcida por cima dela.

**Visual no estilo Owlbear:** painéis flutuantes de cantos arredondados, botões e sliders arredondados, e as ferramentas viram
tiles com ícone (Cursor, Token, Construir, Apagar, Relevo, Área, Pincel, Balde).

## Rolagem dos painéis e desempenho do relevo

- Roda do mouse sobre o painel esquerdo ou direito rola o conteúdo (ferramentas de construção, cartão de seleção, importar mapa etc.).
- Relevo em áreas grandes: máscara/chunks do terreno só reconstroem as partes alteradas, o terreno não entra mais na assinatura da cena nem em cada pacote de rede (vai num quadro "terrain" separado, enviado ao soltar o pincel).

## Online: jogador, links, F11 e alturas

- O jogador vê "Meus tokens" no painel esquerdo (clique seleciona) e, se o token tem mais de uma forma (camada), troca pelo painel ou com Q/E. Ao entrar com um personagem importado (.json), todas as formas (até 6) vão junto. Só vale para tokens que o próprio jogador colocou.
- Objeto com link (http/https): o jogador clica uma vez (mostra o endereço) e de novo em até 6 s para abrir. Ctrl+clique abre direto.
- F11 alterna tela cheia.
- Limites maiores: altura de construções até 200 (campo numérico), base/andar até 200, tokens até 60x; Shift+PgUp/PgDn muda o tamanho 5x mais rápido.

## Etapa 2: seleção múltipla, caído, caminhada, teto, fontes, GIFs

- **Vários tokens:** Shift+clique soma/tira tokens; arrastar um retângulo no chão pega os tokens dentro dele. Clicar numa célula leva o grupo todo (mantendo as posições relativas, a âncora é o primeiro). Ocultar, Deitar, Tempo pra andar e Apagar valem para o grupo.
- **Tempo pra andar:** slider no cartão do token (0 = deslize rápido padrão; até 10 s no slider). O token leva exatamente esse tempo pra chegar na célula, em linha reta, também pra quem joga online.
- **Token caído:** no cadastro do personagem/camada há um campo "Caído" (opcional; sem ele deita a imagem da frente). Botão "Deitar (caído)" no cartão (o jogador também tem, nos tokens dele). Em 3D fica deitado no chão apontando pra onde encara; no 2D fica esmaecido. Entra no .json de personagem exportado.
- **Teto:** o teto agora vai no topo da pilha de paredes (uma sobre a outra) da célula e das vizinhas; sem parede alta por perto, mantém a altura padrão.
- **Fonte do texto:** 8 fontes embutidas na pasta `fonts/` (aparecem iguais no Windows e online), escolhidas na janela do texto ou pelo botão "Fonte" no cartão. No tabuleiro 2D os nomes continuam na fonte padrão.
- **GIFs/animações:** GIF, WebP e APNG animados importados como mapa/objeto continuam animando (o arquivo é copiado como está). Em tokens já funcionava.

## Rodada 3 (parte 1)

- **Relevo no 2D:** botão "Relevo no 2D" no painel direito liga/desliga a coloração do terreno no tabuleiro (só na sua tela; fica salvo em settings.json).
- **Números digitáveis:** além de L/A/P, agora dá pra digitar a base (altura do chão), o tamanho e o giro dos modelos, o alcance das luzes, e no token largura, altura, tamanho 2D e segundos de caminhada.
- **Grupo:** com várias peças selecionadas, o cartão tem L/A/P e Base (valor igual pra todas) e "%" (escala proporcional, 150 = 1,5x). As setas e PgUp/PgDn também redimensionam o grupo. Se o resultado bater numa peça de fora do grupo, nada muda.

## Rodada 3 (parte 2)
- **Unir em peça única**: selecione várias paredes/caixas e use o botão no cartão do grupo; elas viram o mínimo de retângulos.
- **Pastas**: nas abas Peões e Meus há barra de pastas (+ Pasta, mover com ">"). A aba **3D** é a biblioteca de objetos (importar modelo, guardar o selecionado, colocar no mapa).
- **Luz em objetos**: qualquer objeto (menos luz, texto e imagem) tem o controle "Emite luz" (alcance, cor, tremular, acender/apagar). Não segue tokens.

## Rodada 3 (parte 3)
- **Giro livre 0–360°** em caixas, paredes, pisos, andares e tetos: slider "Giro (0-360)" e campo numérico no cartão; com várias peças selecionadas, o campo "Giro" aplica o mesmo ângulo a todas (cada uma gira em torno do próprio centro). A colisão usa as células que a peça girada realmente cobre; se o giro bater em algo, volta. Peças giradas não se fundem em "Unir". No 2D a peça girada ainda aparece como retângulo reto (o 3D mostra certo).
- **Texturas** em caixas, paredes, pisos, andares, tetos, relevo, escadas e portas: botão "Textura" passa por Nenhuma, 8 embutidas (tijolo, pedra, madeira, ladrilho, reboco, terra, metal, grama) e as importadas; "Importar textura..." reduz qualquer imagem a 256x256 e guarda em `textures/`. A cor da peça ainda tinge a textura. As importadas viajam pra os jogadores como os mapas. Limite: 24 texturas diferentes na mesma cena.

## Clique do mouse com paredes
O clique no 3D agora respeita o que você vê: o que está escondido atrás de uma parede/caixa não é clicável (antes o raio atravessava as paredes e o token ia parar na laje do andar de cima). Clicar na lateral de uma parede leva o token pra célula livre em frente a ela; no topo, mostra "Célula ocupada". Pra mexer no térreo de uma casa de dois andares, use ANDARES > Térreo no painel do Mapa.

## Interface nova (barra de ferramentas + barra inferior)
- **Barra de ferramentas** no canto direito, só ícones (o nome aparece ao passar o mouse): Cursor, Token, Construir, Apagar, Relevo, Área, Pincel, Balde, Desfazer e Refazer.
- **Barra inferior**: Peões, Meus, Mapa, 3D, Camadas e Ambiente. Cada botão abre uma gaveta que sobe da barra; clique de novo pra fechar. **Camadas** tem as camadas do mapa, os andares e as camadas do token. **Ambiente** tem clima, hora, FPS e relevo no 2D.
- As opções de **Pincel/Balde/Relevo** aparecem num cartão pequeno ao lado da barra de ferramentas.
- O cartão do objeto/token selecionado flutua no canto esquerdo.
- Jogador: barra inferior com Jogador (meus tokens, formas) e Clima.

## Tutorial de andares
Veja `docs/TUTORIAL_ANDARES.md` e o exemplo `examples/casa_dois_andares.json`. E o exemplo `examples/porao_boteco.json` (boteco no térreo e, escondido 2,4 m abaixo do chão, o porão, ligado por escada; o botão Porão em Andares tira a tampa; gerado por `examples/gerar_porao_boteco.py`).

## Andares pro jogador
O jogador também escolhe o andar que quer ver (gaveta Jogador > ANDARES). Vale só na tela dele; não muda o que o mestre e os outros veem.

## Requisitos
- **Mínimo:** Windows 10/Linux 64 bits, 2 núcleos, 4 GB de RAM (o Tifão usa uns 200–400 MB), placa de vídeo com OpenGL 3.3 (Intel HD 4000 / UHD 600 em diante) e driver atualizado. Rede: porta TCP 47800 liberada (ou uma VPN: Radmin/Haguichi/ZeroTier).
- **Confortável:** 4 núcleos, 8 GB, Intel Iris Xe/UHD 620+ ou GPU dedicada. Cenas grandes com muitas luzes ficam mais pesadas na GPU integrada; F3 mostra o FPS.
- Rodando do código-fonte: Python 3.11+ com `moderngl`, `glfw`, `numpy` e `pillow` (`requirements.txt`). O pacote do Windows (`tools/build_windows.py`) não precisa de Python instalado.


## Régua, ping, desenho, condições e auras (valem no 2D e no 3D)

Na barra de ferramentas da direita (e no teclado) tem **Régua e ping (U)** e **Desenhar (L)**; jogadores usam os dois também.

- **Régua:** arraste pra medir (gruda no centro das casas; segure Alt pra medir livre). Mostra casas, pés e metros (1 casa = 5 pés = 1 m). A regra da diagonal é a do D&D (5-10-5) ou linha reta, escolhida no painel. Os outros veem a sua régua enquanto você mede.
- **Ping:** clique sem arrastar com a régua ativa. Aparece um pulso com o seu nome pra todo mundo. Os cursores dos jogadores aparecem em cor própria com o nome.
- **Desenhar:** caneta, linha, seta, retângulo e círculo, com 8 cores e 3 espessuras. Os desenhos ficam no mapa, são salvos com ele e sincronizam na rede. Cada um apaga os seus ("Apagar meu último"); o mestre pode "Limpar todos" e desfazer com Ctrl+Z.
- **Condições:** no cartão do token há 12 ícones (cego, enfeitiçado, amedrontado, agarrado, paralisado, envenenado, contido, atordoado, inconsciente, concentrando, sangrando, abençoado). Aparecem em cima do token no 2D e no 3D; o jogador liga e desliga nos tokens que ele mesmo colocou.
- **Aura:** raio em casas e cor no cartão do token; anel no chão no 3D e no tabuleiro no 2D.

**Anexos.** Selecione um token, clique em "Anexar a outro token" e depois no token que vai carregá-lo: ele encolhe pela metade e anda junto (não bloqueia a casa). Arrastar o token colado, ou "Soltar" no card dele ou do token que carrega, desfaz. Apagar quem carrega solta os caronas. Vale no 2D e no 3D.

**Construção mais fácil.** Com a ferramenta Construir (B) o tabuleiro mostra o que vai ser colocado: verde se cabe, vermelho se a célula está ocupada. **R** gira o que vai ser colocado (Shift+R gira pro outro lado) e **I** pega o tipo do objeto sob o mouse. Na ferramenta Área (K): arraste um retângulo fino pra fazer uma parede reta, ligue "Só o contorno (sala)" pra fazer uma sala oca, **Enter** constrói e **Delete** apaga tudo que está na área (um único Ctrl+Z desfaz).

**Jogador e tokens simples.** Na aba Jogador, "Tokens simples (sem imagem)" põe os mesmos tokens coloridos do mapa novo (Guerreiro, Maga, Ladino...). Escolha o token e clique numa célula. Valem no limite de tokens do jogador e ele pode mexer e apagar o que colocou.

**Links.** Ctrl+clique abre o link do token ou objeto sob o mouse, com qualquer ferramenta, no mestre e no jogador (o botão "Abrir link" do cartão também).

## Mods

Pasta `mods/` + botão **Mods** na barra de baixo. Explicação, segurança e como criar um mod em `docs/MODS.md`.
Os mods Fichas, Dados, Modificadores, Casa, Pistas, Painel do Mestre, Criador de Tokens e Gerador de Mapas (pacote Skullking) vêm num zip cada: extraia na pasta do programa pra ficar `mods/<nome>/mod.json`.

## Janela, ser vivo e cor em modelos 3D

- Aba Mapa: peça **Janela** (parede com vão no meio; bloqueia como parede).
- Modelos 3D têm dois botões de importar: **cenário** e **ser vivo**. Ao importar (ou colocar da biblioteca) um ser vivo, o programa abre sozinho a janela do token dele (nome e imagens); ao confirmar, o token entra no centro do modelo e acompanha o modelo: anda, gira e muda de tamanho junto, no 2D e no 3D. O ser vivo vai pra pasta "Seres vivos" da biblioteca. Apagar o token só solta o vínculo; pôr outro token em cima do modelo liga de novo.
- A cor pintada num modelo 3D agora tinge o modelo (num modelo branco aparece a cor escolhida).

- **Arquivo de personagem com 3D**: o `.json` de personagem pode levar também o modelo 3D (chave `modelo3d`, embutido). Ao importar (Meus > Importar; dá pra marcar vários arquivos de uma vez), o personagem entra em Meus com todas as camadas 2D e o modelo vai pra biblioteca de objetos, na pasta "Seres vivos". Ao colocar esse ser vivo no mapa, o token entra sozinho (não pergunta nada). `charfile.export_character(..., model={"path": ..., "mscale": ..., "yaw": ..., "flip": ...})` gera o arquivo.

### Como criar um personagem .json (2D + 3D) sozinho

Na pasta do programa (fish):

    uv run --with pillow --with numpy python tools/criar_personagem.py "Quibungo" --imagens de_lado.webp costas.webp frente.webp --modelo quibungo.obj --escala 4 -o Quibungo.json

`--imagens` vira uma camada por imagem (nomes com `--camadas "De lado" "Costas" "De frente"`), `--modelo` é opcional (STL, OBJ, PLY ou GLB, até 150 mil triângulos; cores por vértice vão junto), `--escala` é a largura do modelo em células, `--giro` e `--deitar` ajustam a posição inicial. Depois é só importar em Meus > Importar. Modelo pesado demais dá erro com o motivo; reduza os triângulos num programa de modelagem (Blender: Decimate) e tente de novo.

## Ajustes de giro e 2D

- No tabuleiro 2D, caixas, paredes, chãos, lajes e tetos girados aparecem girados (e o contorno de seleção acompanha).
- Textos do mapa no 2D usam a mesma fonte escolhida no 3D.
- Peça de lados inteiros girada em 90/270 graus (ex.: parede 4x1 virando 1x4) cai exatamente nas casinhas da grade.
- "Girar" (R) num grupo gira as posições em 90 graus e soma 90 ao giro das peças que já estavam em ângulo livre.
- O campo "Giro de cada peça" de um grupo define o ângulo de cada peça no lugar dela (não gira o grupo em volta do centro: as posições são sempre em casinhas inteiras).
- Inclinação em x/z continua não existindo.

## Espelho (mod)
Mod `espelho`: coloca um espelho como peça do mapa (moldura em cima e embaixo, vidro claro no meio), de 1 a 6 casas, 0,8 a 3 m de altura, ao longo de X ou Z, com a base a uma altura do chão (0 = no chão; mais alto = pendurado). Molduras: ouro, madeira, prata e ébano. É decorativo: não reflete a cena, então não pesa no FPS. Ctrl+Z desfaz o espelho inteiro.

## Câmeras (mod)
Mod `cameras`: enquadre a vista (3D e 2D), "Salvar vista atual" e ela vira uma câmera com nome; "Ver" volta ao enquadramento, "Atualizar" regrava, "Voltar à vista de antes" desfaz o salto. É só a vista de quem usa (mestre ou jogador), não viaja pela rede.

## Montaria (agora no núcleo)
No cartão do token (mestre): **Montar em...** e clique no veículo/montaria: o token senta num lugar livre (grade de 2 colunas que cresce com o tamanho do veículo), mantém o tamanho e anda junto quando o veículo se move; no 3D fica um pouco mais alto, sentado. **Descer** solta; **Selecionar veículo** (no passageiro) e **Selecionar** (por passageiro, no veículo) ajudam quando há aglomeração; **Descer/soltar todos** esvazia o veículo. "Anexar (encolhe)" continua como antes. O lugar (`seat`) viaja pela rede.

## Importar em lote
Com o modo de construção aberto, solte no Tifão uma **pasta** (pack de monstros, por exemplo) ou vários `.json` de personagem de uma vez: todos entram na lista Personagens. Arquivos inválidos são ignorados e listados no terminal.

## Erros de conexão
A mensagem diz se é falta de rota (VPN desligada), tempo esgotado (firewall do mestre) ou sala fechada nessa porta.

## Prefabs e repetição (aba Prefabs, modo Editar)
- **Salvar seleção como prefab**: selecione peças e guarde com um nome. Fica em `prefabs/prefabs.json` e vale em qualquer mapa. Clique no prefab pra colar (a prévia acompanha o cursor; **R gira 90°** antes de clicar; vários cliques colam várias vezes; Esc termina). "x" apaga.
- **Repetir a seleção**: escolha quantas cópias e a distância (ou o raio) e clique **Linha X**, **Linha Z** ou **Círculo**. O que não couber é pulado; um Ctrl+Z desfaz tudo.
- Com a área de transferência (Ctrl+C / Ctrl+V), **R** também gira a cópia antes de colar.

## Espalhar objetos
Aba 3D: ligue **Espalhar arrastando**, escolha um objeto da biblioteca, ajuste Raio e Qtd e arraste no mapa. Cada passo põe objetos aleatórios em volta do cursor, com giro (de 45 em 45°) e tamanho (±20%) variados; até 400 por arrastada, um Ctrl+Z desfaz tudo. Não vale pra "seres vivos".

## Luz sem tocha
No cartão de uma luz: **Mostrar tocha: sim/não**. Em "não", a luz ilumina o mapa sem nenhum objeto visível. No modo de construção o mestre vê um pontinho azul pra achar e editar; os jogadores não veem nada além da luz.

## Sala completa
Ferramenta Área: marque uma área de pelo menos 3x3 e clique **Sala completa**: parede no contorno, piso dentro e teto em cima, tudo de uma vez (um Ctrl+Z desfaz). Depois é só pôr uma porta e uma janela.

## Luzes só à noite
Aba Ambiente: **Luzes só à noite (18h–6h)**. Com isso ligado, todas as luzes e objetos que brilham só acendem à noite, seguindo a hora do mapa (use "Tempo auto" pra o dia passar sozinho). É uma opção do mapa e vale pra todos na sala. As luzes que você apagou à mão continuam apagadas.

## Parede em diagonal
Ferramenta Área: o botão **Forma** alterna retângulo / diagonal \ / diagonal /. Nas diagonais, o canto a canto da área marcada vira uma linha de células ligadas pelos lados (sem furos), que serve pra parede, piso ou qualquer tipo.

## Desempenho em mapas grandes
- **Resolução do 3D** (aba Ambiente): 100% / 75% / 50%. Desenha o 3D com menos pixels e estica na tela. Em placas fracas (Intel UHD) é o maior ganho de FPS; a interface e o 2D continuam nítidos. Fica salvo.
- A assinatura do mapa (usada pra saber se a geometria mudou) agora só é recalculada quando algo muda, em vez de varrer todas as peças a cada quadro.
- **Qualidade das luzes** (aba Ambiente): alta (8 luzes, alcance total), média (4 luzes, alcance até 14) ou baixa (2 luzes, até 10). Cada luz custa uma busca de sombra por pixel, então luzes de alcance grande são o que mais pesa. Não muda o mapa, só o desenho na sua máquina.
- **Remover peças repetidas** (modo Editar, aba Ambiente): apaga peças idênticas na mesma posição (sobra uma de cada). Ctrl+Z desfaz.
- **2D mais leve**: o chão, o relevo e as lajes do tabuleiro 2D ficam guardados em blocos de 32x32 células na placa de vídeo e só são refeitos onde algo muda (antes eram refeitos todo quadro, o que pesava em mapas com milhares de lajes, como o castelo). A lista de objetos visíveis também fica guardada enquanto a vista e o mapa não mudam.

## Licença

Tifão é distribuído sob a **GNU AGPL-3.0** (arquivo `LICENSE`). Em resumo: você pode usar, estudar e modificar à vontade, mas se alterar o código e distribuir, ou deixar outras pessoas usarem sua versão modificada pela rede, precisa disponibilizar o código-fonte dessas alterações sob a mesma licença. Os mods seguem a mesma regra, a menos que o autor indique outra licença no próprio `mod.json`.

### Sem Internet
Se o seu computador estiver sem rede ao entrar numa sala, a mensagem de erro agora diz "Sem conexão com a Internet" (em vez de culpar o firewall ou o mestre). Salas na mesma rede local (192.168.x.x, 10.0.x.x) e no próprio computador continuam funcionando offline.

### Contorno (paredes e pisos por pontos)
Na ferramenta Área, o botão **Contorno** deixa você clicar vários pontos em vez de arrastar um retângulo: o Tifão liga os pontos em ordem com o tipo escolhido (parede, cerca, porta...) e fecha o último no primeiro. **Piso dentro** e **Teto em cima** preenchem o interior da forma (qualquer formato, não só retângulo). Enter constrói, Backspace volta um ponto, Esc cancela. Tudo é desfeito com um único Ctrl+Z.

**Caminho (estrada, rio, trilha):** dentro do Contorno, o botão **Caminho** troca a forma fechada por uma linha aberta: você clica os pontos por onde ela passa e o Tifão faz chão, na cor escolhida, com a largura que você definir (botões − e +, de 1 a 15 casas, pontas arredondadas). Pinte de azul pra rio, marrom pra trilha, cinza pra rua. Enter constrói, num único Ctrl+Z.

### Gatilhos (alavanca, botão, porta secreta, armadilha)
Selecione qualquer objeto (uma caixa, um modelo 3D de alavanca...) e use **Ligar a...** no cartão do objeto; depois clique na célula que ele vai controlar (ela fica marcada em rosa). No modo Jogar, quem clicar no gatilho (o mestre ou qualquer jogador) aciona: **porta** abre/fecha, **luz** acende/apaga, e **qualquer outra coisa** aparece/some pros jogadores. Pra uma porta secreta, deixe a parede escondida (H) e ligue a alavanca nela; pra uma armadilha, esconda o buraco/relevo e ligue um botão. O jogador só vê que dá pra clicar, nunca o alvo. **Soltar ligação** desfaz.

### Cor do topo
Selecione caixa, parede, chão, laje, teto ou relevo e use **Topo na cor escolhida**: só a face de cima ganha essa cor (grama sobre terra, neve sobre pedra, telhado vermelho numa parede...). **Tirar cor do topo** desfaz. Peças com cor de topo não se unem com as vizinhas ("Unir em peça única") e a cor de topo só aparece no 3D por enquanto.

### Mover com o teclado
Com um objeto (ou vários) selecionado: **Alt + setas** (ou **Ctrl + setas**, se o seu sistema usar o Alt pra outra coisa) move 1 casa, **Alt/Ctrl + PgUp/PgDn** sobe/desce 0,25 (Shift multiplica por 5). As setas acompanham a câmera: "seta pra cima" empurra pra frente de quem olha, não pro norte do mapa. Sem Alt/Ctrl, as setas continuam redimensionando. Com um token selecionado, Alt/Ctrl + setas também anda o token (ou o grupo) uma casa na direção da câmera (Shift: 5 casas, parando onde bater). O cartão do objeto e do token também têm os botões **Mover: esquerda/direita/frente/trás** e **Subir/Descer**, que fazem a mesma coisa sem teclado.

### Câmera ao vivo
No mod **Câmeras**, o botão **Ao vivo** de cada câmera salva abre uma janelinha no canto do 3D mostrando o que aquela câmera vê, sem mexer na sua vista (~10 quadros por segundo, pra não pesar). Dá pra vigiar um cantinho do mapa enquanto trabalha em outro. **Fechar** na janelinha encerra. Precisa do Tifão com o núcleo novo; no antigo o botão só avisa.

### Distância de desenho
Na aba Ambiente, **Distância de desenho** (sem limite / longe 120 / média 70 / curta 40 casas) para de desenhar blocos e terreno muito longe da câmera. Em mapas enormes (castelo com milhares de peças) aumenta bastante o FPS; o limite nunca é menor que o zoom atual, então o que está perto nunca some. Fica salvo.

### Lua de sangue (Hexatombe)
Em **Ambiente → Clima**, **Lua de sangue** (tecla 0) tinge o céu de vermelho escuro, avermelha a luz e o ambiente e põe uma lua enorme pulsando no horizonte, pra cena da Hexatombe de Ordem Paranormal. A intensidade controla o quanto o mundo escurece e avermelha. Vai pela rede como qualquer outro clima: os jogadores veem a mesma coisa.

### Taverna do Javali (cena de exemplo)
A taverna de exemplo foi refeita: salão de 17x12 casas com balcão em L, prateleiras, barris, lareira de pedra, cinco mesas compridas com bancos, tapete da porta ao salão, candelabros sem tocha, janelas, porta dos fundos, caixotes e uma árvore lá fora. Ela aparece no fundo da tela inicial e em "Cena de exemplo".


## Exportar todos

Em Meus, o botão **Exportar todos (.json)** salva todos os personagens (e os tokens da mesa) de uma vez em `personagens_exportados/`, respeitando as pastas da biblioteca, cada um com as imagens dentro do arquivo.


## Modelos 3D: largura/altura, colisão, sentar, selecionar vários

- **Largura / Altura / Profundidade:** o cartão do modelo 3D tem três barras (e os campos Larg/Alt) que esticam só aquele lado. O **Tamanho** continua mexendo em tudo junto. Dá pra ajustar a proporção de uma casa, por exemplo.
- **Colisão:** o botão **Colisão: ligada/desligada** faz as paredes do modelo bloquearem os tokens (cada célula que tem parede entre 0,25 e 1,3 m de altura). O chão e o vão da porta ficam livres, então o jogador entra pela porta e explora o interior. Casa com andares: use um modelo por andar, e a colisão vale pro que está em cada altura.
- **Sentar:** selecione o token, clique em **Montar em...** e depois num modelo 3D (cadeira, banco, trono). O token vai pro meio dele, na altura do assento. Mover o token levanta ele.
- **Selecionar vários objetos:** Shift + arrastar desenha um retângulo que adiciona à seleção, mesmo começando em cima de um objeto grande (uma casa, por exemplo). Shift + clique soma ou tira um.
- **Seletor de arquivos:** lembra a última pasta de cada tipo (imagens, modelos, `.json`), então ao fazer vários tokens você não refaz o caminho. Fica nas configurações (`last_dirs`).
