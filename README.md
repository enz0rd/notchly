<p align="center"><img src="src/notchly.svg" width="96" alt="Notchly"></p>

# Notchly

**Assistente de voz local para Linux, com um notch animado no topo da tela.**
Você dá um nome para a IA e a chama em voz alta. Ela escuta até você terminar de
falar, pensa com um modelo local do [Ollama](https://ollama.com) e responde falando.
Também abre aplicativos, pesquisa na internet e faz tarefas no computador.

*Local voice assistant for Linux with an animated top-of-screen notch. Custom wake
name, multilingual, runs on your own machine with Ollama, Whisper and Supertonic/Piper TTS.*

## Recursos

- **Nome e frase de ativação personalizados**: "Ei Sofia", "Hey Atlas", "Hey Jarvis"…
- **Responde só depois que você termina de falar** (detecção de voz com Silero VAD).
- **Interrompe a resposta por voz**: chame a frase de ativação novamente para fazer outro pedido.
- **Notch animado** estilo iPhone, com waveform da sua voz e da resposta.
- **Ícone na bandeja**: pausar a escuta, trocar nome e idioma a qualquer momento, sair.
- **Seis idiomas, misturados à vontade**: português, inglês, espanhol, francês, alemão e italiano.
  Você pode falar com a IA em qualquer um deles (o Whisper reconhece o idioma) e pedir "fala em
  alemão" ou "volta pro português": ela continua no idioma pedido, e a voz Supertonic troca de
  sotaque frase a frase, lendo números e datas no idioma certo. Reconhecer o idioma custa cerca de
  1 s a mais por pedido na CPU; para desligar, use `"listen_any_language": false` no `config.json`.
- **Ações por voz**: abrir/fechar apps, pesquisar na web, abrir sites e pastas, volume,
  controle de mídia, captura de tela, bloquear a tela e comandos no terminal
  (com confirmação por voz ou por um botão na tela).
- **Painel abaixo do notch**: quando faz sentido, o assistente mostra o resultado na tela, logo abaixo
  do notch:
  - o uso do sistema em gráficos (CPU, memória, swap, GPU, discos e os processos que mais usam);
  - os resultados da pesquisa em cards com a foto da página (clique para abrir no seu navegador);
  - os textos que ele escreve para você (e-mails, mensagens, resumos), com botão de copiar;
  - os comandos que vai executar, com botões **Aprovar** e **Recusar**: um clique responde na hora,
    sem esperar ele terminar de falar;
  - painéis montados pela própria IA para o que você pedir (comparativos, preços, agendas, passo a
    passo, previsão do tempo…): ela combina blocos livremente — textos, números em destaque, medidores,
    gráficos de linha/área/barras, tabelas, listas, etapas, etiquetas, avisos, citações, código, imagens,
    links e botões de abrir/copiar.

  O painel tem o mesmo visual do notch (fundo preto, borda e brilho na cor do estado atual, que muda
  suavemente entre ouvindo, pensando e falando), abre com animação de mola, os blocos entram em
  sequência e gráficos e barras se preenchem animados. Os textos aparecem no idioma escolhido.
  O conteúdo vindo da IA é validado: só links http(s), imagens baixadas pelo Notchly de endereços
  públicos e nenhum botão capaz de executar comandos.
  O painel some sozinho depois de 2 minutos (fica parado enquanto o mouse está em cima) ou com Esc.
- **Modo automático (desligado por padrão)**: comandos de leitura (`ls`, `df`, `git status`…) e
  escritas que só criam ou acrescentam arquivos na sua pasta pessoal (fora de pastas ocultas) rodam
  sem perguntar, assim como gravar os arquivos e projetos que você pedir. Continuam pedindo
  confirmação: `sudo`, `rm`, sobrescrever arquivos com comandos, qualquer coisa fora da pasta pessoal
  e comandos que ele não reconhece. Liga pelo menu da bandeja (confirmando no painel) ou nas
  configurações.
- **Leve quando parado**: o modelo do Ollama sai da memória e da VRAM 2 minutos depois do último uso
  (`"ollama_keep_alive"` no `config.json`; `"-1"` mantém sempre carregado). Ele volta a carregar
  assim que você diz a palavra de ativação, enquanto você ainda fala. A voz sai da memória depois de
  5 minutos calada, e a área de trabalho da IA (com o navegador) fecha 1 minuto depois do pedido.
- **Pesquisa em etapas**: encontra páginas, canais e vídeos antes de abrir o resultado exato.
- **Lê as páginas sozinha**: para preços, especificações e artigos, a IA baixa a página e lê o texto,
  as tabelas e os produtos publicados pela loja (dados estruturados schema.org), sem abrir nada na sua
  tela e sem capturas de tela (menos de 1 s por página). Só lê sites públicos e se identifica como
  Notchly; quando o site exige JavaScript ou recusa leitores automáticos, ela abre a página na área de
  trabalho dela e lê o texto pelo DevTools do navegador (Chrome, Chromium, Brave e similares).
- **Buscador à sua escolha**: por padrão usa o DuckDuckGo, que às vezes pede verificação humana (a IA
  não tenta contornar). Para buscas mais estáveis, informe nas opções do instalador o endereço de uma
  instância [SearXNG](https://docs.searxng.org/) com `format=json` habilitado ou uma chave gratuita da
  [API do Brave Search](https://api-dashboard.search.brave.com/); o DuckDuckGo fica de reserva.
- **Voz natural** com o [Supertonic 3](https://huggingface.co/Supertone/supertonic-3): um único modelo local
  (~380 MB, 10 vozes) para os seis idiomas, rodando na CPU. A resposta do Ollama chega em
  streaming e é falada frase a frase enquanto o modelo ainda escreve, como num modo de conversa.
  Números, valores, porcentagens, graus, horas e datas são lidos por extenso em cada idioma.
  As vozes Piper continuam disponíveis como opção mais leve.
  Os pesos do Supertonic (licença OpenRAIL-M) são baixados pelo instalador, não vêm na AppImage.
- **Criação e edição de código**: grava arquivos no projeto, pergunta a pasta e confirma as alterações;
  quando solicitado, abre o projeto em um editor instalado.
- **Área de trabalho própria da IA**: para tarefas dentro de apps e sites (navegar, pesquisar, preencher
  formulários), a IA abre uma janela "Notchly — área de trabalho da IA" com mouse, teclado e cursor
  só dela. Seu mouse e seu teclado nunca são usados, então você continua trabalhando (por exemplo, com a
  janela em outro monitor). Ela vê a tela por capturas e aponta com o modelo de visão do Ollama; o
  navegador de lá usa um perfil separado, sem as suas contas. Teclas como Alt+F4 e Ctrl+Q pedem
  confirmação por voz, e chamar a frase de ativação cancela a tarefa.
- **Trabalha até terminar**: lê e grava arquivos de texto e planilhas CSV (gravar pede confirmação),
  segue com as ações até concluir o pedido e, se parar no limite de passos, diz o que falta
  ("continua" retoma de onde parou). O comando em execução aparece embaixo do notch.
- **Atualização automática**: verifica as releases do GitHub a cada 6 horas. A AppImage nova é
  baixada, conferida pelo SHA-256 publicado na release e trocada; o assistente reinicia sozinho
  quando estiver livre. Nos pacotes .deb/.rpm a instalação pede a senha pelo diálogo do sistema.
  Pode ser desligada nas opções do instalador.
- **Instalador no seu idioma**: a interface da configuração muda junto com o idioma escolhido para a IA.
- **Claude Code como cérebro (experimental, desligado por padrão)**: em vez do Ollama, o Notchly pode
  usar o [Claude Code](https://code.claude.com/docs) que você instalou, com a sua conta Claude. Veja
  [abaixo](#claude-code-experimental).
- **Processamento local**: reconhecimento (whisper.cpp), IA (Ollama) e síntese de voz
  rodam na sua máquina. A pesquisa web e o download inicial dos modelos usam a internet;
  depois de baixados, os modelos de voz funcionam offline.

## Instalar

Baixe a AppImage na página de [Releases](../../releases) e rode:

```bash
chmod +x Notchly-x86_64.AppImage
./Notchly-x86_64.AppImage
```

Na primeira vez abre o instalador, que pergunta nome, frase de ativação, idioma, voz,
microfone, modelo do Ollama e precisão do reconhecimento. Ele baixa os modelos,
copia a AppImage para `~/.local/share/notchly/` e cria o atalho no menu e o início automático.

> Se você usa o AppImageLauncher, escolha **executar uma vez** em vez de integrar: o
> instalador já cria o atalho no menu.

Também há pacotes que instalam em `/opt/notchly`, com o comando `notchly` e o atalho no menu
(depois, abra o Notchly pelo menu para fazer a configuração):

```bash
sudo dnf install ./notchly-*.x86_64.rpm        # Fedora, openSUSE
sudo apt install ./notchly_*_amd64.deb         # Ubuntu, Debian
```

Opções de linha de comando: `--setup` (todas as configurações), `--quick` (nome e
idioma), `--demo` (notch sem microfone), `--run` (segundo plano),
`--engine` (no terminal, para depurar), `--stop`, `--uninstall`.

Arquivos do usuário:

| | |
|---|---|
| configuração | `~/.config/notchly/config.json` |
| modelos | `~/.local/share/notchly/models/` |
| log | `~/.local/state/notchly/notchly.log` |

## Claude Code (experimental)

Na configuração, em **Inteligência artificial → Cérebro da IA**, escolha o Claude Code instalado. O
Notchly então executa o `claude` oficial, sem modificações, em modo não interativo (`claude -p`),
e fala a resposta enquanto ela chega.

- **Conta**: o login é feito pelo próprio Claude Code (`claude auth login`, que o botão
  "Entrar na conta" abre num terminal). O Notchly não lê, copia nem guarda tokens ou credenciais;
  do `claude auth status` ele usa só "conectado", o tipo de login e o plano.
- **Limites**: os pedidos contam nos limites da sua assinatura, junto com o seu uso do Claude Code.
  As conversas ficam no histórico do Claude Code (pasta de projetos dele), como qualquer sessão.
- **Ferramentas do Notchly**: nenhuma ferramenta própria do Claude Code fica ativa. O Claude usa as do
  Notchly (pesquisar, ler páginas, ler e gravar arquivos, abrir apps e sites, área de trabalho da IA,
  comandos), por um servidor MCP do próprio Notchly. Elas rodam no Notchly com as mesmas regras do modo
  local: gravar arquivos, comandos e teclas perigosas pedem confirmação por voz, e chamar o assistente
  cancela o pedido. Se o Claude Code falhar (sem login, limite atingido), o Notchly avisa e responde com
  o Ollama (`"claude_code_fallback": false` no `config.json` desliga isso).
- **Isolamento**: roda numa pasta vazia do Notchly, sem carregar settings, hooks, plugins, servidores
  MCP e CLAUDE.md seus (`--setting-sources ""`, `--strict-mcp-config`). A conexão com o servidor MCP
  usa um socket só seu e um código aleatório a cada execução.
- Opções no `config.json`: `ai_provider` (`ollama` ou `claude_code`), `claude_code_model`
  (`sonnet`, `opus`, `haiku`…) e `claude_code_executable` (caminho do `claude`, se não estiver no PATH).

Uso pessoal: você usando o seu Claude Code. Os termos da Anthropic tratam de forma específica produtos
que executam o Claude Code para outras pessoas; quem redistribuir o Notchly com este recurso deve
conferir a seção "Legal and compliance" da documentação do Claude Code. O Notchly não é feito nem
endossado pela Anthropic.

## Requisitos

- x86_64 com **glibc 2.34+ e libstdc++ do GCC 13.2+**, ou glibc 2.38+.
  Na prática: Ubuntu 24.04+, Debian 13+, Fedora 39+, Arch e derivados.
- PipeWire (`pw-record`/`pw-play`) ou PulseAudio (`parec`/`paplay`).
- Área de trabalho da IA: Xephyr (Fedora: `xorg-x11-server-Xephyr`, Ubuntu/Debian: `xserver-xephyr`,
  Arch: `xorg-server-xephyr`) e um modelo do Ollama com visão (ex.: `qwen3.5:4b`).
- Python do sistema com GTK4 para o instalador e PyGObject para a bandeja:
  - Fedora: `sudo dnf install python3-gobject gtk4 gtk4-layer-shell`
  - Ubuntu/Debian: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-gtk4layershell-1.0`
  - Arch: `sudo pacman -S python-gobject gtk4 gtk4-layer-shell`
- Notch: `gtk4-layer-shell` e um compositor Wayland com layer-shell
  (KDE Plasma, Hyprland, Sway…). No GNOME ambos ficam desligados; o resto funciona.
- [Ollama](https://ollama.com) (o instalador oferece instalar).

## Como funciona

| Etapa | Tecnologia |
|---|---|
| Frase "hey jarvis" | modelo dedicado do [openWakeWord](https://github.com/dscripka/openWakeWord) |
| Qualquer outra frase | [Vosk](https://alphacephei.com/vosk/) com gramática restrita (o instalador confere o vocabulário) |
| Fim da fala | Silero VAD |
| Fala → texto | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) |
| Resposta e ações | Ollama com *tool calling* |
| Texto → fala | [Supertonic 3](https://huggingface.co/Supertone/supertonic-3) (ONNX, padrão) ou [Piper](https://github.com/OHF-Voice/piper1-gpl) |
| Notch e instalador | GTK4 + gtk4-layer-shell |
| Bandeja | StatusNotifierItem + DBusMenu via Gio |

Em português "hey" não existe no vocabulário do Vosk, então a frase padrão é
"ei &lt;nome&gt;".

## Build

```bash
./build.sh
```

Precisa de `bash`, `curl`, `git`, `cmake`, `gcc`/`g++` e `mksquashfs`. Na primeira
execução baixa para `cache/` o Python portátil
([python-build-standalone](https://github.com/astral-sh/python-build-standalone)),
o runtime do AppImage, o whisper.cpp (commit fixo) e os modelos do openWakeWord,
conferindo os checksums. O whisper.cpp é compilado com todas as variantes de CPU
(escolhidas em tempo de execução) e com `src/build-support/glibc-compat.h` para não
exigir uma glibc nova.

Gera em `dist/` a AppImage e, com as mesmas peças, `notchly_<versão>_amd64.deb` (precisa
de `dpkg-deb`) e `notchly-<versão>-1.x86_64.rpm` (precisa de `rpmbuild`); sem a ferramenta,
o pacote é pulado. A versão vem da última tag do git (`VERSION=1.2.3` para outra) e
`FORMATS="appimage deb"` escolhe só alguns formatos.

Para usar cópias locais: `WHISPER_SRC=/caminho/whisper.cpp OWW_MODELS=/pasta ./build.sh`.

## Estrutura

```
src/AppRun                ponto de entrada da AppImage
src/run.py                entrada do Python embutido (motor e helpers)
src/notchly/engine.py     laço principal: ativação, escuta, Whisper, Ollama, voz
src/notchly/actions.py    ferramentas expostas ao Ollama
src/notchly/wake.py       detectores (openWakeWord e Vosk)
src/notchly/audio.py      microfone e saída via PipeWire/PulseAudio
src/notchly/tts.py        síntese de voz (Supertonic/Piper) frase a frase
src/notchly/textnorm.py   números, moedas, graus, horas e datas por extenso
src/notchly/vdesk.py      área de trabalho da IA (Xephyr + XTEST, mouse e teclado próprios)
src/notchly/web.py        leitura de páginas (HTTP e DevTools do navegador da IA)
src/notchly/claude_code.py   Claude Code do usuário como cérebro opcional (CLI oficial)
src/notchly/tool_bridge.py   ferramentas do Notchly para o Claude Code (servidor MCP)
src/notchly/notch.py      notch animado (Python do sistema, GTK4)
src/notchly/panel.py      painel abaixo do notch: desenha os blocos com o visual do notch
src/notchly/panel_blocks.py  tipos de bloco do painel, validação e painéis prontos (sistema, pesquisa…)
src/notchly/sysinfo.py    uso do sistema lido do /proc (CPU, memória, GPU, discos)
src/notchly/command_policy.py  quais comandos o modo automático roda sem perguntar
src/notchly/tray.py       ícone na bandeja (Python do sistema, Gio)
src/notchly/setup_wizard.py  instalador e configurações (GTK4)
src/notchly/catalog.py    idiomas, vozes, modelos e textos
```

## Licença

Notchly é software livre, distribuído sob a
[GNU General Public License v3.0](LICENSE).

## Licenças de terceiros

Os modelos `hey_jarvis` do openWakeWord embutidos na AppImage são
**CC BY-NC-SA 4.0**: a AppImage só pode ser redistribuída para uso não comercial.
Os demais componentes seguem suas próprias licenças (whisper.cpp MIT, Vosk Apache 2.0,
Piper GPL-3.0, ONNX Runtime MIT, Python PSF).
