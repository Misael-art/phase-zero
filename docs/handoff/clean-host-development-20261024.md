# Continuidade PhaseZero em host limpo — 2026-10-24

## Contas Codex — consumo por agente, 2026-12-14

Incremento `de9c015` após `39c543d`, PR #132. O botão Consumo por agente
substitui Comparar atividade no cartão de cada perfil. O diálogo mostra os
contadores locais por conversa e separa o instalado do Web configurado.
A medição começa na abertura e se atualiza em segundo plano a cada 10 s
enquanto o diálogo está aberto. Reiniciar medição só troca a referência
em memória. Intervalos usam diferenças positivas de `threads.tokens_used`.
Cache, modelo e outras sessões impedem converter volume local em percentual
da cota compartilhada. O perfil local não comprova identidade do provedor.

Leitura SQLite em modo somente leitura, limitada a 5.000 conversas por
origem. Base ausente, inacessível ou acima do limite fica indisponível.
O campo `title` pode conter a solicitação inteira. Usar somente `name`,
`agent_nickname` e nome da pasta quando a privacidade permitir. Evitar
registrar esses dados em logs, CLI, repositório ou capturas públicas.

No Deck BigLinux KDE, a abertura pelo comando do atalho com Qt XCB
confirmou duas listas, atualização automática em um minuto com sessões
simultâneas, filtro e reinício. O Web ficou sem novos tokens, sem enviar
mensagem de teste. Conferidos tamanhos reduzidos e temas claro e escuro.
Passaram os 14 testes do painel no checkout e 30 testes direcionados de
perfis, painel e contas na árvore do incremento. RTK ausente. Sem suíte
ampla neste lote. Segunda conta só com fixture. Conferir o CI do novo SHA.
`39c543d` já tinha duas falhas em arch-clean-host e checks pendentes.

## Codex Web no Deck — atalho, entrega e cota, 2026-12-14

Incremento `1105759` no PR #132 após `eeb65b6`. No BigLinux KDE
(2560 × 1040), ChatGPT → Work ocultava o catálogo do perfil dedicado.
O atalho agora passa `codex://threads/new?mode=codex` ao executável
oficial com diretório e classe do Web. Confirmados abertura a frio,
reativação com `gtk-launch phasezero-chatgpt-web`, ícone laranja no KDE,
GPT-6.2 Sol (Web) Alto e janela nativa preservada. O adaptador do
launcher 6.2.2 reconhece a escala de quatro posições e os rótulos
localizados, aguarda a animação e mantém as verificações antes do envio.
A variante é montada somente na unidade gerenciada, com manifesto e ID
próprios. Os originais permanecem intactos. Rever ao mudar a versão.

Na GUI sem projeto, duas tentativas pararam antes de submeter. Um único
envio aceito pelo ChatGPT com conector, execução local de printf e
resposta confirmada. Edição no projeto e aprovação sob demanda.
`linux/pz ai codex-profiles --redacted web-tools current --action status`
confirmou conexão e ferramenta. Uma solicitação posterior de modelo 6
falhou antes do envio. Último envio e tentativa posterior ficam separados.
Contas Codex → Comparar atividade mede variação de contadores locais em
memória, sob demanda, sem ler conversas. A porcentagem semanal agregada
ficou estável no teste, com outras sessões ativas, e caiu depois. Não
atribuir custo a uma sessão pela variação do percentual.

Passaram 33 testes direcionados na árvore do incremento, 10 no checkout
com trabalho simultâneo, verificação do seletor com Node e painel Qt.
Fôlego adiou a suíte ampla por memória e paginação. Exceção autorizada
restrita ao reinício monitorado do Web, reserva de 4 GiB, sem interromper
outros agentes. RTK ausente. CI anterior com sete falhas e um cancelamento.
Conferir CI do novo SHA e repetir a suíte ampla com folga. Restam validar
outra conta Full e investigar a seleção secundária de modelo 6 sem trocar
de modelo silenciosamente. Sem merge ou release.

## Codex Web no Deck — edição e bandeja, 2026-12-14

Incremento `1c3b47a` após reconciliação `1acce8e` com `6105600` no PR
#132. Esta validação substitui as pendências de escrita e localização da
opção no registro abaixo. Em BigLinux KDE, o atalho PhaseZero — Contas
Codex abre Acesso a arquivos no checkout. A instalação anterior do painel
não tinha a opção. Com o Web fechado, foi aplicado
`linux/pz ai codex-profiles --redacted web-tools current --action workspace`.
O perfil Web ficou com edição no projeto, aprovação sob demanda e rede
restrita para os comandos. Para reverter, feche o Web e use Usar somente
leitura. Recrie o atalho com `linux/pz ai codex-profiles install-panel-shortcut`.

Abertura pelo atalho Web com Full, perfil principal indicado como Pro Lite
e oito modelos no catálogo local. Uma mensagem autorizada ao GPT-6.2 Sol
(Web) executou cópia e leitura no host. Conteúdo aleatório conferido no
arquivo e na resposta, pasta temporária removida. KDE StatusNotifierItem
confirmou laranja na janela Web e branco no Desktop nativo. O serviço do
túnel conserva o ícone preto. Montagem somente leitura do ícone por processo,
com abertura normal se indisponível. Recurso original e configuração nativa
preservados.

Fôlego, um job, estimativas de RAM/disco em MiB de 2700/512 para abertura,
1200/512 para escrita e 950/400 para pytest. Qt offscreen em 1120 × 720 e
1280 × 800. A expectativa de navegação agora inclui Antigravity somente
quando IA & Dev abre. Após SIGSEGV na saída de um lote, o teste descarta
as janelas antes de encerrar Qt. Reexecução com fontes do incremento em
montagens de leitura, 220 testes aprovados e saída 0 em ponte, perfis,
painel, cofre, contas e Grok. Alterações locais de OpenCode fora do lote.
RTK ausente. O SHA remoto anterior tinha 8 falhas em 38 checks. Conferir
CI do novo SHA. Permanecem sem validação real uma segunda conta Full,
login após reinício e atualização do catálogo. PR em rascunho, sem release.

## Codex Web Full no Deck — 2026-12-14

Incremento `bddc0e5`, BigLinux KDE, runtime 6.2.2, chatgpt-bin
26.1209.41427-1. O perfil principal indicava Pro Lite e oito modelos Web
no cache. Não houve troca de conta. O launcher estava parado e o menu
usava uma cópia anterior ao suporte do Desktop instalado. O GNOME Keyring
bloqueado escondia a chave na busca com schema. A descoberta por referência
opaca encontrou um único item bloqueado. Após desbloqueio nativo, leitura
e exclusão continuam restritas ao schema. Um perfil antigo apontava para
uma fixture. O painel agora isola a falha desse perfil e preserva os dados.

Atalhos atualizados com `linux/pz ai chatgpt-web shortcuts install` e
`linux/pz ai codex-profiles install-panel-shortcut`. O segundo usa o checkout.
O primeiro lançamento do Desktop dentro do Fôlego terminou anormalmente.
Abertura normal funcional, launcher na bandeja, classe Web própria e mesma
janela em dois acionamentos seguintes. SHA-256 da configuração nativa
inalterado. A preparação herdou permissões irrestritas antes da correção.
`linux/pz ai chatgpt-web sandbox isolated` restaurou read-only/on-request.
Para editar, feche o Desktop Web e use Permitir edição no projeto em
Configuração e manutenção. Se só houver Luna, confira o login e use
Atualizar modelos Web. Atualização mantém a escolha de histórico do perfil.

Fôlego com um job, 1000 MiB de RAM e 400 MiB de disco para pytest,
2304/512 MiB para integração. 199 testes passaram no checkout, incluindo
ponte, perfis, painel e cofre. Qt offscreen a 850 × 660 mostrou quatro
ações principais. `tools check` pronto e uma leitura autorizada via
`tools test --acknowledge-turn` com toolObserved e saída zero. Pendentes
escrita real, outra conta com Full, novo login após reinício e atualização
real de catálogo. RTK ausente. Branch codex/clean-host-dev-bootstrap
divergente de 6105600, PR #132 com falhas anteriores. Reconciliar antes
de publicar, preservando alterações independentes e o índice existente.

## Perfis Codex Desktop com chatgpt-bin no Deck — 2026-12-12

O atalho de perfil secundário exigia `codex-desktop`, ausente no Deck.
O gerenciador agora reaproveita a versão validada de `chatgpt-bin`, com
`CODEX_HOME`, armazenamento do Chromium e XDG exclusivos do perfil. O
atalho Desktop existente foi redirecionado ao checkout corrigido, com backup
no ledger de usuário. O PR #132 recebeu `bd7c2e3` e `d77c57b` por avanço da
branch registrada.

Os três cenários de regressão passaram em verificação focal. Após admissão
pelo Fôlego (2048 MiB de RAM e 512 MiB de disco), o atalho da Área de trabalho
abriu janela própria no KDE do Deck com `chatgpt-bin 26.1120.41243-1`. O KWin
confirmou PIDs distintos e o processo principal manteve a mesma identidade.
O perfil secundário abriu sem sessão autenticada. O login segue pela nova janela.
Após nova admissão pelo Fôlego, o KWin fechou apenas a janela secundária.
O mesmo atalho reabriu uma janela do perfil no processo Chromium existente.
O PID, o início e a janela do Codex original permaneceram iguais.

O CI do PR em `d77c57b` encontrou duas falhas na fixture do launcher:
o diretório temporário do runner excedia o limite de 107 bytes do socket.
A fixture agora verifica a chamada ao guard usando o perfil selecionado.
O teste específico do limite continua exercitando o guard real.

A última release publicada segue `v1.22.16` (beta). O fix aguarda CI verde
e integração em `main`. A execução de CI `48923649422` também registrou
falhas em Arch, Pester, testes shell, catálogo Python e inicialização do
DeepSeek Harness no Windows. Os workflows do repositório permanecem ativos.

## Computador do Dot em Codex e Codex Web — 2026-12-08

Base `066f371`. A seção **Dot · Computador na nuvem** está em
**Contas e conexões → Contas Codex** e no cartão **ChatGPT Web no Codex**
em **IA & Dev**. Abre o Dot no navegador padrão. Ao fornecer o endereço
privado da conversa, cria **Mem · Computador na nuvem** na pasta XDG da
Área de trabalho. O endereço fica somente no atalho local, com modo 0600.
O painel aceita o permalink observado `https://chatgpt.com/dots/<UUID>~<id-hex>`
e mantém compatibilidade com os endereços privados `/c/<UUID>`.

No Deck/BigLinux, seis testes focados passaram com Qt offscreen.
`dot-shortcut` criou o atalho definitivo, validado com
`desktop-file-validate`. O KDE abriu o endereço esperado no Brave
padrão. O ChatGPT redirecionou para a apresentação do Dot, pois a conta
da conversa não estava entre as contas conectadas no Brave.
Na conta da conversa, o menu **Mais → Abrir navegador** exibiu
**Navegador ao vivo**, com o Dot no controle. Para concluir o teste
autenticado do atalho, entrar nessa mesma conta no Brave e reabrir pelo
KDE. RTK indisponível neste host.

## Grok Build e ai-memory no Deck — 2026-12-01

Base `58e4f9a`. PhaseZero detectava Grok Build, mas faltava entrada de
instalação. **IA → K. Grok Build** usa `linux/pz ai grok-build` para
planejar, instalar e retomar configuração com o adaptador oficial de
ai-memory. Pacote estável Linux x86_64 1.0.97, 61.883.184 bytes, checksum
MD5 do objeto xAI `PcT9FDEhlmH3Mkkvvsurjg==`. Sem alteração de PATH
global: destino `~/.local/bin/grok`. Testes focais passaram (2), além
de Bash syntax, diff check e cancelamento da confirmação no menu.

O ai-memory 3.3.1 instalou MCP, nove eventos de hook e a regra de
handoff. Uma sonda MCP no endereço escrito para Grok listou 25
ferramentas e confirmou `memory_status` no escopo PhaseZero. Login,
consulta e execução dos hooks em conversa real exigem sessão xAI.

## Codex Web Full por padrão — 29/11/2026

Incremento PXA-010 na branch `codex/clean-host-dev-bootstrap`, base
`911400d`. **Contas e conexões → Contas Codex** guia a importação do
AppImage, login no launcher, permissões, chave no cofre, conexão Full e
teste de ferramenta. Full é a primeira escolha de preparação e abertura.
A rota local de transporte pode ficar preparada enquanto Full está
pendente. Somente Web é uma escolha do perfil.

O checkout no Steam Deck (BigLinux x86_64) retornou `desiredMode=full`,
`stage=off` e rota nativa intocada. O plano Desktop aponta
`codex-desktop` ausente. O plano CLI tem checagem independente. Pin
auditado mantido em 6.1.14. Pacote acima de 70 MB passa pela seleção
manual. 6.2.0 exige aceitar o pacote candidato e fazer o aceite real
de login, túnel, conector e ferramenta antes de promover o pin padrão.
O teste de leitura usa um turno consentido. O sandbox do perfil governa
as operações normais e a escrita tem aceite próprio.

O Fôlego usa 256 MiB de RAM e 128 MiB de disco para a regressão focal,
com um job no ambiente Qt gerenciado, offscreen. Os temporários de
pytest ficam em diretório privado curto em disco para o socket Unix
do teste de recuperação. A primeira execução com caminho longo confirmou
o limite do socket e a regressão apontou o destino incorreto do AppImage
candidato, corrigido para o diretório da nova versão antes da troca do pin.
Lote focal de bridge, contas e painéis Qt: 167 passaram. Lote com
inventário: 191 passaram e falhou a checagem de autoridade da ação
`ai.opencode-install` na alteração paralela do OpenCode. O teste que
mantém o Codex Web fora do catálogo passou. PR #132 observado em
`36b1854`, com gates preexistentes do Arch, Python, Pester e shell em falha.
Achados e próximos gates no [roadmap PXA-010](../roadmaps/apps-dev-ai-accounts-v1.md#pxa-010--jornada-privada-codex-web-com-full-por-padrão--2026-11-29)
e na memória do projeto em `notes/codex-web-install-audit.md`.

## Antigravity App com ai-memory — 28/11/2026

Base `3b5ddf87ef11f333b24c78d806f4b61890cb7852`, branch
`codex/clean-host-dev-bootstrap`. A entrada **Google Antigravity** em
`linux/pz ai menu` usa o gerenciador de desktops para importar o pacote
oficial Linux 2.36.0. O plano mostra origem, destino e integridade. No
`deck` (BigLinux x86_64), a origem oficial publica 213.918.294 bytes e
CRC32C `ydBZHA==`. A instalação reaproveita o adaptador `antigravity-cli`
do ai-memory para os arquivos de MCP e hooks compartilhados com o App.

Validado no host pelo checkout. O ai-memory 3.3.1 respondeu à inicialização
MCP, listou 25 ferramentas e executou `memory_status` no escopo do PhaseZero.
O teste shell do gerenciador e os quatro testes do importador passaram.
O pacote oficial foi baixado com autorização do usuário, importado após o
CRC32C conferido e registrado em `~/.local/share/phasezero/antigravity`.
O arquivo distribui `Antigravity-x64/antigravity`, com o executável em
minúsculas. O path aninhado do Fôlego fez o Chromium abortar ao criar
`SingletonSocket`. O lançador do PhaseZero usa temporários privados em
disco em `~/.cache/phasezero/antigravity-tmp`. Após a correção, a janela abriu
no KDE/Wayland e o processo `language_server` do App estabeleceu a conexão
loopback com o serviço ai-memory em `127.0.0.1:49374`.

O Fôlego serializou a transferência e a importação, com pico estimado de
384 MiB de RAM e 1756 MiB de disco. A raiz compartilhada atingiu o limite
de 256 temporários. Foi reutilizada a raiz persistente já registrada para
o PhaseZero em `~/.cache/phasezero-memory-build/tmp/folego-jobs`. Nenhum
temporário de outra tarefa foi removido.

Após o OAuth, as duas rodadas `PZ-AGY-REAL-01` e `PZ-AGY-REAL-02`
executaram `ai-memory/memory_read_page` em `default/misael-art-phase-zero`.
As duas respostas retornaram o título esperado. O UUID nativo da conversa
correlacionou a transcrição com os registros de `session-start`,
`user-prompt`, `pre-tool-use`, `post-tool-use` e `stop`. As rodadas
ocorreram na mesma conversa avulsa, sem pasta de trabalho, e os hooks
foram atribuídos a `scratch`. Atribuição ao PhaseZero requer uma nova
conversa no projeto local, iniciado em modo `Local`.
O `pz` instalado pelo release 1.22.16 não oferece esse fluxo. Use a entrada
do checkout durante a validação. Alterações locais preservadas na branch
de trabalho, com a integração seletiva `wire-agent` já presente no
checkout. Publicação pendente junto do aceite real.

### Jornada na Central de Controle

**IA & Dev → Ver Antigravity** e a busca em **Aplicativos** abrem o mesmo
detalhe. Uma ação principal acompanha o estado observado: baixar pelo
navegador, importar o arquivo local, preparar ai-memory, configurar a
integração, reparar o atalho ou abrir. A tela mostra versão, estado do
arquivo e configuração de memória sem inferir sessão Google. O preview
confere a disponibilidade do pacote selecionado antes da confirmação; a
importação confere o CRC32C.

Validação no Steam Deck com Qt offscreen, tema escuro 1280×800 usando o
estado real do gerenciador e tema claro 800×600 com download pendente
simulado. Os botões ficaram no viewport sem rolagem horizontal. A suíte
ampla passou em 106 casos e registrou três falhas ligadas ao OpenCode na
árvore local. O lote final passou em sete testes focados e no teste shell
do gerenciador de desktops. O ambiente de desenvolvimento exclusivo do PhaseZero
estava ausente, então foi usado o Python 3.14.7 e PySide6 6.12.0 do
ambiente gerenciado do Fôlego. A página nova foi exercitada no checkout.

## Coexistência com instalações existentes e identidade visual — 24/11/2026

Auditoria item a item no host `deck` (Manjaro/BigLinux, Steam Deck, pt-BR),
sem instalar pacotes nem aplicar perfis. Achados e correções:

- Catálogo (84 itens): sondas dependiam de mensagens em inglês; em pt-BR 71
  itens ficavam "desconhecido". `LC_ALL=C` nas sondas. Presença externa
  (`provides`, Flatpak de sistema, binário vivo) via `Provider.external` /
  `external_binaries`; plano marca "já instalado fora do PhaseZero" e não
  instala; remoção segue exigindo histórico próprio. Neste host: keepassxc
  (embutido em `bigcontrolcenter-base`) e Brave (`brave-browser`). O wrapper
  `/usr/local/bin/code` do BigLinux aponta para `/usr/bin/code` inexistente e
  não conta como instalação.
- Resolvedor único `linux/capabilities/presence.py` + `equivalents.json`,
  usado por `pz_run_profile`, `pz_pkg_install` e `pz_app_already_installed`
  (este existia sem chamadas). Perfis deixam de instalar `retroarch` sobre o
  Flatpak, `keepassxc` com conflito de arquivo etc. `PZ_ALLOW_DUPLICATE=1`
  mantém a saída explícita.
- Claude Desktop/Qwen: instalação alheia (aqui `~/.local/opt/claude-desktop`
  + `com.anthropic.Claude.desktop` de outro projeto) vira `externalInstall` e
  a UI esconde Instalar/Atualizar.
- Emulação: `PZ_APPLICATIONS_DIR` era sobrescrito por `desktop.sh` (AppImages
  no diretório do menu) → `desktop.sh` usa `PZ_DESKTOP_ENTRIES_DIR`. Guard de
  instalação alheia, link que não apaga arquivo real, links de chaves do
  usuário preservados, AppImage pela arquitetura do host (EmuDeck 2.7.1
  oferecia arm64 primeiro).
- Codex antigo: `codex update` em vez de npm paralelo; link só se já era nosso.
- MCP: registro de posse `ai-mcp-owned.json`; repair não apaga homônimos do
  usuário; escrita preserva symlink. Claude Code via `claude mcp add-json
  --scope user` (caminho antigo nunca era lido); Cursor em `~/.cursor/mcp.json`.
- Hooks Claude com `$VAR` não são mais podados como órfãos.
- Desempenho: `pz capabilities status` lia pacman/Flatpak item a item (~8 s, limite da UI 15 s); agora lê o banco uma vez (~0,2 s). `verify-removal` ignora cópia de outro canal.
- Boot: entrada NVRAM recriada por número (antes acumulava a cada execução);
  remoção do rEFInd usava ESP vazio; desinstalador lista todos os itens.
- Links: 181 URLs verificadas. Corrigidos repositórios de plugins Decky/temas
  e documentação do watcher. `unlimited-ai-proxy` saiu (upstream 404). Citron
  sem fonte oficial alcançável (domínio sem DNS, espelho GitHub HTTP 451):
  mensagem explícita, nada instalado. Eden v0.2.1 é a release atual.
- Visual: tokens claro/escuro grafite + teal (contraste AA verificado), ícone
  Ø e 37 ícones embutidos refeitos; os antigos tinham `{muted}`/`{accent}`
  literais e apareciam pretos.

Validação no host (Python 3.14.7/pytest do ambiente já provisionado do
Fôlego, HOME/XDG isolados, TMPDIR em disco): suíte Python completa em blocos
com pausa térmica (>85 °C) — 1.794 passaram, 0 falhas após corrigir o stub
`pacman -T` do `conftest.py`; `tests/test_coexistence.py` novo. Shell:
linux-ai-claude/codex/codexbar/desktop/proxies, linux-boot-recovery,
linux-emulation*, linux-iso-boot, linux-qwen-desktop, linux-shortcuts,
linux-steamdeck-desktop-services, linux-audit-doctor, linux-doctor e parte MCP
de linux-ai verdes. Dry-run real de `safe-base`/`emulation-linux` pulou
keepassxc e retroarch. Pré-existentes e não corrigidos
aqui: `tests/linux-emulation-shared.sh` (cache de capas do Dolphin) e o passo
OMO de `tests/linux-ai.sh` (host sem node/npm). Teardown do pytest com Qt
offscreen ocasionalmente encerra com SIGSEGV após todos passarem, também no
baseline. Não homologado: instalação real de pacotes/Flatpak, escrita em
NVRAM/GRUB e cliente Claude Code lendo MCP (exigem admin ou alteram o host).

## Preferência de microfone após deriva de perfil — 06/11/2026

Código `154225b3e4b7dcf4a21331e297eefe893a08b588` na branch de
continuidade. O watcher PhaseZero capturava o áudio a cada três segundos; um
`pro-audio` com `Int Mic`/`DMIC Enable` desligado podia substituir o snapshot
`HiFi (Mic, Speaker)` antes de o Fôlego reparar. Agora, quando a entrada padrão
continua `mic-biglinux`, essa captura falha e preserva a referência interna;
o próximo ciclo reconcilia. Headset indisponível também não substitui a
referência. Microfone externo padrão e Pro Audio com ambos os controles ligados
continuam ajustes capturáveis. Contrato em
[steamdeck-kde-input-v1.md](../roadmaps/steamdeck-kde-input-v1.md).

Validação: 27 casos de `tests/test_desktop_session.py` passaram em HOME/XDG e
temporários privados em disco com Python 3.14.7/pytest já provisionados pelo
Fôlego. O wrapper PhaseZero `doctor --profile core` recusou o venv ausente;
nenhuma instalação privilegiada foi feita. No host, serviço próprio reiniciado
uma vez, `active/running` PID 307531; sem jogo/lease, perfil salvo interno,
fonte padrão `mic-biglinux`, nenhuma fonte de headset salva. O Fôlego mantém
as duas referências saudáveis, zero tentativas e disjuntor vazio. Não houve
troca artificial do perfil ou teste do efeito no hardware falho. Alterações
preexistentes de `AGENTS.md`, deste handoff e o script de touch não integram
este incremento. Commits de código e handoff estão na branch registrada,
SHA remoto `09c99430f63d2fc676b5b4340cf8e3ef2178bc03`. PR #132 draft:
o diff inclui commits anteriores dessa branch ainda fora da `main`. Uma
branch isolada foi preparada sem novo checkout, mas a guarda de push recusou
publicá-la fora da continuidade registrada; o bloqueio não foi contornado.
CI do PR estava em andamento na última consulta; não há merge/release.

## Integração manual de entrada — 30/10/2026

Correção posterior após teste do operador sem dock: pedir senha sem teclado
utilizável bloqueava o reparo. `recover-touch`/`persist-touch` agora só pedem
privilégio após confirmar o painel nativo visível. Mantêm modo 2 temporário
durante a autenticação, reabrem o painel ao mudar o foco para outro cliente de
texto e restauram o modo anterior (0 retorna a 1). Não recebem nem registram
senha. `keyboard-mode.lock` serializa essa janela explícita com a política
normal; o watcher cede enquanto a trava está ocupada. Não há mudança permanente
para abertura automática por mouse/trackpad. Timeout continua incerto.
`tests/test_desktop_session.py`: **22 passed em 7,57 s**, ambiente compatível
isolado, incluindo ausência de teclado sem root, troca de foco, cancelamento e
timeout com restauração. Não certifica digitação na autenticação física sem dock.
O serviço residente precisa carregar essa revisão para respeitar a trava.
Espera de até um segundo pelo painel evita confundir ativação assíncrona com
ausência; repetição final do mesmo foco: **22 passed em 6,37 s**. Serviço próprio
recarregado para a coordenação; autenticação física sem dock segue pendente.

Base `bdbfed30bf5bef0a523d8246ff5057e2b24829be`, mesma branch/PR #129.
O incidente do Fôlego exigiu separar solicitação manual de entrada da
reconciliação geral: `desktop_session.py reconcile-input` executa somente
`protect_input`, retorna schema 1/escopo `input` e erros explícitos. Não chama
restauração/captura de áudio, modo do teclado ou Steam. Watcher inalterado.
Fôlego verifica lease/jogo/pendências, identidade e hash antes da chamada e
confere o resultado no compositor. API não concede exclusividade global.

Validação local: `tests/test_desktop_session.py`, **19 passed em 7,11 s**,
incluindo dois casos de separação de escopo/erro. Python 3.14.7 + pytest
emprestados do ambiente gerenciado já existente do Fôlego, HOME/XDG/TMPDIR
privados em disco; nenhum efeito no host como fixture. O `doctor --profile core`
do wrapper PhaseZero recusou o venv core ausente/incompleto; não houve instalação
global nem promoção desse teste focal a gate completo do PhaseZero. Evidência
privada no lote `run-accessibility-incident-20261030/phasezero-qa` do Fôlego.
CI da base já apresentava falha `shell-lint (0.9.0)` e Pester em andamento;
essa falha não foi contornada por alteração de regras. Login físico, teclado,
toque e áudio continuam exigindo aceite próprio; sem merge/release.

## Ponto de partida e limite da prova

`main` auditada em `ddadd6de4fc5a0b8933c2d312e2f8a6dd7f1aff3`; release beta `v1.22.11` aponta ao mesmo SHA. [Auditoria versionada](../audits/status-20261024/README.md) contém evidências, capturas, lacunas e critérios de aceite. Clone de `main` basta para começar desenvolvimento da base publicada. Para continuar WIP sem acesso ao cartão, usar o resgate privado verificado abaixo. GitHub **não contém** contas, tokens, VM guest, dados de Homelab nem configuração do host.

Este wrapper/handoff está na branch `codex/clean-host-dev-bootstrap`, [PR #129](https://github.com/Misael-art/phase-zero/pull/129), até merge. Em host novo, após clone de `main`, execute `git fetch origin codex/clean-host-dev-bootstrap` e `git switch --track origin/codex/clean-host-dev-bootstrap` antes de usar os comandos abaixo. Se usar ZIP sem Git, baixe o ZIP **dessa branch**. Após merge, `main` passa a incluir o wrapper.

Não interpretar CI/fixture verde como homologação física de conta, proxy, VM ou segundo host. Nenhum instalador do produto, VM, container ou serviço deve iniciar no bootstrap de desenvolvimento.

## Resgate remoto do trabalho local, sem cartão

Em 2026-10-24, WIP de código dos 18 worktrees foi copiado para o repositório GitHub **privado** [`Misael-art/phase-zero-continuity-20261024`](https://github.com/Misael-art/phase-zero-continuity-20261024), release [`rescue-20261024`](https://github.com/Misael-art/phase-zero-continuity-20261024/releases/tag/rescue-20261024). Requer login na conta GitHub autorizada. Inclui bundle/gitdir, quatro patches, dois arquivos de untracked selecionados, manifestos e instruções de restauração. O tar de 107642880 bytes tem SHA-256 `6b24e25ad4b7824aa81adfea305087db699c0a8f5b74189b3355de1b32200a80`; upload e download remoto foram conferidos por hash. O resgate foi varrido com Gitleaks 8.18.4 sem achados, prova limitada ao conteúdo varrido.

Asset adicional `phasezero-additional-wip-20261024.tar.gz` (SHA-256 `e0a353d41fb42b0e56b1d8fcddd66dc174c333b8593598417c5d6c3dd96ecd73`) guarda quatro patches de stash antigos e código avulso do snapshot `pz-wip-preserved-20260924-pr102`. Exclui expressamente `.mimosa/` e `uber-defesa-privada/`. Gitleaks 8.18.4 no conteúdo extraído: zero achados. Restaurar somente após inspeção; não pressupor que o material antigo ainda se aplica ao HEAD atual.

No host novo, instalar `gh` pelo gerenciador de pacotes oficial ou baixar os dois assets pelo navegador já autenticado. Com `gh`, executar em diretório separado do clone:

```bash
gh auth login
gh release download rescue-20261024 -R Misael-art/phase-zero-continuity-20261024 -D phasezero-rescue
cd phasezero-rescue
sha256sum -c phasezero-code-rescue-20261024.SHA256SUMS
sha256sum -c phasezero-additional-wip-20261024.SHA256SUMS
mkdir extracted
tar -xf phasezero-code-rescue-20261024.tar -C extracted
mkdir additional
tar -xzf phasezero-additional-wip-20261024.tar.gz -C additional
```

No Windows, conferir SHA-256 via `Get-FileHash` ou Git Bash. Ler README do repositório privado e manifestos extraídos antes de restaurar. Inspecionar bundle e patches antes de aplicar no checkout canônico registrado; não recriar worktrees nem aplicar WIP sem revisão. O resgate **não** inclui `.mimosa/`, `uber-defesa-privada/`, VMs/ISOs, credenciais, sessões, ai-memory ou estado de serviços. Essas partes não podem ser reconstruídas só com GitHub. Windows VM local foi declarada descartável pelo operador.

## Primeiro uso, Arch / Manjaro / BigLinux

Necessário: rede e Bash/pacman do sistema base. Se Git ausente, obter o código pelo ZIP do GitHub via navegador ou instalar apenas Git pelo gerenciador da distro; `git clone` não pode preceder a instalação de Git. Após checkout:

```bash
git clone https://github.com/Misael-art/phase-zero.git PhaseZero
cd PhaseZero
git fetch origin codex/clean-host-dev-bootstrap
git switch --track origin/codex/clean-host-dev-bootstrap
bash tools/dev-bootstrap.sh plan --profile ui
bash tools/dev-bootstrap.sh install --profile ui --yes
bash tools/dev-bootstrap.sh doctor --profile ui
```

`plan` e `doctor` somente leem. `install --yes` instala pacotes mínimos com `phasezero-admin`, `bigsudo` real ou `pkexec`; num Arch mínimo sem esses três, usa `su` interativo com a lista fixa de pacotes. Root bloqueado ou ausência de TTY impede esse primeiro passo; habilitar polkit/bridge pelo administrador e repetir. Evita `pacman -Sy` isolado, recusa upgrades pendentes, root direto, pouca RAM/disco e prefixo temporário. Instala pip **somente em venv de usuário** sob `${XDG_DATA_HOME:-~/.local/share}/phasezero-dev/`; `core` é menor, `ui` adiciona PySide6/Xvfb/qemu-img para testes UI/VM em fixture. Não instala Docker, serviço, modelo, guest ou workload. O instalador mostra caminho do venv anterior para rollback; não apaga automaticamente versões antigas. Para reverter, remover apenas o link `venv-core` ou `venv-ui` e apontá-lo ao venv anterior, após verificar o destino. Pacotes do sistema instalados pelo pacman exigem revisão individual antes de remover.

Antes de testes longos, reservar temporários persistentes do usuário, **uma variável por export**:

```bash
export TMPDIR="${XDG_CACHE_HOME:-$HOME/.cache}/phasezero-dev/tmp"
mkdir -p "$TMPDIR"
export PYTEST_DEBUG_TEMPROOT="$TMPDIR/pytest"
mkdir -p "$PYTEST_DEBUG_TEMPROOT"
"${XDG_DATA_HOME:-$HOME/.local/share}/phasezero-dev/venv-ui/bin/python" -m pytest tests/test_product_inventory.py tests/test_accounts_page.py -q
```

Se o checkout veio de ZIP, rode `git init/remote/fetch` ou clone após o wrapper instalar Git; use o checkout Git para commits. Nunca executar `pip install` global nem misturar HOME isolado com XDG de produção. Para automações, cada atribuição `export HOME`, `export XDG_CONFIG_HOME`, `export XDG_DATA_HOME`, `export XDG_STATE_HOME` fica em linha separada.

## Primeiro uso, Windows

PowerShell 5.1 do sistema base. Se Git ausente, baixar o ZIP do repositório pelo navegador/PowerShell e expandir com `Expand-Archive`; o wrapper instala Git e Python para o clone definitivo. Em PowerShell no diretório extraído:

```powershell
.\tools\dev-bootstrap.ps1 -Action Plan -Profile Ui
.\tools\dev-bootstrap.ps1 -Action Install -Profile Ui -Yes
.\tools\dev-bootstrap.ps1 -Action Doctor -Profile Ui
.\tools\dev-bootstrap.ps1 -Action PythonPath -Profile Ui
```

Instala Git/Python pelo winget; caso winget falte, tenta o App Installer oficial da Microsoft e falha com motivo se a plataforma não permitir. Perfil `Ui` adiciona Pester/PSScriptAnalyzer ao **usuário atual**. Venv fica em `%LOCALAPPDATA%\PhaseZero\dev`; dois slots fixos limitam uso de disco, e o arquivo ponteiro seleciona apenas o slot validado. O outro slot preserva a versão anterior para rollback. Abrir terminal novo se PATH ainda não refletir Git/Python. `Install -Yes` pode solicitar elevação do instalador Git/winget; nunca cria sudo sem senha ou serviço PhaseZero.

## Fluxo de desenvolvimento limpo

1. Verificar `git status`, `git fetch origin`, SHA/tag, PRs e CI. Reutilizar checkout canônico e branch/PR de continuidade registrados. Preservar alterações locais alheias; não criar clones/worktrees. Não trabalhar em `/tmp`/`XDG_RUNTIME_DIR`.
2. Ler `AGENTS.md`, roadmap da área e esta auditoria. Reproduzir defeito e rodar baseline de testes afetados antes de editar. Separar mudanças por contrato e adicionar teste de regressão que observe efeito real, sem espelhar implementação.
3. Rodar validações locais com HOME/XDG sandboxados, temporários fora de `/run/user`, recursos monitorados. Sem VM física/boot, Docker real, login, pacote de produto ou alteração de serviço no host de desenvolvimento. Para gates físicos, usar host descartável/operação agendada, evidência antes/depois e rollback.
4. `git diff --check`, ShellCheck/Bash syntax ou Parser/Pester, pytest focal e CI. Revisar segredos e destinos de escrita. Commit pequeno, push, PR com SHA/base, prova, limites e próximo passo. Não promover release por suíte parcial.

## Fila de trabalho, ordem e aceite

| Prioridade | Frente | Ação concreta | Aceite necessário |
|---|---|---|---|
| P0 | Preservação | Recuperar resgate privado, conferir WIP Bonsai/WinVM, revisar segredos e publicar commits pertinentes em PRs próprios. | Hash remoto do tar, manifestos, bundle/patches revisados no checkout canônico e testes específicos antes de cada PR. Estado privado do host permanece fora do resgate. |
| P0 | IA/Contas | PXA-006/008/009: provar sessão/cota reais; grant vinculado a consumidor **e requisição**; fallback pago bloqueado. | G3 no provedor real, logs sem segredo e teste negativo de consumidor sem grant. Gateway saudável ≠ cada provider pronto. |
| P0 | WinVM | Integrar #114 antes de #116; revisar WIP de integridade esparsa. Não reusar guest apagado. | G2 Windows descartável: first boot, OVMF/TPM, QGA/rede, boot direto, tela/resolução, GPU fallback; ledger de RAM/disco e rollback. |
| P1 | ChatGPT Web | Integrar #117 antes de #122, com escopo/grants e recuperação após reboot. | Prova real read/write somente dentro da autorização, revogação e ausência de fallback indevido. Full ainda não certificado. |
| P1 | DeepSeek | #126 antes de #127. Manter experimental até conta real. | Login, inferência, cota/custo, cancelamento e rollback com conta própria; sem uso pago implícito. |
| P1 | Homelab | PZ-AUD-009/010/013: consistência DB↔anexos, restore, SSH onboarding em segundo host. | Backup/restore real em host descartável e primeiro acesso guiado; testes Docker locais não bastam. |
| P1 | UX | Jornada objetivo → app/perfil → conta/permissão → executar/abrir; ação principal única, próximo passo e estado funcional. | 800×600/1280×800, escala 100/150/200%, teclado/touch/leitor de tela e G4 com cinco participantes. |
| P1 | Entrega | Resolver #115 conflitante, #63 CI vermelho; alinhar README stable/beta e `pz ai help`. | CI exigida verde, canal de release explícito e help útil; release só após gates aplicáveis. |

Roadmaps de referência: [apps/IA/contas](../roadmaps/apps-dev-ai-accounts-v1.md), [remediação](../roadmaps/rev-remediation-v1.md), [WinVM](../roadmaps/winvm-boot-resilience-v1.md), [Homelab](../roadmaps/homelab-v1.15.1-remediation.md). Revalidar estados dos PRs ao iniciar; tabela é snapshot de 2026-10-24.

## Verificação desta entrega

- Arch atual: `plan` sem escrita; `install` exige `--yes`; `doctor` falha com venv ausente. Instalação real do perfil `core` em prefixo isolado, seguida por `doctor`, `pip check` e 29 testes (`test_product_inventory`, `test_profile_packages`) passou. Prefixo de fixture removido após teste. Nenhum pacman/serviço/VM/boot tocado.
- Bash syntax, ShellCheck, YAML parse e `git diff --check` verdes. CI inclui contrato hermético de prévia e criação real de venv em container Arch descartável; execução remota deve ser conferida no PR.
- Parser PowerShell 7.6 e Pester 6 local passaram (2/2: prévia sem mutação, instalação exige consentimento). Windows não foi executado neste host Linux; Parser/Pester 3.4 do job Windows são o gate de CI, e teste físico em Windows limpo permanece aberto.
- Diff textual revisado por padrões de segredo; `gitleaks` local indisponível. O job remoto `security-secret-scan` precisa passar antes de merge. Captura de Contas revisada visualmente: estado vazio, sem identidade ou token.
- Cartão de continuidade: `checks/verify_continuity.py` passou novamente em 2026-10-24, validando 18 worktrees, bundle, patches, untracked, gitdir e pacote; `sha256sum -c checks/SHA256SUMS` também passou para todas as 41 entradas. Isso prova integridade da cópia atual, **não** redundância física. O novo PR está no GitHub, fora do bundle anterior; buscar branch remota para obtê-lo.
- Um primeiro pytest local falhou porque o diretório de `PYTEST_DEBUG_TEMPROOT` definido manualmente ainda não existia; após `mkdir -p` conforme o exemplo acima, 29/29 passaram. Não tratar esse erro de preparação do teste como bug do produto.

## Handoff obrigatório ao encerrar próxima frente

Usar formato do roadmap Homelab: objetivo, IDs, branch/worktree, HEAD inicial/final, arquivos, commits, testes/resultados, CI/PR, estado do host antes/depois, segredos verificados, limitações/riscos, bloqueios reais e próximo passo **exato**. Dizer `fixture`, `CI` ou `host físico` em cada evidência. Nunca marcar gate físico como concluído por captura ou mock.

## Recuperação organizada — 2026-10-26

Raiz única neste host: `/home/misael/Projects/PhaseZero`, base `808108a9e4b9de528f5056b1715cf8cb21ed42dc`. Perfil UI preparado pelo wrapper e doctor aprovado; 42 testes de inventário/Contas passaram em Qt offscreen. Os dois resgates privados foram baixados e conferidos pelos hashes publicados. Histórico de 18 pontas preservado em refs locais de recuperação, sem recriar worktrees; patches conservados para revisão, três não aplicam diretamente à continuidade. Nenhum WIP foi mesclado nem serviço/VM/conta foi homologado. Próximo passo: revisar WIP por contrato e respeitar dependências dos PRs, usando o mesmo checkout.

## Correções de quota, atualizações e controles IA — 2026-11-01

Objetivo/IDs: corrigir seis defeitos confirmados e inconsistências de observação,
PXA-006/009. Owner: adaptadores IA e UI nativa. Raiz única
`/home/misael/Projects/PhaseZero`, branch `codex/clean-host-dev-bootstrap`, PR #129.
HEAD inicial `a2fb4ab49bf237ab0194d2a134d1de35539118f9`; commit de implementação
`72c81569b0469d38fa077b0c4c2fb7b53e6e61a3`; commit deste handoff identificável
por `git log -1 -- docs/handoff/clean-host-development-20261024.md`.

Arquivos: `linux/ai/quota_meter.py`, novo `quota_tray.py`, `desktop-apps.sh`,
`linux/pz`, `linux/ui_native/pages/ai_dev.py`; regressões em `test_quota_meter.py`,
novo `test_quota_tray.py`, `test_ai_quota_card.py`, `linux-ai-desktop.sh`.
README separa stable/beta; roadmap Apps/IA registra maturidade, dependências e aceite.
Instruções antigas deste handoff passam a usar checkout único.

Corrigido: cache Claude antes era compartilhado por TTL, reset passado inventava 100%,
callbacks liberavam controles, coleta HTTP bloqueava Qt, disable-updates descartava erro,
e aliases de ajuda IA não existiam. Cache agora considera credencial/conta/organização,
expiração e logout; dados vencidos/falhas ficam desconhecidos. Coleta tem processo único,
prazo global e encerramento; respostas de outra conta são descartadas. UI mantém trava
recebida e não transforma instalação/versão desconhecida em ausência/sucesso. Atualizações
exigem estado confirmado; ajuda reutiliza tabela CLI sem serviços.

**Fixture no host `misael-jupiter`, BigLinux/Manjaro:** doctor UI aprovado no ambiente
provisionado `/home/misael/.local/share/phasezero-dev/venv-ui`. Rodada final com fontes
congeladas, HOME/XDG privados, TMPDIR/PYTEST_DEBUG_TEMPROOT persistentes e Qt offscreen:
**149 passed em 124,43 s**:

```bash
QT_QPA_PLATFORM=offscreen /home/misael/.local/share/phasezero-dev/venv-ui/bin/python -m pytest \
  tests/test_quota_meter.py tests/test_quota_tray.py tests/test_ai_quota_card.py \
  tests/test_product_inventory.py tests/test_status_contract.py \
  tests/test_product_status_loader.py tests/test_catalog_visibility.py \
  tests/test_chatgpt_web_card.py -q
```

`bash tests/linux-ai-desktop.sh`: passou, incluindo systemctl stub com falha, ausência,
desabilitado, ainda ativo e repetição. Bash syntax, ShellCheck dos scripts alterados,
compilação Python e `git diff --check`: passaram. Caminho oficial `linux/pz ai quota status
--json` executado com rollout privado no host: observação vencida→desconhecido;
nova observação→5% restante, sem rede/conta/serviço. Primeiro preparo dessa fixture usou
CODEX_HOME fora do HOME canônico e não encontrou conta; corrigido para HOME/.codex,
respeitando o adaptador de perfis existente, sem mudar o produto.

Duas rodadas anteriores não são baseline válido: comandos Bash liam `linux/pz` enquanto
arquivo era regravado, produzindo erro transitório de sintaxe após JSON (130 e 142 testes
passaram, respectivamente). A rodada final congelada acima passou integralmente.
Sem gates desativados. Suites sequenciais, sem instalação, elevação, serviço, VM ou boot.
`linux/repairs/reparo-touch-auto.sh` alheio continua untracked e preservado.

**CI/PR:** checks da base observados verdes (jobs opcionais skipped). PR #129 reutilizado;
checks do novo SHA devem ser consultados após push e antes de merge. Sem merge/release/deploy.
Revisão local de diff, tamanhos (<10 MiB cada) e padrões de segredo sem achados;
Gitleaks local ausente, portanto scan remoto continua necessário. Nenhuma credencial real
usada nos testes adicionados. Memória histórica solicitada retornou 404 e busca exata vazia;
memória relacionada consultada via CLI disponível (MCP não exposto), aprendizado registrado
em `notes/phasezero-quota-cache-tray-fixes-20261101.md`.

**Alvo real/pêndencias:** nenhum aceite G2/G3/G4 novo. Bandeja do compositor real, duas contas
reais, Windows limpo, boot/display, Homelab remoto e usabilidade continuam pendentes;
fixtures Qt/CLI não os homologam. Grants 9Router continuam bloqueados até upstream vincular
conta/consumidor/requisição, com teste negativo e sem fallback pago. ADR 0005 preservada.
Próximo passo exato: conferir CI no SHA remoto; depois, com operador/ambiente descartável
autorizados, executar matriz conta A→B→logout→expiração→offline, comparar quota/plano com
origem oficial e verificar interação/fechamento da bandeja sob coleta lenta simulada.

## Release beta solicitada — 2026-11-01

Operador autorizou release e push após correções. `packaging/release.sh 1.22.12
--channel beta` preparou commit `5731c5cc5fcff3ae072fb82d4da6b765db3c78d8` e tag anotada
local `v1.22.12`, atualizando metadados oficiais de versão/pacotes. Branch de continuidade
foi enviada e SHA remoto confirmado. Três testes de canal passaram; diff do bump e
`git diff --check` aprovados. Código funcional conserva validação anterior de 149 testes.

**Bloqueio real:** push da tag recusado pelo hook central
`/home/misael/Projects/.workspace/hooks/pre-push` → `workspace.py:208`:
“criação, exclusão ou destino de branch fora da continuidade registrada”. O guard aceita
somente atualização da branch registrada; não possui exceção de release para refs/tags.
Nenhuma alteração no guard, bypass, API alternativa de criação da tag, merge ou mudança
nas tags anteriores foi executada. Tag nova permanece apenas local. Workflow de release
não iniciou; não existem novos artefatos publicados. CI do SHA de release ainda precisa
concluir verde, sem allow_red_ci.

Próximo passo exato: operador liberar `refs/tags/v1.22.12` no mecanismo central de
continuidade para este repositório/SHA; então `git push origin v1.22.12` pelo fluxo normal.
Workflow oficial valida CI exata e constrói/publica beta com checksums. Conferir assets,
digests e notas; não promover stable nem instalar pacote no host por esta autorização.


## Revisão independente e integração DeepSeek Harness — 2026-11-01

Objetivo: conferir correções anteriores e estruturar o Harness oficial no mesmo fluxo
de instalação, catálogo, contas e UI. IDs: seis defeitos de quota/desktop/help,
PXA-006/009 e DSH-001..010. Checkout único `/home/misael/Projects/PhaseZero`;
branch `codex/clean-host-dev-bootstrap`, PR #129.
HEAD inicial `53d62e2d14f7edafe5cefea77f46fb0a7dca5cc0`;
HEAD final de implementação `93684352e078cbcc39df6f7ddf24c429dc85ef05`.

**Resultado da revisão:** seis defeitos anteriores passaram em reprodução/regressão.
Baseline independente: 149 testes e suíte shell desktop. Plano amplo continua parcial:
contas reais, bandeja do compositor, Windows limpo, boot/display, Homelab e G4
permanecem gates próprios. Inferência 9Router continua bloqueada; ADR 0005 preservada.

**Implementação:** PR #127 (`336abb7d`) consultado e portado seletivamente, sem
merge nem novo checkout. Catálogo/inventário, manager Linux, adapter Windows, pins,
lock/SBOM e ficha nativa próprios do Harness. Ficha oferece instalação, rota conta/API,
pasta/porta com prévia vinculada, abrir/parar/verificar/atualizar estado; avançado
oferece plano, atualização fixada e remoção. Contas navega para a mesma ficha.
Correções adicionais: arquivos de runtime verificados, diagnóstico parcial honesto,
troca de porta exige parada, erro JSON para porta inválida, encerramento Linux limpa
grupo próprio, falha de ativação não deixa candidato órfão. Metadados agora entram
em todas receitas Linux, além do Arch. Status UI de quota recebe orçamento de 40 s.
Resumo técnico completo em `docs/roadmaps/deepseek-harness-implementation-handoff.md`.

**Testes no host:** 257 testes afetados passaram em 107,28 s; refinamentos finais
retestados em 134 testes UI/contas/catálogo/loader e 45 manager/inventário, todos verdes.
`packaging/install-root-smoke.sh`, `tests/linux-ai-desktop.sh`, Bash/ShellCheck,
parser PowerShell de três arquivos e PSScriptAnalyzer dos adapters Windows passaram.
Leitura do CLI PowerShell no Linux não criou raiz de runtime. Scanner local Gitleaks
ausente; padrões locais e hook de commit não encontraram achados; scanner CI permanece
gate remoto. Novo arquivo máximo 674686 bytes. Sem segredos reais em fixtures.

**Pacote:** arquivo de fontes do commit 93684352 usado como insumo descartável do
builder Debian oficial; pacote extraído em raiz de teste, sem instalação no host.
CLI extraído respondeu `not-installed` e `quota=unknown` sem criar DSH_HOME;
pins/package/lock/SBOM conferidos byte a byte.
SHA-256 do .deb de fixture:
`729ea448c787cf5491f54e45eddeb630861203e5c52e0a6f90ce7fc3f0d4fbf1`.
Esse .deb é evidência local regenerável, não artefato da release pública 1.22.12.

**UI:** Xvfb próprio, dark/light, 100/150/200%, 800×600/1280×800, navegação por
teclado, ausência de overflow e alvo real de ponteiro passaram. Botão principal
reusa estilo do produto. Capturas e receipt de validação ficam em
`~/.cache/phasezero-dev/evidence/deepseek-harness-20261101.BENSJwrK/`.
Fixture/screenshot não certifica conta, acessibilidade física ou sessão autenticada.

**Estado/continuidade:** Node/Harness reais não foram instalados/iniciados no host;
nenhuma conta, inferência paga, serviço real, VM, boot ou sessão KDE alterados.
Pins npm/Node revalidados nas origens oficiais sem baixar runtime. PR #126/#127,
main e tags preservados. Código novo posterior à tag é incremento ainda sem release.
Arquivo alheio `linux/repairs/reparo-touch-auto.sh` e acréscimo prévio de 27 linhas
neste handoff foram preservados fora deste commit. Fontes protegidas por commit;
fixtures próprias regeneráveis serão removidas após fechamento.

**CI/PR e próximo passo:** enviar implementação/handoff à continuidade e conferir
SHA remoto/checks do PR #129; jobs novos Arch/Windows fazem instalação limpa em
runners descartáveis. Depois, sob ambiente e conta autorizados, provar login/reabertura,
identidade/cota e sandbox real antes de promover Experimental. Sem merge, deploy,
instalação de produto no host ou nova release nesta tarefa.


## ai-memory: instalação real e portabilidade criptografada — 2026-11-01

Implementação `37448e62556b3257776f7c7450b0c5f7c25718c9`, mesma branch/PR #129.
Relatório e contrato: `docs/roadmaps/ai-memory-portability-v1.md`.

**Host Linux:** ai-memory 1.31.1 → 3.3.1 instalado, companion oficial compilado
com fonte/pins verificados; serviço ativo em loopback/API, MCP/hooks reparados.
Migração ensaiada preservou contagens e hashes de todos os campos originais.
Snapshots anteriores protegidos em estado privado, fora do Git.

Runtime PhaseZero de usuário instalado pelo script oficial a partir de arquivo
imutável daquele commit; CLI, UI, desktop entry e pins presentes. Instalação
ensaiada antes em HOME isolado. Não incluiu alterações alheias do checkout.
Timer de 15 minutos e watcher de mídia habilitados; units apontam para runtime
estável `~/.local/share/phasezero/current`, não checkout. Oneshot real terminou
`Result=success`, status 0, sincronização GitHub em dia. Backup completo diário,
retenção de sete snapshots por host. Destino dedicado privado, conteúdo remoto
criptografado; 133 arquivos retornaram e passaram inventário/hash. Asset completo
enviado com digest/tamanho confirmados; download integral remoto não realizado
por exceder limite manual de 70 MB. Restauração completa provada com fixture local.

**Validação:** rodada ampla 156 pytest; últimos refinamentos 75 pytest (conjuntos
sobrepostos), incluindo binário/companion nativos em duas instâncias descartáveis,
conflito e restauração com SQLite íntegro. Bash ai/backup/grant-gate, ShellCheck,
installed-root smoke, parsing/analyzer PowerShell e três contratos Pester passaram.
Suite legada ai-tools não executável com módulo Pester Linux disponível; Windows
nativo permanece gate. Qt/Xvfb claro/escuro, duas dimensões, escalas 100/150/200%
(24 combinações) com teclado/ponteiro passaram; launcher oficial abriu no desktop.

**Limites:** exportação da chave depende de senha escolhida localmente pelo
operador. Dois hosts físicos, USB/SD com retirada abrupta, Windows/WPF/tasks e
acessibilidade física continuam pendentes. Sem merge, nova release, VM, boot ou
inferência paga. Evidências privadas identificadas no cache
`phasezero-dev/ai-memory-implementation`; rollback em `phasezero/ai-portability`
e `phasezero/ai/memory-upgrades`. Aprendizado registrado pela CLI nativa no
projeto resolvido pelo remoto, sem duplicar escopo pelo nome da pasta.

Alterações anteriores deste handoff (+27 linhas) e script touch alheio preservados
fora do incremento. Próximo passo: conferir checks do SHA final do PR #129,
exportar recuperação local e executar gates físicos antes de ampliar homologação.


## Eficiência dos agentes — implementação e instalação 2026-11-01

Base `faec0240`; implementação `ef98f6f69e440b319c64f28e3971f67cdb91ab8d`.
Mesma raiz/branch/PR #129. Contrato completo, IDs ECO-001..010, operação,
fontes, schema A/B e limites: `docs/roadmaps/ai-token-economy-v1.md`.

**Entrega:** owner Python único para perfis por projeto/agente; Padrão essencial
preserva RTK/higiene/memória, Econômico acrescenta instruções. Regras nativas
aditivas com backup central, lock, drift, rollback e adoção de blocos canônicos
em host novo. CLI, catálogo Qt e WPF delegam ao mesmo owner. UI oferece pasta,
agente, perfil, aplicar/padrão, medição local, importação A/B e revisão; atalhos
convergem à jornada IA & Dev. Memória continua no manager existente, sem outro
store. Headroom sai da base automática, instalação nova fixa versão testada;
wrappers sem contrato ficam bloqueados. Design deixa de ser instalado junto
com skill de concisão; instalações existentes preservadas.

**Testes:** 150 pytest na rodada ampla; últimos refinamentos em 46 testes
focados, sobrepostos. Shell IA/compat/grants, ShellCheck, parser/analyzer
PowerShell e dois contratos Pester 6 passaram. Installed-root smoke passou.
Xvfb com HOME isolado e xcb: 12 combinações de tema/dimensão/escala com teclado,
ponteiro e sem overflow. Tentativas que herdaram Wayland não entram no aceite.

**Host:** Padrão aplicado explicitamente a Codex, Claude Code e OpenCode neste
projeto; conteúdo anterior de AGENTS.md/CLAUDE.md e instruções existentes
preservados. Runtime de usuário instalado do arquivo imutável da implementação,
após ensaio do instalador oficial em HOME isolado. CLI instalado confirmou os
três perfis e receipts de serviço/MCP/hooks. Probe da ficha instalada, com
backend real e preferências visuais isoladas, confirmou Padrão, memória vinculada
e botão Aplicar habilitado. ai-memory, timer e watcher continuam ativos. Snapshot da versão anterior do aplicativo fica no backup do instalador;
backups e cofre da memória permanecem sob seus owners anteriores.

Medição real em estado anterior à commit: 4.325 → 2.978 bytes nos três comandos
Git fixos, 31,14% de redução local; estimativa 1.082 → 745 tokens. Não comprova
fatura, sessão inteira ou equivalência de qualidade. Metadados/fingerprint e
capturas ficam no cache privado `phasezero-dev/token-economy`; sem prompts,
credenciais ou exportações de uso privadas no Git. Nenhuma inferência paga.

**Limites/próximo passo:** Windows/WPF físico e interpretação por cada modelo
permanecem sem homologação. Importação A/B é reportada, não atestada, e não
promove perfil automaticamente. Obter pares reais equivalentes com mesmo
aceite/modelo/runtime/revisão antes de afirmar ganho total. Conferir CI do SHA
final; sem merge ou release. Acréscimo prévio de 27 linhas neste handoff e
script touch alheio permanecem fora do incremento.

## Proposta visual e inventário de ícones — 2026-11-02

Pedido do operador limitado a mockups para aprovação; implementação caberá a outro
agente. [Auditoria e plano](../audits/visual-system-20261102/README.md) preservam
três direções independentes, prompts, paletas, inventário sanitizado e cinco capturas
de evidência. Base inicial `bb0afd7e`; fonte evoluiu por outra tarefa durante a
revisão. Hashes/HEAD do inventário e limites da fixture estão registrados no JSON.

Achados: 25 SVGs com tokens de cor não substituídos; dez atalhos PhaseZero sem
ícone; 36 ICOs com resoluções/identidades desiguais, incluindo quatro pares
byte-idênticos entre produtos distintos. Pares adicionais de texto fraco exigem
revisão; gate de contraste declarado atual não falhou. Nenhuma correção de produto
foi aplicada. Figma retornou 403; mockups usaram capturas locais e referência Apple
oficial, com lacuna informada. Seleção visual permanece pendente.

Validação: bootstrap UI `ready: true`; render Qt offscreen 1440×1024 com HOME/XDG
isolados e probes suprimidos; fontes/links, PNGs, contagens e contraste das paletas
candidatas conferidos. Não certifica Windows, compositor, conta, touch/controller,
leitor de tela, Homelab ou boot físico. Trabalho anterior em AGENTS.md, acréscimo
prévio deste handoff e script de touch foram preservados fora deste incremento.

Próximo passo: operador selecionar direção 1/2/3 ou refinamento; próximo agente
parte do plano e dos owners existentes. Sem implementação, instalação, merge,
deploy ou release por esta entrega. Commit documental exato pode ser localizado
com `git log -1 -- docs/audits/visual-system-20261102`.

## Coesão Codex CLI, daemon e Desktop — 2026-11-03

Objetivo: sanar alerta de daemon Codex 0.162.1 diante do CLI 0.166.0 e completar
o caminho de instalação de pacote Desktop já preparado. Owner: instalador oficial
Codex para CLI/daemon; `codex-update-manager` para pacote Desktop; PhaseZero
coordena estado, ação explícita e aviso. Branch canônica
`codex/clean-host-dev-bootstrap`, PR #130, HEAD inicial
`11abb817c0860cceb36a2350d3a2e255ef1ed6c9`, implementação `071d6528`.

Código: `setup-codex.sh` consulta `codex app-server daemon version` e expõe
versões instalada/em execução, divergência e próxima ação; atualização chama
`codex update` e `codex app-server daemon update` e confere coesão. `pz ai codex`
e `pz updates` expõem o mesmo contrato; inventário diário alerta divergência,
estado desconhecido e pacote Desktop pronto. `desktop-apps.sh` usa o updater
existente para `install-ready` ou repara candidato falho, impede instalação com
app ativo e verifica versão no pacman. Tela IA & Dev mostra os dois estados e
habilita ações só quando aplicáveis. Inventário de produto regenerado.

Fixture no host `misael-jupiter` (BigLinux/Manjaro): 50 pytest focais, os
contratos shell Codex/Desktop, ShellCheck, Bash syntax e diff check passaram.
Casos negativos cobrem daemon antigo, pacote instalado não confirmado e app
Desktop aberto. Host físico: `pz ai codex status` antes mostrou CLI 0.166.0,
daemon gerenciado e ativo 0.162.1. `pz updates apply codex` via instalador oficial
terminou com `status=updated`; depois, ambos os pacotes e processo ativo
reportaram 0.166.0, `coherent=true`. Inventário completo de atualizações
reportou `codexMismatch=false`, `codexDesktopReady=true`.

Limite: Codex Desktop comunitário segue instalado em
`2026.07.20.022256-1`; candidato local `2026.07.20.091033+3e5055c1`
permanece `ready_to_install`. O próprio Desktop está aberto nesta sessão;
updater exige saída do app antes de instalar. Nenhum download novo do Desktop,
pacman, serviço alheio, credencial, merge ou release foi acionado. Após fechar
o Desktop, executar `pz updates apply codex-desktop`, verificar
`pacman -Q codex-desktop` e reabrir; depois rodar `pz updates check`. CI do SHA
publicado e funcionamento visual após reabertura ainda exigem confirmação.

## Remediação contínua — 2026-11-03

Raiz única `codex/clean-host-dev-bootstrap`, PR #130. Baseline local/remoto
`38385762`; runtime instalado: `~/.local/bin/pz` e
`~/.local/bin/phasezero-control-center` resolvem para
`~/.local/share/phasezero/releases/1.22.14`, versão beta; checkout declara
1.22.15 stable. Tag `v1.22.15` apenas local. PR #129 integrado. Alterações
alheias em `AGENTS.md`, acréscimo anterior neste handoff e
`linux/repairs/reparo-touch-auto.sh` preservadas fora dos commits.

| Frente | Owner/chamada efetiva | Commit | Evidência e limite |
|---|---|---|---|
| Homelab | `linux/pz` → `linux/server/homelab-operations.sh` → catálogo `assets/home-server/homelab-profiles.json`; estado `profile.active` | `c2ae3ca` | Expressão `jq` reproduzida antes; regressões de nomes e catálogo + suíte Homelab hermética verdes. Instalado 1.22.14 não contém correção. |
| Boot Homelab | `install-homelab-boot.sh` grava `PZ_SERVER_USER`; `homelab-boot-prepare.sh` consome | `c2ae3ca`, `106faa9` | Sem fallback para conta pessoal/UID 1000; testes de identidade/estado. Boot e segundo host não homologados. |
| WinVM | `linux/pz` → `windows-vm.sh`; ambiente gerenciado → `windows-vm-boot-prepare.sh` | `106faa9` | Suíte WinVM hermética verde; root ambíguo não grava boot. GRUB/guest/TPM/QGA/tela/shutdown físicos pendentes. |
| Memória | `linux/ai/memory_manager.py` → timer existente; UI `linux/ui_native/pages/memory.py`; WPF `windows/ai/memory-ui.ps1` chama CLI | `557481b` | Host read-only: timer anterior `failed`, motivo `memory-key-unavailable-unlock-system-vault`, último backup verificado preservado. Fixture: `waiting-unlock`, sem rede/falsa sincronização; retomada após desbloqueio simulada. Runtime instalado ainda antigo. |
| Release | `version.json` → `.github/workflows/release.yml` → `softprops/action-gh-release`; `/releases/latest` | `2534818` | v1.22.14 beta publicou `prerelease=false` e ocupa Latest; teste executa etapa real e exige flags explícitas. Stable requer CI verde, despacho manual, manifesto versionado e G2/G3/G4 verificados. Publicação 1.22.15 bloqueada pelos gates; tag não enviada. |
| IA/contas | `linux/ai/credential_vault.py`, `grants.py`, `routing_manager.py`, adapters e UI; Windows `windows/pz.ps1`/WPF | base `38385762` | Grant por processo não prova consumidor→conexão→requisição. Uso gerenciado 9Router segue bloqueado; upstream documenta fallback de modelo. PXA-006/008/009 e G3 exigem conta/cota/inferência autorizadas. Nenhuma inferência executada. |

Gates locais: Homelab shell, WinVM shell, smoke `packaging/install-root-smoke.sh`,
113 pytest (1 skipped), 3 gates de grants, Bash syntax, ShellCheck com exclusões
do CI e `git diff --check` passaram. Pacote foi montado apenas em raiz
descartável; nenhum serviço/VM/boot real alterado. CI e Gitleaks devem ser
conferidos no SHA final da PR; gitleaks local não está disponível.

CI do SHA `e866ef3` identificou ShellCheck SC2031 em `linux/pz` e três
regressões de coesão: `actions.json` sem três ações Codex do catálogo e teste
de UI preso à contagem antiga de 104 produtos. `3f04a17` invoca o validador
canônico em processo Bash isolado, regenera `linux/ui/actions.json` pelo
gerador oficial e compara produtos da UI com o inventário versionado. No host:
90 pytest de catálogo/UI/release, suíte Homelab, smoke do pacote descartável,
ShellCheck do CLI e diff check verdes. CI/Gitleaks devem ser confirmados no SHA
final; falhas anteriores não são aceite.

Aceite externo ainda aberto: G2 Windows limpo e pacote instalado; segundo host
Homelab com consistência banco/anexos e restore; guest WinVM com boot direto,
TPM/QGA, shutdown, tela e fallback; G3 conta/modelo/cota/grant por requisição e
ausência de fallback pago; G4 cinco participantes, 800×600/1280×800, escala,
teclado, touch e leitor de tela. Mockups de `docs/audits/visual-system-20261102/`
aguardam escolha do operador; nenhuma direção aplicada.

| Gate/alvo | Aceite real necessário | Bloqueio atual | Recuperação/rollback |
|---|---|---|---|
| G2 Homelab, segundo host | Pacote instalado, seis perfis, recursos, serviço e status coerentes; backup com banco e anexos consistentes; restore verificado por dados e hashes | Segundo host/volume de teste e janela de restore não fornecidos | Plano de restore antes de aplicar; snapshot pré-restore e rollback automático do owner Homelab; preservar backup/manifesto |
| G2 Windows limpo | Instalação, dependências, CLI/WPF, uso e remoção em snapshot Windows descartável | Ambiente Windows limpo não disponível nesta sessão | Reverter snapshot de sistema e comparar inventário/estado anterior |
| WBR WinVM/boot direto | Armazenamento e RAM aptos; GRUB, guest, TPM/QGA, shutdown, monitor interno/dock, teclado touch e fallback ao desktop observados | Sem janela de boot/guest físico; histórico de erro Btrfs e margem de RAM exige preflight | Preservar VM/snapshot e entrada GRUB anterior; usar recuperação WBR, sem apagar disco/credenciais |
| G3 IA/conta/custo | Conta e cota oficiais; consumidor→conexão→requisição fixa; revogação bloqueia antes de rede; zero fallback pago | Upstream 9Router sem vínculo comprovado e conta autorizada indisponível | Manter uso gerenciado bloqueado; revogar grant e desabilitar conexão pelo owner existente |
| G4 UX/acessibilidade | Cinco participantes; 800×600/1280×800, escala, teclado, touch e leitor de tela em interface real | Participantes, alvo físico e direção visual pendentes | Voltar à versão/UI anterior e preferências preservadas; guardar evidência e mockups |

Correção externa proposta, **não executada**: GitHub REST `PATCH
/repos/Misael-art/phase-zero/releases/431700133` com corpo
`{"prerelease":true,"make_latest":"false"}`. Antes da escrita, revalidar
ID/tag/estado atual e obter autorização específica para editar a release já
publicada. Não mover tags históricas. Próximo passo: conferir CI/Gitleaks do
SHA final e, com ambientes/contas autorizados, executar gates físicos acima;
somente então preparar manifesto de aceite de stable.

## Práticas de desenvolvimento compartilhadas — 2026-11-05

Raiz canônica PhaseZero, branch `codex/clean-host-dev-bootstrap`.
Base `69edf4a6`, implementação `bcf53216`. O gerenciador existente de
ai-memory distribui um catálogo OpenPGP assinado em escopo próprio. Só
`pz ai memory practices` entrega o corpo verificado ao agente. O bootstrap de
projetos instala o apontador e a precedência. A marcação do próprio PhaseZero
fixa `default/misael-art-phase-zero` para chamadas MCP estáticas.

Validação neste Linux: 39 pytest de memória, incluindo os dois servidores
ai-memory 3.3.1 e companion 0.1.0, e 3 Pester do contrato de portabilidade.
Passaram smoke de `pz ai init`, compatibilidade de agentes, sintaxe Bash,
ShellCheck com as exclusões de CI e revisão do diff. A prova nativa confirmou
captura de eventos sintéticos Codex e Claude Code, publicação A→B, consulta
offline, aprendizado B→A, atualização, rejeição de versão antiga e adulteração,
e continuidade do conhecimento regular após assinatura recusada. A fixture
usa cofre em memória, volume de diretório e chaveiros GPG isolados.

Escopo de aceite seguinte: roteiro em
[portabilidade do ai-memory](../roadmaps/ai-memory-portability-v1.md#práticas-aprovadas-entre-hosts).
Dois hosts físicos, Windows nativo, destino GitHub com o catálogo novo e
sessão completa de cada cliente continuam pendentes. O catálogo real
depende da escolha da chave pública do curador e do primeiro Markdown
revisado. O ramo remoto também contém o hotfix anterior `69edf4a6`, ausente
de `main`. Separar a revisão do catálogo do hotfix antes do PR para main.

### Aceite do armazenamento físico — 2026-11-05

CI do SHA `f275f932`: 18 checks verdes e probe QEMU/KVM pulado.
Repetição local: 30 pytest de integração e gerenciador. A prova com
`PZ_MEMORY_TEST_DEVICE` passou duas vezes usando o SD NTFS real, com
descoberta do volume por UUID, escrita e leitura dos pacotes cifrados,
troca A→B→A e limpeza do diretório de ensaio verificada ao fim. A e B eram
instâncias nativas isoladas neste Linux. O instalador oficial em prefixo
descartável expôs `pz ai memory practices` e retornou o estado esperado
`practices-not-configured` numa instalação limpa.

Aceite restante: segundo equipamento, sessão real de agente e catálogo novo
no GitHub privado. O runtime de uso diário é 1.22.16. A sincronização do
destino existente sinaliza `waiting-unlock`. O Secret Service ativo reportou
a coleção padrão aberta e zero registros para a referência de criptografia
configurada. O status indica ausência de exportação de recuperação neste
host. Recuperar acesso à carteira original ou localizar a recuperação do
mesmo domínio antes de alterar vínculos ou publicar. A chave de curadoria
real segue pendente.

### Aceite do transporte GitHub — 2026-11-05

Base `fe132fbc`. A prova com `PZ_MEMORY_TEST_GITHUB` passou em 246 s usando
o GitHub real e duas instâncias nativas isoladas. Repositório dedicado
privado confirmado, quatro pacotes de conhecimento cifrados e dois snapshots
de host. A→B publicou duas revisões. B→A entregou o aprendizado. A recusou
a assinatura adulterada e manteve o fluxo de notas. B republicou a revisão
válida e a sincronização seguinte passou. A leitura local da prática
funcionou com acesso ao GitHub desabilitado na fixture.

O snapshot de A foi baixado do GitHub, teve 55.346 bytes e SHA-256
conferido contra o recibo de publicação. A restauração nativa em namespace
descartável passou `PRAGMA integrity_check` e preservou a sessão sintética
de Codex. Regressão local sem GitHub: 30 pytest passaram. O kit privado
contém apenas a chave pública, a recuperação sintética e o recibo.

Próximo aceite do mecanismo: usar esse kit em outro equipamento e abrir
uma sessão real de agente. A ativação do repositório de produção é uma
operação separada e depende da recuperação da chave original.

### Diretrizes de produção e contingência local — 2026-11-05

Base `759c5cd9`, implementação `138e00ed`. O bloco comum descreve
precedência, leitura da revisão verificada, GitHub privado como transporte
cifrado, memória do projeto e continuidade pelo checkout e handoff. Nove
arquivos nativos versionados correspondem ao template comum. Bootstrap
Linux e Windows atualizam blocos gerenciados. Qwen usa `QWEN.md` e o
adaptador nativo de MCP/hooks. Roo preserva o arquivo legado ativo.

Diretrizes iniciais em `assets/agent-skills/memorial.md`.
Referência local gravada e relida em
`default/misael-art-phase-zero`, `procedures/phasezero-production-workflow.md`.
O ensaio nativo assinou e recuperou o texto inicial em ambiente isolado.
33 pytest passaram, além de smoke de init, compatibilidade, guarda de
workspace, ShellCheck e comparação dos nove blocos. Ensaio de Qwen com
configuração descartável confirmou MCP e hooks. PowerShell no Linux
confirmou nove alvos, idempotência e preservação de conteúdo Qwen/Roo.
O Pester 6 local falhou no escopo dos helpers da suíte existente. O
contrato executado diretamente passou e o Windows nativo segue sem prova.

Próximo passo para ativar o catálogo oficial: configurar a chave pública
do curador, assinar a revisão inicial no host curador e recuperar acesso
ao domínio criptográfico antes da primeira sincronização de produção.
O operador optou por prosseguir com a implementação com a prova de
portabilidade disponível. O ensaio em um segundo equipamento fica
registrado como validação pendente.

### Memorial de UX e curadoria assistida — 2026-11-05

Base `9bdd77e6`. O memorial versionado extrai critérios de tarefa, estados,
composição responsiva, interação, persistência e evidência dos casos Fôlego
e RetroDev Studio. O bootstrap injeta a orientação curta pelo mesmo bloco
gerenciado. A referência no ai-memory do PhaseZero foi atualizada e relida
no escopo `default/misael-art-phase-zero`.

Na ficha de Memória, selecione o memorial, confirme o envio e revise a
proposta com citações e comparação. A seleção consulta cota nativa de
Codex e Claude Code. A aplicação confere a versão analisada, cria backup
e atualiza somente o arquivo local. Publicação compartilhada exige o fluxo
assinado existente. Achados sem evidência no texto e edições sobrepostas
são bloqueados.

Ensaio no Linux percorreu os quatro comandos pelo ponto de entrada do
produto com conta, cota e resposta sintéticas. Qt/Xvfb verificou
rolagem, ponteiro, teclado, dois temas e escala de 125%. Passaram 144
pytest, os smokes Linux de init e compatibilidade e a geração idempotente
dos nove arquivos no PowerShell. O parser conferiu a sintaxe da ficha
WPF. A checagem nativa retornou cota e
GPT‑6 Astra no Codex em uma leitura e ficou indisponível em outra.
Inferência real, execução WPF em Windows, instalação do pacote novo e
assinatura do catálogo ficam como aceites pendentes.

### Curadoria real e diagnóstico da memória — 2026-11-05

Base `9e1e4d3f`. Central de Controle Qt do checkout em Linux, com cliques
automatizados no seletor e nos diálogos reais. A primeira execução no
Codex GPT‑6 Astra retornou zero achados no memorial do projeto. Em uma
cópia com problemas plantados, encontrou três categorias. A primeira
proposta continha instruções editoriais no texto de substituição. O
contrato agora pede Markdown final e bloqueia prefixos editoriais
reconhecidos e exclusões que deixam itens vazios.

O ensaio confirmou que a trava de curadoria bloqueava a consulta de
práticas. A trava própria restaurou a consulta em paralelo, que retornou
o estado real do catálogo durante a inferência. A ficha Linux passou a
mostrar etapas e provedor. O recibo passou a guardar a leitura do modelo.
O segundo ensaio da cópia produziu três edições aplicáveis. A interface
bloqueou a fonte modificada, depois aplicou com confirmação. Reabertura e
backup conferidos. Os resultados de teste foram mantidos fora do Git.
Depois do ajuste de precedência, a execução real do memorial versionado
retornou zero achados e registrou o resumo do modelo. 147 testes de
regressão passaram, incluindo integração nativa da memória.

Auditoria local no escopo PhaseZero encontrou dois testes com título
duplicado, quatro sessões antigas sem acessos, dois sinais de desatualização
e candidatos de similaridade que exigem verificação por escopo. A regra de
consulta passou a explicitar origem, data, decisões posteriores e a
separação entre evidência e revisão assinada. O catálogo deste host segue
sem chave do curador configurada. Windows nativo e atualização do pacote
instalado continuam pendentes.

### Aplicação da curadoria na memória local — 2026-11-05

Base `e1745797`. Curadoria no escopo PhaseZero pelo MCP nativo. Dois
registros históricos receberam correções de escopo e indicação da referência
posterior, com versões anteriores em checkpoints. Três sessões de teste
receberam sinal de baixa utilidade e continuam disponíveis como histórico.
A releitura confirmou as revisões e o lint deixou de sinalizar as duas
orientações antigas. Candidatos de similaridade seguem sujeitos à revisão
por escopo. A publicação do catálogo compartilhado ainda exige configurar
a chave pública do curador.
