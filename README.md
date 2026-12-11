<div align="center">

<img src="src/notchly.svg" width="88" alt="Notchly">

# Notchly

**Assistente de voz local para Linux, Windows e macOS, com um notch animado no topo da tela.**

Você dá um nome para a IA, chama em voz alta e ela responde falando — pensando com um modelo
local do [Ollama](https://ollama.com), abrindo apps, pesquisando na internet e mostrando o
resultado num painel logo abaixo do notch.

[![Release](https://img.shields.io/github/v/release/enz0rd/notchly?style=flat-square&color=4cc9f0)](../../releases)
[![Licença](https://img.shields.io/badge/licen%C3%A7a-GPL--3.0-8b5cf6?style=flat-square)](LICENSE)
![Linux](https://img.shields.io/badge/Linux-x86__64-111?style=flat-square&logo=linux&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-experimental-111?style=flat-square)
![macOS](https://img.shields.io/badge/macOS%2026-experimental-111?style=flat-square&logo=apple&logoColor=white)
![Local](https://img.shields.io/badge/IA-100%25%20local-34d399?style=flat-square)
[![Downloads](https://img.shields.io/github/downloads/enz0rd/notchly/total?style=flat-square&label=Downloads&color=2ea043)](https://github.com/enz0rd/notchly/releases)

[Instalar](#instalar) · [Windows e macOS](#windows-e-macos-experimental) · [O painel](#painel-abaixo-do-notch) ·
[Recursos](#recursos) ·
[Claude Code](#claude-code-experimental) · [Requisitos](#requisitos) · [Build](#build)

<br>

<img src="docs/images/hero.png" alt="O notch falando, com um painel de previsão do tempo logo abaixo" width="100%">

<sub><i>Local voice assistant for Linux, Windows and macOS with an animated top-of-screen notch. Custom wake name, six
languages, runs on your own machine with Ollama, Whisper and Supertonic/Piper TTS.</i></sub>

</div>

---

## Destaques

<table>
<tr>
<td width="33%" valign="top">

### 🎙️ Chame pelo nome
"Ei Sofia", "Hey Atlas", "Hey Jarvis"… Ela escuta até você terminar de falar e responde com
voz natural, frase a frase, enquanto ainda pensa.

</td>
<td width="33%" valign="top">

### 🧩 Painel que a IA monta
Gráficos, tabelas, cards de pesquisa com fotos, textos para copiar e botões de aprovar — no
mesmo visual do notch e no seu idioma.

</td>
<td width="33%" valign="top">

### 🔒 Tudo na sua máquina
Reconhecimento (whisper.cpp), IA (Ollama) e voz rodam localmente. Os modelos saem da memória
quando ficam parados.

</td>
</tr>
<tr>
<td valign="top">

### 🌍 Seis idiomas
Português, inglês, espanhol, francês, alemão e italiano — misturados à vontade na mesma
conversa.

</td>
<td valign="top">

### 🖱️ Área de trabalho própria
Para tarefas em apps e sites, a IA usa uma tela, um mouse e um teclado só dela. Os seus ficam
livres.

</td>
<td valign="top">

### ⚡ Leve quando parado
Ollama, voz e navegador da IA são descarregados quando não estão em uso e voltam sozinhos
quando você chama.

</td>
</tr>
</table>

## O notch

Fica escondido no topo da tela e aparece quando você chama. A cor e a animação mostram o que
o assistente está fazendo; a onda acompanha a sua voz e a dele.

<p align="center">
  <img src="docs/images/notch-states.png" alt="Notch nos estados ouvindo, pensando e falando" width="100%">
</p>

Chame a frase de ativação de novo a qualquer momento para interromper a resposta e fazer outro
pedido. O comando em execução aparece numa pílula logo abaixo do notch.

## Painel abaixo do notch

Quando algo fica melhor na tela do que falado, o assistente mostra um painel logo abaixo do
notch. Ele usa o mesmo visual do notch — fundo preto, borda e brilho na cor do estado atual,
que muda suavemente entre ouvindo, pensando e falando —, abre com animação de mola, os blocos
entram em sequência e gráficos e barras se preenchem animados. Os textos aparecem no idioma
escolhido.

<table>
<tr>
<td width="50%" align="center"><img src="docs/images/panel-compare.png" alt="Comparativo de notebooks com tabela, barras e botões"><br><sub><b>Montado pela IA</b> — tabela, barras, destaque e botões</sub></td>
<td width="50%" align="center"><img src="docs/images/panel-system.png" alt="Uso do sistema com CPU, memória, GPU, discos e processos"><br><sub><b>Uso do sistema</b> — CPU, memória, GPU, discos e processos</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/images/panel-search.png" alt="Resultados de pesquisa em cards com foto"><br><sub><b>Pesquisa</b> — cards com a foto da página; clique para abrir</sub></td>
<td align="center"><img src="docs/images/panel-text.png" alt="E-mail escrito pela IA com botão de copiar"><br><sub><b>Textos</b> — e-mails, mensagens e resumos com botão de copiar</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/images/panel-confirm.png" alt="Confirmação de comando com botões Aprovar e Recusar"><br><sub><b>Comandos</b> — <b>Aprovar</b> responde na hora, sem esperar a fala</sub></td>
<td align="center"><img src="docs/images/panel-steps.png" alt="Passo a passo com etapas e bloco de código"><br><sub><b>Passo a passo</b> — etapas, código e o que mais precisar</sub></td>
</tr>
</table>

**Blocos disponíveis para a IA:** texto, números em destaque com tendência, medidores, barras,
gráficos de linha/área/barras, tabelas, listas, etapas, pares chave/valor, etiquetas, avisos,
citações, código, imagens, cards de link e botões de abrir ou copiar. Ela combina os blocos
livremente para o que você pedir — comparativos, preços, agendas, previsão do tempo…

O conteúdo vindo da IA é validado: só links http(s), imagens baixadas pelo Notchly de endereços
públicos e nenhum botão capaz de executar comandos. O painel some sozinho depois de 2 minutos
(fica parado enquanto o mouse está em cima) ou com <kbd>Esc</kbd>.

## Recursos

### Voz e idiomas
- **Nome e frase de ativação personalizados**, e resposta só depois que você termina de falar
  (detecção de voz com Silero VAD).
- **Seis idiomas, misturados à vontade.** Fale em qualquer um (o Whisper reconhece o idioma) e
  peça "fala em alemão" ou "volta pro português": ela continua no idioma pedido, e a voz
  Supertonic troca de sotaque frase a frase. Reconhecer o idioma custa cerca de 1 s a mais por
  pedido na CPU; para desligar, use `"listen_any_language": false` no `config.json`.
- **Voz natural** com o [Supertonic 3](https://huggingface.co/Supertone/supertonic-3): um único
  modelo local (~380 MB, 10 vozes) para os seis idiomas, na CPU. A resposta do Ollama chega em
  streaming e é falada frase a frase. Números, valores, porcentagens, graus, horas e datas são
  lidos por extenso em cada idioma. As vozes [Piper](https://github.com/OHF-Voice/piper1-gpl)
  continuam disponíveis como opção mais leve. Os pesos do Supertonic (licença OpenRAIL-M) são
  baixados pelo instalador, não vêm na AppImage.
- **Volume da voz** nas configurações, de 0 a 150%, também usado pelo botão "Ouvir". No Linux a
  voz sai num canal próprio, "Notchly", no controle de volume do sistema.

### Ações no computador
- Abrir e fechar apps, abrir sites e pastas, volume, controle de mídia, captura de tela,
  bloquear a tela e comandos no terminal — com confirmação por voz ou pelo botão no painel.
- **Trabalha até terminar**: lê e grava arquivos de texto e planilhas CSV, segue com as ações
  até concluir o pedido e, se parar no limite de passos, diz o que falta ("continua" retoma).
- **Código**: cria e edita projetos de verdade, pergunta a pasta, confirma as alterações e abre
  o projeto num editor instalado quando você pede.
- **Ícone na bandeja**: pausar a escuta, trocar nome e idioma, ligar o modo automático, sair.

### Organização do dia a dia
- **Lembretes e timers**: "me avise em 10 minutos", "lembra de pagar a conta amanhã às 9h". Dá para
  listar, editar e cancelar. No horário há notificação, aviso sonoro e voz (depois do pedido em
  andamento, se houver); o que venceu com o computador desligado é avisado ao abrir.
  O timer fica com a contagem regressiva visível no topo da tela; ao criar um lembrete, um
  compromisso ou uma nota, o painel mostra o dia na agenda ou o texto salvo.
- **Agenda**: "o que tenho hoje?", "marca reunião sexta às 15h". Há uma agenda `.ics` local
  (`"calendar_file"` no `config.json` aponta para outra) e dá para conectar Google, Outlook e iCloud
  (veja [Agendas online](#agendas-online)).
- **Notas rápidas** em Markdown, na pasta `Notchly` dos seus Documentos (`"notes_folder"` muda),
  com busca por palavras.
- **Rotinas**: "modo foco" dispara várias ações, com espera entre elas. Crie e edite na tela
  **Rotinas e agendas** (menu do ícone na bandeja, atalho do programa no menu ou `notchly --manage`).
  Elas ficam no `routines.json`, ao lado do `config.json`, que também pode ser editado à mão.
  Cada passo mantém as confirmações de sempre:

  ```json
  {"modo foco": [{"tool": "close_app", "arguments": {"name": "Discord"}},
                 {"wait": 2},
                 {"tool": "set_volume", "arguments": {"mute": true}}]}
  ```
- **Preferências**: "lembra que eu moro em Curitiba"; "o que você sabe sobre mim?" e "esquece"
  mostram e apagam. Ficam só neste computador, e por isso **ficam desligadas quando o cérebro é o
  Claude Code**.
- **Alertas do computador** quando a memória passa de 90%, o disco de 95% ou a temperatura de 95 °C
  (limites ajustáveis por voz; liga e desliga nas configurações). Temperaturas só no Linux e, para
  GPUs NVIDIA, no Windows.
- **Registro de ações**: "o que você fez?" mostra o que foi executado no computador.

### Agendas online

Na tela **Rotinas e agendas**, aba **Agendas**. O assistente passa a ler os compromissos das contas
conectadas, e os novos vão para a agenda que você escolher (se a conta estiver fora do ar, ficam na
local e ele avisa). Apagar pede confirmação.

| Conta | O que você precisa criar uma vez |
| --- | --- |
| **Google** | no [Google Cloud](https://console.cloud.google.com/apis/credentials): ativar a Google Calendar API e criar um cliente OAuth do tipo **App para computador**. Publique o app na tela de consentimento: em modo de teste o login expira em 7 dias. O aviso de "app não verificado" é esperado |
| **Outlook** | no [Microsoft Entra](https://entra.microsoft.com/): um registro de aplicativo para contas organizacionais e pessoais, com a plataforma **Aplicativos móveis e de desktop** e `http://localhost`. A Microsoft pode exigir uma conta do Azure para registrar |
| **iCloud** | em [account.apple.com](https://account.apple.com/): uma **senha específica de app** (não é a senha do Apple ID) |

O login do Google e do Outlook acontece no navegador. As credenciais ficam só no seu computador, em
`calendar_accounts.json`, na pasta de dados, legível apenas pelo seu usuário; as ferramentas de arquivo da IA não alcançam essa pasta;
não há criptografia nem uso do chaveiro do sistema. Com o **Claude Code** como cérebro, os
compromissos consultados são enviados a ele, como o resto da conversa.

Limites: no iCloud, apagar um compromisso repetido apaga a série; no Google e no Outlook, só aquele dia.

### Modo automático <sub>(desligado por padrão)</sub>
Comandos de leitura (`ls`, `df`, `git status`…) e escritas que só criam ou acrescentam arquivos
na sua pasta pessoal (fora de pastas ocultas) rodam sem perguntar, assim como gravar os arquivos
e projetos que você pedir. Continuam pedindo confirmação: `sudo`, `rm`, sobrescrever arquivos com
comandos, qualquer coisa fora da pasta pessoal e comandos que ele não reconhece. Liga pelo menu
da bandeja (confirmando no painel) ou nas configurações.

### Pesquisa e leitura da web
- **Pesquisa em etapas**: encontra páginas, canais e vídeos antes de abrir o resultado exato.
- **Lê as páginas sozinha**: para preços, especificações e artigos, baixa a página e lê o texto,
  as tabelas e os produtos publicados pela loja (dados schema.org), sem abrir nada na sua tela
  (menos de 1 s por página). Só lê sites públicos e se identifica como Notchly; quando o site
  exige JavaScript ou recusa leitores automáticos, abre a página na área de trabalho dela e lê
  pelo DevTools do navegador (Chrome, Chromium, Brave e similares).
- **Buscador à sua escolha**: por padrão o DuckDuckGo, que às vezes pede verificação humana (a
  IA não tenta contornar). Para buscas mais estáveis, informe no instalador uma instância
  [SearXNG](https://docs.searxng.org/) com `format=json` ou uma chave gratuita da
  [API do Brave Search](https://api-dashboard.search.brave.com/); o DuckDuckGo fica de reserva.

### Área de trabalho da IA
Para tarefas dentro de apps e sites (navegar, pesquisar, preencher formulários), a IA abre uma
janela "Notchly — área de trabalho da IA" com mouse, teclado e cursor só dela. Seu mouse e seu
teclado nunca são usados, então você continua trabalhando (por exemplo, com a janela em outro
monitor). Ela vê a tela por capturas e aponta com o modelo de visão do Ollama; o navegador de lá
usa um perfil separado, sem as suas contas. Teclas como <kbd>Alt</kbd>+<kbd>F4</kbd> e
<kbd>Ctrl</kbd>+<kbd>Q</kbd> pedem confirmação, e chamar a frase de ativação cancela a tarefa.

### Desempenho
- O modelo do Ollama sai da memória e da VRAM 2 minutos depois do último uso
  (`"ollama_keep_alive"` no `config.json`; `"-1"` mantém sempre carregado). Ele volta a carregar
  assim que você diz a palavra de ativação, enquanto você ainda fala.
- A voz sai da memória depois de 5 minutos calada.
- O navegador da área de trabalho da IA fecha quando não é mais usado e só abre de novo quando
  uma tarefa precisa dele.
- O notch para de redesenhar enquanto está escondido.
- O whisper.cpp usa a variante mais rápida do processador (AVX2, AVX-512…), escolhida ao abrir.
- Só na CPU, o Ollama pode levar alguns minutos na primeira resposta: as ferramentas ocupam cerca
  de 5 mil tokens. O Notchly espera até 10 minutos antes de desistir.

### Atualizações e instalador
- **Atualização automática**: verifica as releases do GitHub a cada 6 horas. A AppImage nova é
  baixada, conferida pelo SHA-256 publicado e trocada; o assistente reinicia sozinho quando está
  livre. Nos pacotes .deb/.rpm e no macOS a instalação pede a senha pelo diálogo do sistema; no
  Windows, o instalador novo abre quando o assistente está livre. Pode ser desligada no
  instalador.
- **Instalador no seu idioma**: a interface muda junto com o idioma escolhido para a IA.

## Instalar

Os arquivos estão na página de [Releases](../../releases):

| Sistema | Arquivo |
|---|---|
| Fedora, openSUSE | `notchly-<versão>-1.x86_64.rpm` |
| Ubuntu, Debian | `notchly_<versão>_amd64.deb` |
| Outras distribuições Linux | `Notchly-x86_64.AppImage` |
| Windows 10 e 11, 64 bits | `Notchly-<versão>-x64.msi` |
| macOS 26+, chip Apple | `Notchly-<versão>-macos-arm64.pkg` |
| macOS 26+, Intel | `Notchly-<versão>-macos-intel.pkg` |

Para Windows e macOS, veja [a seção deles](#windows-e-macos-experimental).

### Linux

Baixe a AppImage na página de [Releases](../../releases) e rode:

```bash
chmod +x Notchly-x86_64.AppImage
./Notchly-x86_64.AppImage
```

Na primeira vez abre o instalador, que pergunta nome, frase de ativação, idioma, voz, microfone,
modelo do Ollama e precisão do reconhecimento. Ele baixa os modelos, copia a AppImage para
`~/.local/share/notchly/` e cria o atalho no menu e o início automático.

> [!TIP]
> Se você usa o AppImageLauncher, escolha **executar uma vez** em vez de integrar: o instalador
> já cria o atalho no menu.

Também há pacotes que instalam em `/opt/notchly`, com o comando `notchly` e o atalho no menu
(depois, abra o Notchly pelo menu para fazer a configuração):

```bash
sudo dnf install ./notchly-*.x86_64.rpm        # Fedora, openSUSE
sudo apt install ./notchly_*_amd64.deb         # Ubuntu, Debian
```

| Opção | O que faz |
|---|---|
| `--setup` | todas as configurações |
| `--quick` | só nome e idioma |
| `--manage` | rotinas e agendas conectadas |
| `--demo` | notch sem microfone |
| `--run` | segundo plano |
| `--engine` | no terminal, para depurar |
| `--stop` · `--uninstall` | parar · desinstalar |

| Arquivo | Onde fica |
|---|---|
| configuração | `~/.config/notchly/config.json` |
| modelos | `~/.local/share/notchly/models/` |
| log | `~/.local/state/notchly/notchly.log` |
| rotinas | `~/.config/notchly/routines.json` |
| lembretes, agenda, preferências | `~/.local/share/notchly/` (`reminders.json`, `agenda.ics`, `memory.json`, `calendar_accounts.json`) |
| registro de ações | `~/.local/state/notchly/actions.jsonl` |
| notas | pasta `Notchly` em Documentos |

## Windows e macOS (experimental)

Os instaladores já trazem o Python, as bibliotecas, o whisper.cpp e os modelos de ativação. Na
primeira execução, a configuração baixa a voz e o modelo de transcrição e instala o Ollama, se
preciso. São versões novas, com bem menos uso que a do Linux.

Os pacotes **não são assinados**:

- **Windows**: se aparecer "O Windows protegeu o computador", clique em **Mais informações →
  Executar assim mesmo**. No Windows 11 o ícone começa escondido na setinha `^` da bandeja.
- **macOS**: se o pacote for bloqueado, libere em **Ajustes do Sistema → Privacidade e
  Segurança → Abrir Mesmo Assim**.

No macOS o sistema pede permissões conforme o uso:

| Permissão | Para quê |
|---|---|
| Microfone | ouvir a frase de ativação e os pedidos |
| Gravação de Tela | captura de tela (reinicie o Notchly depois de permitir) |
| Acessibilidade | teclas de mídia em players que não sejam o Spotify ou o Música |
| Automação | controlar o Spotify e o app Música |

Diferenças em relação ao Linux:

| | Windows | macOS |
|---|---|---|
| Área de trabalho da IA | navegador separado (Edge, Chrome ou Brave); apps não abrem nele | navegador separado (Chrome, Chromium, Brave ou Edge); apps não abrem nele |
| Modo automático | só comandos de leitura do PowerShell | como no Linux; nunca grava em `~/Library` |
| Fechar um app | como clicar no X: ele pode perguntar se quer salvar | encerra o app: o que não foi salvo pode se perder |
| Uso do sistema | sem temperatura | sem GPU nem temperatura |

| Arquivo | Windows | macOS |
|---|---|---|
| configuração | `%APPDATA%\notchly\config.json` | `~/Library/Application Support/notchly/config.json` |
| modelos | `%LOCALAPPDATA%\notchly\models\` | `~/Library/Application Support/notchly/models/` |
| log | `%LOCALAPPDATA%\notchly\notchly.log` | `~/Library/Logs/notchly/notchly.log` |
| rotinas | `%APPDATA%\notchly\routines.json` | `~/Library/Application Support/notchly/routines.json` |
| lembretes, agenda, preferências | `%LOCALAPPDATA%\notchly\` | `~/Library/Application Support/notchly/` |
| registro de ações | `%LOCALAPPDATA%\notchly\actions.jsonl` | `~/Library/Logs/notchly/actions.jsonl` |

## Claude Code (experimental)

Em vez do Ollama, o Notchly pode usar o [Claude Code](https://code.claude.com/docs) que você
instalou, com a sua conta Claude. Na configuração, em **Inteligência artificial → Cérebro da
IA**, escolha o Claude Code instalado. O Notchly executa o `claude` oficial, sem modificações, em
modo não interativo (`claude -p`), e fala a resposta enquanto ela chega.

<details>
<summary><b>Conta, limites, ferramentas e isolamento</b></summary>

<br>

- **Conta**: o login é feito pelo próprio Claude Code (`claude auth login`, que o botão "Entrar
  na conta" abre num terminal). O Notchly não lê, copia nem guarda tokens ou credenciais; do
  `claude auth status` ele usa só "conectado", o tipo de login e o plano.
- **Limites**: os pedidos contam nos limites da sua assinatura, junto com o seu uso do Claude
  Code. As conversas ficam no histórico do Claude Code (pasta de projetos dele), como qualquer
  sessão.
- **Ferramentas do Notchly**: nenhuma ferramenta própria do Claude Code fica ativa. O Claude usa
  as do Notchly (pesquisar, ler páginas, ler e gravar arquivos, abrir apps e sites, painel, área
  de trabalho da IA, comandos), por um servidor MCP do próprio Notchly. Elas rodam com as mesmas
  regras do modo local: gravar arquivos, comandos e teclas perigosas pedem confirmação, e chamar o
  assistente cancela o pedido. Se o Claude Code falhar (sem login, limite atingido), o Notchly
  avisa e responde com o Ollama (`"claude_code_fallback": false` no `config.json` desliga isso).
- **Isolamento**: roda numa pasta vazia do Notchly, sem carregar settings, hooks, plugins,
  servidores MCP e CLAUDE.md seus (`--setting-sources ""`, `--strict-mcp-config`). A conexão com o
  servidor MCP usa um socket só seu e um código aleatório a cada execução.
- **Opções** no `config.json`: `ai_provider` (`ollama` ou `claude_code`), `claude_code_model`
  (`sonnet`, `opus`, `haiku`…) e `claude_code_executable` (caminho do `claude`, se não estiver no
  PATH).

</details>

> [!NOTE]
> Uso pessoal: você usando o seu Claude Code. Os termos da Anthropic tratam de forma específica
> produtos que executam o Claude Code para outras pessoas; quem redistribuir o Notchly com este
> recurso deve conferir a seção "Legal and compliance" da documentação do Claude Code. O Notchly
> não é feito nem endossado pela Anthropic.

## Requisitos

No Windows e no macOS, basta o instalador (e o [Ollama](https://ollama.com), que a configuração
instala). No Linux:

- x86_64 com **glibc 2.34+ e libstdc++ do GCC 13.2+**, ou glibc 2.38+.
  Na prática: Ubuntu 24.04+, Debian 13+, Fedora 39+, Arch e derivados.
- PipeWire 1.0+ (`pw-record`/`pw-play`) ou PulseAudio (`parec`/`paplay`).
- [Ollama](https://ollama.com) (o instalador oferece instalar).
- Notch e painel: `gtk4-layer-shell` e um compositor Wayland com layer-shell (KDE Plasma,
  Hyprland, Sway…). No GNOME e no X11 o Notchly usa o notch em Qt, com o PySide6 que já vem
  no pacote (ou o do sistema, se houver). Ele usa as bibliotecas X11 do sistema (`libxcb-icccm`,
  `libxcb-image`, `libxcb-keysyms`, `libxkbcommon-x11`…, presentes nas instalações com desktop);
  se faltar alguma, o notch fica desligado e a configuração mostra quais instalar.
- Bandeja no GNOME: extensão AppIndicator (já vem ativada no Ubuntu).
- Python do sistema com GTK4 para o instalador, o notch e a bandeja:

  | Distribuição | Comando |
  |---|---|
  | Fedora | `sudo dnf install python3-gobject gobject-introspection gtk4 gtk4-layer-shell` |
  | Debian 13, Ubuntu 26.04 | `sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-gtk4layershell-1.0 libgtk4-layer-shell0` |
  | Ubuntu 24.04 | `sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0` |
  | Arch | `sudo pacman -S python-gobject python-cairo gtk4 gtk4-layer-shell` |

- Opcional: PySide6 do sistema, usado no lugar do que vem no pacote:

  | Distribuição | Comando |
  |---|---|
  | Fedora | `sudo dnf install python3-pyside6` |
  | Debian 13, Ubuntu 26.04 | `sudo apt install python3-pyside6.qtqml python3-pyside6.qtquick python3-pyside6.qtwidgets qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtquick-layouts` |
  | Arch | `sudo pacman -S pyside6` |

- Área de trabalho da IA: Xephyr (Fedora: `xorg-x11-server-Xephyr`, Ubuntu/Debian:
  `xserver-xephyr`, Arch: `xorg-server-xephyr`) e um modelo do Ollama com visão (ex.:
  `qwen3.5:4b`).

## Como funciona

```mermaid
flowchart LR
    A["🎙️ Frase de ativação<br/>openWakeWord / Vosk"] --> B["Fim da fala<br/>Silero VAD"]
    B --> C["Fala → texto<br/>whisper.cpp"]
    C --> D["IA + ferramentas<br/>Ollama ou Claude Code"]
    D --> E["Texto → fala<br/>Supertonic / Piper"]
    D --> F["Notch e painel<br/>GTK4 + layer-shell"]
    D --> G["Ações<br/>apps, web, arquivos,<br/>área de trabalho da IA"]
```

| Etapa | Tecnologia |
|---|---|
| Frase "hey jarvis" | modelo dedicado do [openWakeWord](https://github.com/dscripka/openWakeWord) |
| Qualquer outra frase | [Vosk](https://alphacephei.com/vosk/) com gramática restrita (o instalador confere o vocabulário) |
| Fim da fala | Silero VAD |
| Fala → texto | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) |
| Resposta e ações | Ollama com *tool calling* |
| Texto → fala | [Supertonic 3](https://huggingface.co/Supertone/supertonic-3) (ONNX, padrão) ou [Piper](https://github.com/OHF-Voice/piper1-gpl) |
| Notch, painel e instalador | GTK4 + gtk4-layer-shell no Linux (notch em Qt no GNOME e no X11); Qt (PySide6) no Windows e no macOS |
| Bandeja | StatusNotifierItem + DBusMenu via Gio no Linux; Qt no Windows e no macOS |

Em português "hey" não existe no vocabulário do Vosk, então a frase padrão é "ei &lt;nome&gt;".

## Build

```bash
./build.sh
```

<details>
<summary><b>Dependências, formatos e opções</b></summary>

<br>

Precisa de `bash`, `curl`, `git`, `cmake`, `gcc`/`g++`, `mksquashfs` e da `libxcb-cursor`
(Fedora: `xcb-util-cursor`, Debian/Ubuntu: `libxcb-cursor0`), que vai embutida para o notch em Qt
(`XCB_CURSOR=/caminho/libxcb-cursor.so.0` para usar outra cópia). Na primeira execução
baixa para `cache/` o Python portátil
([python-build-standalone](https://github.com/astral-sh/python-build-standalone)), o runtime do
AppImage, o whisper.cpp (commit fixo) e os modelos do openWakeWord, conferindo os checksums. O
whisper.cpp é compilado com todas as variantes de CPU (escolhidas em tempo de execução), com
`src/build-support/glibc-compat.h` e com `-mtls-dialect=gnu` para não exigir uma glibc nova: sem
essa opção, o GCC 15+ faria as variantes AVX2 em diante exigirem a glibc 2.42, e as distros mais
antigas ficariam só com a mais lenta. O build para com erro se essa exigência voltar ou se o
plugin X11 do Qt embutido ficar sem alguma biblioteca.

Gera em `dist/` a AppImage e, com as mesmas peças, `notchly_<versão>_amd64.deb` (precisa de
`dpkg-deb`) e `notchly-<versão>-1.x86_64.rpm` (precisa de `rpmbuild`); sem a ferramenta, o pacote
é pulado. A versão vem da última tag do git (`VERSION=1.2.3` para outra) e
`FORMATS="appimage deb"` escolhe só alguns formatos.

Para usar cópias locais: `WHISPER_SRC=/caminho/whisper.cpp OWW_MODELS=/pasta ./build.sh`.

</details>

<details>
<summary><b>Instaladores do Windows e do macOS</b></summary>

<br>

Os dois são montados no Linux:

```bash
python3 src/windows/montar_msi.py 1.2.3
python3 src/macos/montar_pkg.py 1.2.3 arm64     # ou intel
```

O do Windows precisa do `wixl` (msitools) e deve rodar num Python 3.14, o mesmo que vai
embutido. Os do macOS precisam de `cmake`, `git`, `g++` e um `python3.13`. Os dois usam PySide6
no Python que os executa, para desenhar ícones e imagens, e baixam o resto para `cache/`, com
versões e somas fixas.

</details>

<details>
<summary><b>Estrutura do código</b></summary>

<br>

```
src/AppRun                     ponto de entrada da AppImage
src/run.py                     entrada do Python embutido (motor e helpers)
src/notchly/engine.py          laço principal: ativação, escuta, Whisper, Ollama, voz
src/notchly/actions.py         ferramentas expostas à IA
src/notchly/wake.py            detectores (openWakeWord e Vosk)
src/notchly/audio.py           microfone e saída via PipeWire/PulseAudio
src/notchly/tts.py             síntese de voz (Supertonic/Piper) frase a frase
src/notchly/textnorm.py        números, moedas, graus, horas e datas por extenso
src/notchly/vdesk.py           área de trabalho da IA (Xephyr + XTEST, mouse e teclado próprios)
src/notchly/web.py             leitura de páginas (HTTP e DevTools do navegador da IA)
src/notchly/claude_code.py     Claude Code do usuário como cérebro opcional (CLI oficial)
src/notchly/tool_bridge.py     ferramentas do Notchly para o Claude Code (servidor MCP)
src/notchly/notch.py           notch animado (Python do sistema, GTK4)
src/notchly/panel.py           painel abaixo do notch: desenha os blocos com o visual do notch
src/notchly/panel_blocks.py    tipos de bloco, validação e painéis prontos (sistema, pesquisa…)
src/notchly/sysinfo.py         uso do sistema lido do /proc (CPU, memória, GPU, discos)
src/notchly/command_policy.py  quais comandos o modo automático roda sem perguntar
src/notchly/tray.py            ícone na bandeja (Python do sistema, Gio)
src/notchly/setup_wizard.py    instalador e configurações (GTK4)
src/notchly/catalog.py         idiomas, vozes, modelos e textos
src/notchly/system.py          o que muda entre Linux, Windows e macOS
src/notchly/windows.py         ações do computador no Windows
src/notchly/mac.py             ações do computador no macOS
src/notchly/browser_desktop.py área de trabalho da IA no Windows e no macOS (navegador)
src/notchly/*_qt.py, panel.qml notch, painel, bandeja e configuração em Qt
src/notchly/*_core.py          a lógica comum às versões GTK e Qt
src/windows/ · src/macos/      montagem dos instaladores
```

</details>

## Licença

Notchly é software livre, distribuído sob a [GNU General Public License v3.0](LICENSE).

Os modelos `hey_jarvis` do openWakeWord embutidos nos pacotes são **CC BY-NC-SA 4.0**: eles só
podem ser redistribuídos para uso não comercial. Os demais componentes seguem suas próprias
licenças (whisper.cpp MIT, Vosk Apache 2.0, Piper GPL-3.0, ONNX Runtime MIT, Python PSF,
Qt/PySide6 LGPL-3.0).
As fontes do instalador, [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) e
[Onest](https://github.com/simpals/onest), são distribuídas sob a SIL Open Font License 1.1
(`src/notchly/fonts/`).

<p align="center"><sub>As imagens deste README são renderizadas pelo próprio Notchly, com dados de exemplo.</sub></p>
