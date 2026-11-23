# Tradutor de Livros

Programa de desktop que traduz livros e artigos em PDF para o português sem
desmontar o layout: figuras, tabelas, fórmulas e paginação continuam onde
estavam. É feito para quem **não é da área de computação**. A pessoa instala,
escolhe o PDF e recebe o livro traduzido, sem terminal, sem Docker e sem
configurar nada.

> **Estado:** protótipo completo no Linux (etapas 1 a 3 do [roteiro](#roteiro)).
> Ele escolhe ou recebe o PDF arrastado e confere o arquivo antes de começar.
> Traduz vários livros em fila, um de cada vez, com a ordem ajustável. Mostra o
> progresso com estimativa, pausa, cancela, espera e tenta de novo sozinho e
> continua depois de fechar ou desligar. Também corrige o sumário. **Ainda não há
> instalador**: ver [O que falta](#o-que-falta) e
> [Rodar o protótipo](#rodar-o-protótipo).

---

## Sumário

- [Rodar o protótipo](#rodar-o-protótipo)
- [Experiência de uso](#experiência-de-uso)
- [Visão geral da arquitetura](#visão-geral-da-arquitetura)
- [Componentes](#componentes)
- [Fluxo de uma tradução](#fluxo-de-uma-tradução)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Empacotamento e distribuição](#empacotamento-e-distribuição)
- [Privacidade e confiança](#privacidade-e-confiança)
- [Licença](#licença)
- [Origem](#origem)
- [Decisões de arquitetura](#decisões-de-arquitetura)
- [Roteiro](#roteiro)
- [O que falta](#o-que-falta)

---

## Rodar o protótipo

Precisa de [uv](https://docs.astral.sh/uv/). Na pasta do projeto:

```bash
uv sync                      # Python 3.13, pdf2zh-next 2.10.2 e PySide6
uv run python -m app         # abre a janela
uv run python -m app livro.pdf   # já abre com o livro escolhido
uv run --group dev pytest    # testes
```

A primeira tradução baixa o modelo de layout e as fontes (~340 MB) para
`~/.local/share/tradutor-de-livros/motor/`. Ali também fica o cache dos trechos
já traduzidos.

Para diagnosticar o motor sem a janela:

```bash
uv run python -m app.worker --entrada livro.pdf --saida /tmp/saida --paginas 1-3
```

O comando imprime uma linha JSON por evento (`etapa`, `progresso`, `concluido`, `erro`).

---

## Experiência de uso

1. A pessoa baixa o instalador da página de *Releases* (`.exe` no Windows,
   `.AppImage` no Linux) e abre como qualquer programa, **sem senha de
   administrador**. No Linux não há instalação: basta marcar o arquivo como
   executável e abrir.
2. Abre o programa e vê uma única janela:
   - botão **Escolher PDF** (ou arrastar o arquivo para a janela);
   - idioma de origem (detectado; padrão inglês) e de destino (português);
   - formato de saída: *só português* ou *original e tradução lado a lado*;
   - aviso fixo do que sai do computador (ver [Privacidade](#privacidade-e-confiança));
   - o requisito do PDF: texto selecionável (escaneado ou foto não serve).
3. Clica em **Traduzir** e acompanha três números (pronto, faltam, termina) e,
   à direita, uma página do livro em original e português lado a lado (como a
   prévia do PDFMathTranslate): uma varredura desce pela página da direita e
   troca os parágrafos pelo português dos trechos que acabaram de voltar. É
   ilustração: o português vem do livro, mas não necessariamente daquela página,
   porque o motor não traduz na ordem das páginas (por isso também não há
   "página X de Y").
4. Pode minimizar o programa. Quando termina, chega uma notificação do sistema
   e aparece o botão **Abrir livro traduzido**.
5. Se o computador desligar no meio, ao abrir de novo o programa oferece
   **Continuar de onde parou**.

Em nenhum momento aparece um terminal, e a pessoa não digita comando nenhum.

---

## Visão geral da arquitetura

```mermaid
flowchart LR
    subgraph PC["Computador da pessoa"]
        direction LR
        UI["Interface<br/>(PySide6 / Qt)"]
        ORQ["Orquestrador<br/>fila · estado · retomada"]
        WK["Processo de tradução<br/>(pdf2zh_next)"]
        POS["Pós-processamento<br/>sumário · nome do arquivo"]
        CACHE[("Cache de traduções<br/>+ estado do trabalho")]
        MOD[("Modelos de layout<br/>baixados na 1ª tradução")]
        UI <-->|sinais Qt| ORQ
        ORQ -->|subprocesso| WK
        WK -->|progresso JSON| ORQ
        WK --- MOD
        WK <--> CACHE
        ORQ --> POS
    end
    WK -->|trechos de texto| SRV["Serviço de tradução<br/>(Bing por padrão)"]
    SRV -->|texto traduzido| WK
    POS --> OUT["PDF traduzido<br/>na pasta escolhida"]
```

São três camadas dentro de um único aplicativo:

| Camada | Responsabilidade | Roda em |
|---|---|---|
| **Interface** | Janela, seleção de arquivo, progresso, notificações | Processo principal (thread da UI) |
| **Orquestrador** | Fila de livros, estado em disco, retomada, cancelamento, pós-processamento | Processo principal (thread de trabalho) |
| **Processo de tradução** | Análise de layout, extração, tradução e remontagem do PDF | **Subprocesso** Python separado |

A tradução roda em subprocesso, não numa thread, por três motivos:

- **A interface não trava.** A análise de layout ocupa CPU por minutos.
- **O cancelamento é limpo.** Basta encerrar o processo, sem depender de a
  biblioteca suportar interrupção.
- **A falha fica isolada.** Se o tradutor quebrar num PDF malformado, o
  programa mostra o erro e continua aberto.

---

## Componentes

### 1. Interface (`app/ui/`)

PySide6 (Qt 6). É do mesmo ecossistema Python do motor, então o app não junta
duas linguagens nem precisa de servidor local. Telas:

- **Principal:** à esquerda, o título, o idioma ("Inglês → Português"), o
  formato em seletor de pílula e a pasta. Embaixo fica o botão Traduzir, com a
  previsão de tempo. À direita, o "canvas" mostra uma página do livro com o
  cartão do arquivo, ou o quadro para arrastar o PDF. Dá para soltar o PDF em
  qualquer ponto da janela.
- **Progresso:** % grande, tempo restante, barra vermelha e um painel em
  estilo terminal com as 4 fases (ler → layout → traduzir → montar). No canvas,
  uma caixa de seleção azul passeia pelos parágrafos da página.
- **Em espera / pausado:** o mesmo painel com o aviso e a hora em que volta.
- **Pronto:** a mesma página, original apagada atrás e traduzida na frente,
  com os botões para abrir o PDF, a versão lado a lado ou a pasta.
- **Traduzidos:** histórico com abrir e pasta de cada livro.
- **Continuar de onde parou?** e a **primeira execução**, que explica o que é
  enviado ao serviço de tradução.

**Visual** (`ui/tema.py`, `ui/componentes.py`): fundo quase preto com brilho
vermelho, título grande em Inter bem fechado, rótulos em IBM Plex Mono,
painéis de vidro e botão principal em pílula. Segue o tema claro ou escuro do
sistema. As fontes vão embutidas em `app/recursos/fontes` (SIL OFL 1.1, licenças
ao lado), para a janela sair igual no Linux e no Windows. O ícone é desenhado
pelo próprio app (`empacotamento/gerar_icone.py` gera `icone.png`/`.ico`).

A interface só conversa com o orquestrador por sinais Qt e nunca chama o motor
diretamente.

### 2. Orquestrador (`app/core/`)

| Módulo | Faz |
|---|---|
| `fila.py` | Lista de livros a traduzir (`fila.json`). Um de cada vez, em sequência: o serviço de tradução limita requisições por IP, então dois livros juntos dividiriam o limite e parariam juntos na espera |
| `executor.py` | Anda a fila: um `Trabalho` por livro; quando um termina, falha ou é cancelado, o próximo começa sozinho. A janela fala só com ele. |
| `trabalho.py` | Lança o subprocesso, lê o progresso e decide entre entregar, esperar e tentar de novo, ou parar |
| `verificar.py` | Confere o PDF antes de começar: senha, arquivo danificado, foto sem texto, escaneado com OCR |
| `estado.py` | Grava em disco o estado de cada trabalho (arquivo, opções, etapa) para retomar depois de desligar |
| `nomes.py` | Gera o nome curto do arquivo de saída (tira autor/editora, `(for ...)` etc.) |
| `sumario.py` | Corrige o sumário traduzido (ver abaixo) |
| `config.py` | Preferências: pasta de saída, idiomas, motor |

**Retomada:** o `pdf2zh_next` mantém um cache dos trechos já traduzidos.
Retomar é rodar o mesmo trabalho de novo: o que já foi traduzido sai do cache
na hora e só o restante vai ao serviço. O orquestrador só precisa lembrar
*qual* trabalho estava em andamento.

**Falha silenciosa do motor:** quando um trecho não consegue ser traduzido
(internet caiu, Bing limitou), o BabelDOC deixa esse trecho no idioma original,
não registra nada no log e relata sucesso. Com a conexão cortada no meio de 7
páginas, saiu um PDF misturando português e inglês, com o resultado "concluído".
Por isso o worker embrulha o `translate` do motor e conta as falhas
(`worker/vigia.py`). O trecho que falha não entra no cache, então uma nova
tentativa traduz só ele. Medido: 13 falhas na primeira rodada, 0 na segunda,
que aproveitou o cache. Para o app, "terminou" significa terminou **sem
trechos faltando**.

**Correção de sumário:** o tradutor junta as linhas de sumário num parágrafo
só ("Título.4 Outro título.6 ..."). O pós-processamento (`core/sumario.py`,
chamado pelo worker) encontra as páginas de sumário nas primeiras 60 páginas,
traduz cada uma sozinha com `--short-line-split-factor 1.5` e a substitui no
PDF final. Em lote não funciona: uma página diferente muda a régua e as linhas
voltam a grudar. Uma página é sumário quando tem três ou mais linhas com
pontilhado, **ou** oito ou mais linhas terminando em número de página (40% da
página), com os números crescentes. A segunda regra existe porque a primeira,
herdada do shell, pegava só 5 das 17 páginas de sumário do *Spark: O Guia
Definitivo*: as páginas de continuação têm pontilhado só na linha do capítulo.
A etapa só roda quando o resultado vai ser entregue, e uma página avulsa com
trecho que falhou não entra no lugar da principal.

**Correções antes do tradutor** (`worker/correcoes.py`): termos de abertura com
tradução fixa ("Foreword" virava "Prefácio", repetindo o "Preface") e pedaços
de palavra criados pela análise de layout (um título cortado em "Introd" +
"uction to…", com o "Introd" desenhado sem tradução por cima do título). Um
trecho de uma palavra que não aparece inteiro em nenhum lugar do livro, mas é
começo de uma palavra que aparece, é apagado.

**Nomes próprios no sumário:** traduzida linha a linha, sem o contexto do
parágrafo, "Spark Stages" virou "Estágios de Faísca". Na tradução principal, o
worker anota para cada palavra com maiúscula se o Bing a manteve; na etapa do
sumário, se uma linha perde um nome que o Bing manteve em 90% das vezes no resto
do livro, ela é pedida de novo com o nome entre aspas, que saem depois. Uma
lista fixa de nomes foi descartada: marcava "Conclusion" e "Description" como
nome e não pegava "Spark" (o código do livro tem `spark.read` em minúscula).

### 3. Processo de tradução (`app/worker/`)

Um ponto de entrada fino sobre o `pdf2zh_next` (pacote Python do
[PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)),
com os parâmetros que já funcionam no pipeline atual:

```
--bing --lang-in en --lang-out pt
--qps 1 --pool-max-workers 1
--no-auto-extract-glossary --split-short-lines
--watermark-output-mode no_watermark
```

Também ajusta o cliente HTTP com mais folga (timeout de 120 s, conexão de
60 s), como faz hoje o `run.py`. O progresso volta ao orquestrador como linhas
JSON no `stdout`, por exemplo `{"etapa": "traduzindo", "pagina": 42, "total": 310}`.

### 4. Dados locais

Tudo fica na pasta de dados do usuário, nunca na pasta de instalação:

| SO | Local |
|---|---|
| Windows | `%LOCALAPPDATA%\TradutorDeLivros\` |
| Linux | `~/.local/share/tradutor-de-livros/` |

```
cache/        trechos já traduzidos (pdf2zh_next)
trabalhos/    estado de cada tradução em andamento (JSON)
logs/         log de cada tradução, para diagnóstico
config.json   preferências
```

Os PDFs traduzidos vão para a pasta que a pessoa escolher. O padrão é uma
pasta `Livros traduzidos` dentro de Documentos.

---

## Fluxo de uma tradução

```mermaid
sequenceDiagram
    actor P as Pessoa
    participant UI as Interface
    participant O as Orquestrador
    participant W as Subprocesso pdf2zh_next
    participant S as Serviço de tradução

    P->>UI: escolhe livro.pdf e clica Traduzir
    UI->>O: novo trabalho(livro.pdf, opções)
    O->>O: grava estado "em andamento"
    O->>W: inicia subprocesso
    loop cada página
        W->>W: analisa layout (modelo local)
        W->>S: trechos de texto
        S-->>W: texto traduzido
        W->>W: grava no cache, remonta a página
        W-->>O: progresso JSON
        O-->>UI: atualiza barra
    end
    W-->>O: PDF traduzido
    O->>O: corrige sumário, renomeia
    O->>O: grava estado "concluído"
    O-->>UI: concluído
    UI-->>P: notificação + "Abrir livro traduzido"
```

**Se der errado:**

| Situação | Comportamento |
|---|---|
| Sem internet | Confere a conexão a cada 20 s e continua sozinho quando ela volta. A pessoa vê "Sem internet. A tradução continua sozinha quando a conexão voltar" |
| Serviço limitou / muitos trechos falharam | Pausa de 30 min (como no pipeline atual), mostra a hora em que volta e retoma sozinho. Tem o botão "Tentar agora". Desiste depois de 6 tentativas |
| Poucos trechos falharam (até 3 ou 2%) | Tenta de novo em 1 min. Se a contagem parar de cair, entrega avisando quantos trechos ficaram no original |
| Bing travado sem responder | O `requests` do Bing não tinha timeout (`read timeout=None` nos logs do pipeline). O worker põe 30 s de conexão e 90 s de leitura |
| PDF com senha ou danificado | Detectado ao escolher o arquivo, com mensagem em português; o botão Traduzir fica desligado |
| PDF que é só foto | Detectado ao escolher: "Este PDF é uma foto das páginas e não tem texto para traduzir" |
| PDF escaneado **com** OCR | Detectado ao escolher (texto quase todo invisível, render mode 3). O motor roda com `--ocr-workaround`, que põe a tradução em caixas brancas sobre a página. O modo automático do motor traduz, mas deixa a tradução invisível debaixo da foto |
| Pausar, fechar o programa ou desligar | O estado fica em disco. Na próxima abertura aparece "Continuar de onde parou?" |

---

## Estrutura do repositório

```
tradutor-de-livros/
├── app/
│   ├── __main__.py          ponto de entrada
│   ├── ui/                  janelas Qt
│   ├── core/                orquestrador (fila, estado, pós-processamento)
│   └── worker/              subprocesso sobre o pdf2zh_next
├── app/recursos/            fontes (OFL), ícone, setas do seletor
├── empacotamento/
│   ├── gerar_icone.py       gera icone.png / .ico
│   ├── entrada.py           ponto de entrada do executável (janela ou motor)
│   ├── tradutor.spec        PyInstaller: monta dist/TradutorDeLivros/
│   ├── testar_executavel.py traduz e cancela com o motor empacotado (roda no CI)
│   ├── windows/             script do Inno Setup (instalador .exe)
│   └── linux/               receita do AppImage (montar_appimage.sh, AppRun, .desktop)
├── tests/
├── .github/workflows/
│   └── versoes.yml          gera o .exe do Windows e o AppImage do Linux (à mão ou numa tag v*)
├── LICENSE                  (falta) AGPL-3.0
└── README.md
```

Os itens marcados ainda não existem; ver [O que falta](#o-que-falta).

---

## Empacotamento e distribuição

O ponto central é **não exigir nada instalado na máquina da pessoa**: nem
Python, nem Docker, nem bibliotecas.

- **PyInstaller** junta o interpretador Python, o `pdf2zh_next` e o PySide6
  numa pasta (`empacotamento/tradutor.spec`) com dois executáveis: a janela e
  o `motor`, que é o mesmo programa compilado como aplicativo de console. A
  janela lança o motor no lugar do `python -m app.worker` (ver `app/motor.py`);
  ele precisa ser de console porque o progresso volta pelo stdout. Os
  **modelos e fontes do motor (~340 MB) não vão no pacote**: o BabelDOC os
  baixa na primeira tradução (a tela diz "na primeira vez baixa…").
- **Instalador por sistema:**
  - Windows: Inno Setup gera um `.exe` que instala em `%LOCALAPPDATA%`, sem
    pedir administrador, e cria o atalho no menu Iniciar;
  - Linux: AppImage, um arquivo só, executável direto
    (`empacotamento/linux/montar_appimage.sh`). É montado no Ubuntu 22.04,
    porque usa a glibc do computador e só roda onde ela é igual ou mais nova.
  - macOS: não terá versão.
- **GitHub Actions** (`.github/workflows/versoes.yml`) monta as duas versões em
  máquinas Windows e Linux do próprio GitHub. Cada uma passa por uma tradução
  de verdade e pelo cancelamento antes de sair. A cada *tag* de versão, as duas
  vão para *Releases*.
  O executável publicado sai do código público, por um processo que qualquer
  pessoa pode auditar.
- **Tamanho:** a pasta montada no Linux tem 813 MB (o ambiente de
  desenvolvimento tem 1,8 GB; o `gradio`, interface web do motor, fica de fora).
  Os maiores são OpenCV (150 MB), PySide6 (120 MB) e SciPy (70 MB), que o
  motor usa. O instalador sai comprimido.

### Por que não Docker

O pipeline atual usa a imagem `awwaawwa/pdfmathtranslate-next:2.10.2` (cerca de
3,3 GB). Para o público deste projeto, o Docker é o maior obstáculo: no
Windows ele exige WSL2, permissão de administrador e configuração. O app chama
o mesmo pacote Python diretamente, sem contêiner.

---

## O que esperar do resultado

A tradução é automática. O layout fica no lugar e o texto sai legível, mas
**pode haver erros eventuais ao longo do livro**: um termo traduzido de outro
jeito, uma linha fora do lugar, um pedaço sobreposto, um trecho que ficou em
inglês. O app corrige sozinho o sumário e os erros conhecidos acima, e avisa
quando sobram trechos sem tradução, mas não confere o livro inteiro. A tela
final diz isso; para estudo sério, compare com o original (a versão lado a lado
serve para isso).

## Privacidade e confiança

O programa precisa ser transparente sobre o que faz, porque é instalado por
gente que não tem como auditar código.

- **O que sai do computador:** só os trechos de texto do PDF, enviados ao
  serviço de tradução escolhido (Bing por padrão). Imagens, o arquivo inteiro,
  nome do arquivo e dados da pessoa não saem. Isso aparece na primeira
  execução e fica visível na tela principal.
- **Sem conta, sem cadastro, sem telemetria.**
- **Sem privilégio de administrador** em nenhuma etapa.
- **Código aberto** e instaladores gerados pelo CI público.
- **Aviso do Windows (SmartScreen):** um `.exe` sem assinatura digital mostra
  "O Windows protegeu o computador" na primeira execução. O README de download
  explica, com captura de tela, o caminho *Mais informações → Executar assim
  mesmo*. Um certificado de assinatura de código fica para uma versão futura.
- **Uso pessoal:** o programa traduz o arquivo que a pessoa já tem, para uso
  próprio. Ele não distribui livros nem traduções.

### Serviço de tradução

| Motor | Custo | Observação |
|---|---|---|
| Bing (padrão) | Grátis | Endpoint não oficial; limita requisições por IP. Cada pessoa usa a própria conexão, então o limite não se acumula entre usuários |
| Google | Grátis | Alternativa quando o Bing estiver limitado |
| API com chave própria (DeepL, OpenAI, Claude etc.) | Pago, por conta da pessoa | Opção avançada nas preferências, para quem já tem chave |

---

## Licença

**AGPL-3.0.** O `pdf2zh_next` 2.10.2 é distribuído sob AGPL-3.0 e vai embutido
no instalador, então este projeto adota a mesma licença.

---

## Origem

O projeto nasceu de um pipeline pessoal em linha de comando que traduz livros
técnicos com o PDFMathTranslate-next dentro do Docker. A tabela mostra o que
cada peça do pipeline vira no app:

| Hoje (pipeline em shell) | No aplicativo |
|---|---|
| `traduzir.sh`: fila da pasta "faltam traduzir", travas, espera após falha | `core/fila.py` + `core/trabalho.py` |
| Contêiner Docker `pdfmathtranslate-next:2.10.2` | `pdf2zh_next` embutido via PyInstaller |
| `run.py`: ajuste de timeout e conexões do `httpx` | `worker/`, mesmo ajuste |
| `corrigir-sumario.sh`: `pdfinfo`/`pdftotext` + nova tradução do sumário | `core/sumario.py`, em Python (sem depender do Poppler instalado) |
| `nomes.txt` + `sed` para o nome curto | `core/nomes.py` |
| `avisar-telegram.sh` | Notificação nativa do sistema |
| Volume `pdf2zh-cache` | Pasta `cache/` nos dados do usuário |
| Saídas `(PT)` e `(PT e original)` | Opção de formato na tela principal |

---

## Decisões de arquitetura

| Decisão | Escolha | Alternativas descartadas |
|---|---|---|
| Formato | App de desktop | Site com upload (custo de servidor, API paga, risco de distribuir obra protegida); bot do Telegram |
| Interface | PySide6 | Electron/Tauri (segunda linguagem e um processo Python à parte); Gradio no navegador (parece página web, não programa) |
| Motor | `pdf2zh_next` como biblioteca | Docker (pesado e exige administrador); reescrever a tradução (perde a preservação de layout) |
| Execução da tradução | Subprocesso | Thread (trava a UI no trabalho pesado, cancelamento difícil) |
| Distribuição | Releases do GitHub via Actions | Lojas de aplicativos (custo e revisão) para a primeira versão |

---

## Roteiro

1. ~~**Protótipo no Linux:** janela, escolher PDF, progresso, abrir resultado.~~ Feito.
2. ~~**Retomada e erros:** estado em disco, cancelamento, mensagens em português.~~ Feito.
3. ~~**Pós-processamento:** sumário e nome curto portados do shell para Python.~~ Feito.
   - ~~**Fila de vários livros:** um de cada vez, com ordem ajustável e previsão de quando tudo termina.~~ Feito.
4. **Instalador do Windows** no GitHub Actions, testado numa máquina limpa.
5. **AppImage do Linux** no mesmo workflow do Windows. Não haverá versão para macOS.
6. **Artigos por DOI:** colar o DOI e baixar a versão de acesso aberto
   (OpenAlex / Europe PMC) antes de traduzir.

---

## O que falta

Lista de trabalho, na ordem em que deve ser feita. O que está em
**Decidir** espera uma escolha antes de virar código.

### Antes do instalador: fechar o protótipo

- [ ] **Teste com livros de verdade na tela do autor** (KDE, Wayland). Até
  aqui, a fila, a reordenação, a previsão de tempo, o ícone da bandeja e o
  "Segundo plano" só foram testados sem janela visível (`offscreen`).
- [ ] **"Escolher livro" que às vezes não abre.** Hipótese: o portal do desktop
  (ao abrir, o Qt avisa `Could not register app ID` no portal). Os erros da
  janela agora vão para `logs/erros.log`; falta reproduzir.

### Etapa 4: instalador do Windows

**Código para o Windows** (feito; o que só o Windows mostra é conferido pelo
`testar_executavel.py` no CI):

- [x] **Modo motor no executável.** Empacotado não existe `python`; a janela
  lança o executável `motor` com `--motor` (`app/motor.py`,
  `empacotamento/entrada.py`). O filho que o motor cria com `multiprocessing`
  é o `motor.exe` relançado, e recebe os remendos do vigia antes do
  `freeze_support()`.
- [x] **Pasta do motor no Windows.** O `Path.home()` lá lê `USERPROFILE`; o app
  aponta `HOME` e `USERPROFILE` do motor para a pasta de dados.
- [x] **Cancelar a árvore de processos.** No Windows o worker se põe num *Job
  Object* com `KILL_ON_JOB_CLOSE`: quando o app o encerra, os filhos morrem
  junto (o equivalente do `setsid` do Linux).
- [x] **UTF-8:** `PYTHONUTF8=1` e `PYTHONIOENCODING=utf-8` no motor. O teste do
  executável usa pasta com espaço e acento.

**Empacotamento:**

- [x] `empacotamento/tradutor.spec`, modo **pasta** (`onedir`). O `onefile`
  descompacta tudo a cada abertura e é o formato que os antivírus mais marcam.
- [x] **Peso:** 813 MB no Linux, sem `gradio` e sem os módulos do Qt que o app
  não usa. Medir a pasta e o instalador no Windows.
- [x] Executável funcionando **no Linux**: traduz, cancela sem deixar processo
  e baixa os modelos na primeira vez. O que apareceu: o tradutor do Bing fica
  em `pdf2zh_next.translator.translator_impl`, pasta sem `__init__.py`, que o
  `collect_submodules` do PyInstaller não enxerga.
- [x] **Modelos baixados na primeira tradução**, não embutidos (decisão de
  2026-11-18: instalador menor, e o BabelDOC já faz o download sozinho).
- [x] `empacotamento/windows/tradutor.iss`: instala em
  `%LOCALAPPDATA%\Programs` sem administrador, atalho no menu Iniciar (e na
  área de trabalho, opcional) e desinstalador que pergunta se apaga os dados.
- [x] `.github/workflows/versoes.yml` (job `windows`): testes, PyInstaller, teste do
  executável, Inno Setup; o instalador sai como artefato, e numa *tag* `v*`
  vai para *Releases*.
- [x] **Workflow rodando no Windows do GitHub** (2026-11-18): instalador de
  **194 MB**, ~8 min por execução. No `windows-2022`, o teste do executável
  traduziu 1 página em 84 s (com o download dos modelos), com 0 falhas, e o
  cancelamento deixou 0 processos. Foram 4 execuções até passar: caminhos no
  teste da fila; recado da segunda cópia perdido (agora ela espera um "ok");
  DLL do `hyperscan` em `hyperscan.libs/`, que o PyInstaller não levava.

**Teste num Windows limpo** (PC ou máquina virtual com o Windows 11 de
avaliação da Microsoft):

- [ ] instalar sem senha de administrador e abrir pelo menu Iniciar;
- [ ] traduzir um livro do começo ao fim, com a primeira execução baixando os
  modelos (se essa for a decisão);
- [ ] pausar, cancelar (conferir no Gerenciador de Tarefas que não sobrou
  processo), fechar no meio e retomar;
- [ ] fila com dois livros, ícone da bandeja e notificação;
- [ ] desinstalar e conferir o que ficou.

**Aviso do Windows (SmartScreen):**

- [ ] Primeira versão **sem assinatura**, com o passo a passo
  *Mais informações → Executar assim mesmo* (com captura de tela) na página de
  download.
- [ ] Depois de o repositório ficar público, pedir assinatura gratuita ao
  [SignPath](https://signpath.org/) (para código aberto). Alternativa paga:
  Azure Trusted Signing (cerca de US$ 10/mês).

### Para abrir o repositório

- [ ] Arquivo `LICENSE` com o texto da AGPL-3.0 (o `pyproject.toml` já declara a
  licença, mas o arquivo não existe).
- [ ] Rever caminhos pessoais e dados do autor no README e no histórico.
- [ ] Página de download com tamanho, requisitos e o aviso do SmartScreen.

### Etapa 5: AppImage (Linux)

Não haverá versão para macOS (decisão de 2026-11-23).

- [x] Receita em `empacotamento/linux/` (`montar_appimage.sh`, `AppRun`,
  `.desktop`) e job `linux` no `versoes.yml`, montado no Ubuntu 22.04.
- [x] A pasta do AppImage testada no Linux do autor (2026-11-23): traduziu
  1 página em 50 s com 0 falhas, e o cancelamento deixou 0 processos.
- [x] Os programas que o app abre (leitor de PDF, `xdg-user-dir`) não herdam
  mais o `LD_LIBRARY_PATH` que o PyInstaller põe para a pasta `_internal`.
- [x] Primeira execução do job `linux` no GitHub (2026-11-23): AppImage de
  **270 MB**; o motor de dentro dele traduziu com 0 falhas, o cancelamento
  deixou 0 processos e a janela abriu e ficou aberta.
- [ ] Abrir o `.AppImage` com dois cliques no KDE e numa distribuição comum
  (Ubuntu ou Mint), já que o público não usa Arch.

### Etapa 6: artigos por DOI

- [ ] Colar o DOI, achar a versão de acesso aberto (OpenAlex / Europe PMC),
  baixar e mandar para a fila.

### Depois, se fizer falta

- [ ] Escolher o serviço de tradução na janela. O motor já aceita
  `--motor google`, mas a janela não oferece; a tabela de
  [Serviço de tradução](#serviço-de-tradução) também cita API com chave
  própria, que não existe.
- [ ] A previsão de quando a fila termina não conta as esperas do limite do
  Bing, e fica otimista enquanto roda um livro retomado (o cache acelera o
  ritmo medido).
- [ ] Sumário corrigido custa uma rodada do motor por página (~30–40 s cada);
  17 páginas somam ~10 min.

