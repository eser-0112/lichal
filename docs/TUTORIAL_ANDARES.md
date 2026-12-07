# Tutorial: casas e prédios com vários andares

Este tutorial mostra como montar um prédio de dois (ou mais) andares no Lichal e como separar os andares na hora de editar e de jogar. Tem um exemplo pronto: `examples/casa_dois_andares.json` (abra em **Mapa > Abrir .json**). O script `examples/gerar_casa_dois_andares.py` mostra como a casa foi montada por código; dá pra copiar e mudar tamanhos pra gerar outras.

## A ideia em uma frase

Cada andar é um conjunto de objetos numa altura (o campo **Altura da base**, `elev`). O que separa os andares é a **laje**, uma peça do tipo **Andar (laje)**: o token anda em cima dela, e o botão **Camadas > Andares** esconde tudo o que está da laje pra cima.

## Passo a passo

1. **Térreo.** Em **Mapa**, escolha *Parede* e use a ferramenta **Área** (ícone de retângulo tracejado) pra marcar o contorno. Deixe um vão pra porta (peça *Porta*) e vãos pras janelas.
   - Janela = duas paredes baixas na mesma célula: uma de 0 a 0,9 (peitoril) e outra de 1,9 até o teto. O vão no meio é a janela.
   - Altura da parede do térreo: 2,8 (campo **Altura** do cartão do objeto).
2. **Laje.** Escolha *Andar (laje)* e cubra com ela todo o chão do andar de cima, **na altura do topo das paredes do térreo** (2,8). Deixe sem laje as células onde vai a escada (o vão).
   - Use *Andar (laje)*, não *Chão*: só a laje aguenta o peso do token. O *Chão* comum não sobe.
3. **Andar de cima.** Construa as paredes do segundo andar com **Altura da base** igual à altura da laje mais a espessura dela (ex.: 3,0). Isso pode ser digitado direto no campo *Base* do cartão. Paredes empilhadas se encaixam: o teto se ajusta ao topo da pilha.
4. **Escada.** Peça *Escada*, tamanho 2 de largura por 5 de comprimento e altura igual à do andar de cima (3,0). Ela sobe para o lado +z. Deixe espaço livre no pé da escada e no patamar de cima. Cada degrau tem cerca de 0,6 de altura, que o token vence sem problema.
   - Coloque um guarda-corpo (parede baixa, altura 1,0, na base do andar de cima) em volta do vão da escada.
5. **Teto.** Peça *Teto* na altura do topo das paredes de cima. O teto só aparece quando você olha por baixo dele.
6. **Móveis e luz.** Caixas e *Luz* com **Altura da base** do andar em que ficam. Qualquer objeto também pode emitir luz (campo *Emite luz* do cartão).

## Separando os andares na hora de editar

Abra a gaveta **Camadas** (barra inferior). Em **ANDARES (ver até)**:

- **Todos**: mostra o prédio inteiro.
- **Térreo**: esconde a laje e tudo o que está acima dela. Você vê (e clica) o térreo de cima, como numa planta.
- **Andar 1, 2…**: a mesma coisa pros andares de cima, conforme as lajes que existirem.

Os botões aparecem sozinhos conforme você cria lajes em alturas diferentes. Cada jogador também tem esse controle na gaveta **Jogador**, e o que ele escolhe vale só pra tela dele (não muda o que os outros veem).

Também em **Camadas** você pode **esconder ou travar por tipo** (Paredes e portas, Chão, Tetos…). Travar *Paredes e portas* é útil pra não arrastar uma parede sem querer enquanto posiciona móveis.

## Movendo tokens entre andares

- Com **Todos** selecionado, o clique atinge o que você enxerga: o andar de cima, de cima pra baixo.
- Pra mandar um token pro térreo, escolha **Térreo** nos andares e clique no cômodo.
- Pra subir, o token anda pela escada (clique no patamar de cima ou no meio da escada) ou o mestre usa **Térreo/Andar 1** e clica no andar desejado; o token vai pra altura clicada.
- Clicar numa parede leva o token pra célula livre em frente a ela; clicar no topo da parede diz que a célula está ocupada.
- Portas fechadas bloqueiam: abra com o clique.

## Problemas comuns

- **O token não sobe pro andar de cima.** Confira se o piso de cima é *Andar (laje)* e não *Chão*, e se a escada termina na altura da laje.
- **Parede de cima flutua ou afunda.** A **Altura da base** do andar de cima tem que ser igual ao topo da laje (altura da laje + espessura).
- **Não consigo clicar no térreo.** Selecione **Térreo** em ANDARES; o andar de cima cobre o térreo.
- **A escada não deixa espaço.** Dê pelo menos uma célula livre no pé e uma no patamar; no exemplo, a escada tem 2x5 com espaço dos dois lados.

## Medidas do exemplo

| Parte | Valor |
| --- | --- |
| Tamanho da casa | 16 x 12 células |
| Altura do térreo | 2,8 |
| Laje | 0,2 de espessura, topo em 3,0 |
| Altura do andar de cima | 2,8 (base 3,0, topo 5,8) |
| Escada | 2 x 5 células, sobe 3,0 |
