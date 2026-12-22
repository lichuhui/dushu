<p align="center">
  <img src="images/dushu-logo.svg" alt="牍枢 Logo" width="120" height="120">
</p>

# Dushu (牍枢)

[简体中文](README.md) | [繁體中文](README.zh-TW.md) | [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | Português | [Русский](README.ru.md)

> **Conhecimento com evidências. Colaboração com limites.**

Dushu é um **agente de base de conhecimento pessoal** centrado na soberania dos dados pessoais, com suporte à colaboração entre várias pessoas.

Ele reúne uma **base de conhecimento privada, perguntas e respostas com citações, continuidade de projetos, permissões de colaboração aplicadas por conjunto de dados, delegação e revisão de tarefas rastreáveis, governança de memória** e backup/atualização/restauração consistentes em um aplicativo de desktop pronto para uso, compatível com Windows, macOS e Linux. Os dados pessoais e os limites de colaboração permanecem sempre sob o controle do proprietário do espaço.

## Posicionamento

Dushu é um agente de base de conhecimento para pessoas físicas que também suporta colaboração entre várias pessoas. O proprietário pessoal controla a base de conhecimento, os projetos e os dados, e pode convidar assistentes de colaboração de longo prazo, ajudantes temporários e assistentes de IA para pesquisar materiais, assumir tarefas, enviar resultados e concluir revisões dentro de limites explicitamente autorizados.

Os materiais dos usuários costumam estar espalhados por notas, documentos de escritório e conversas: não se encontram os materiais, o contexto do projeto não é retomado, quer-se ajuda mas não se pode abrir todos os dados, e as tarefas delegadas não deixam claro o andamento nem se o resultado foi aceito.

Dushu resolve quatro problemas ao mesmo tempo:

- **Materiais localizáveis** — a base local oferece perguntas e respostas com citações; as respostas voltam ao texto original e, sem evidência suficiente, há recusa explícita.
- **Contexto continuável** — uma nova sessão pode retomar objetivos anteriores, decisões confirmadas, pendências e progresso recente.
- **Colaboração autorizável** — o proprietário concede acesso por projeto ou por documento individual; as permissões são aplicadas pelo servidor e pelo Cognee ACL e podem ser revogadas a qualquer momento.
- **Tarefas rastreáveis** — uma frase como “peça ao assistente XXX para revisar este artigo” cria uma tarefa persistente, acompanhada até o envio, a revisão e a adoção.

“Pessoal” significa que o espaço e os dados são controlados pelo proprietário, não que só exista uma conta de login. O Cognee cuida da modelagem do conhecimento, índices de grafo e vetoriais, recuperação e memória de longo prazo; o Dushu oferece a experiência desktop, autenticação de identidade, autorização por conjunto de dados, estado das tarefas, entrega de mensagens, notificações, roteamento de modelos, verificação de citações e auditoria.

## Usuários-alvo

| Usuário | Necessidade típica | O que o Dushu oferece |
|---|---|---|
| Proprietário do espaço pessoal | Gerenciar materiais privados, projetos, permissões de assistentes e resultados em um só lugar | Espaço privado, compartilhamento de projetos, central de memória, revisão de tarefas, backup e restauração |
| Assistente de colaboração de longo prazo | Pesquisar materiais, assumir tarefas e enviar resultados em projetos designados | Conta independente, projetos compartilhados, caixa de mensagens, tratamento e envio de tarefas |
| Ajudante temporário | Lidar apenas com um artigo ou conjunto de materiais designado | Snapshot específico da tarefa, autorização mínima, revogação automática ao fim da tarefa |
| Assistente de IA | Executar revisão, resumo e tarefas semelhantes em contexto restrito | Identidade de serviço restrita, fila persistente, restrições de evidência, resultados sempre enviados para revisão |

A colaboração é voltada a espaços pessoais de 2 a 10 membros. A colaboração por LAN vem desativada por padrão; só depois que o proprietário a ativa explicitamente dispositivos pareados podem acessar via HTTPS, e os serviços nunca são expostos à internet pública.

## Requisitos de compartilhamento

- **Privado por padrão, compartilhamento explícito**: materiais recém-importados ficam visíveis apenas ao proprietário por padrão; todo compartilhamento deve ser iniciado pelo proprietário com confirmação de escopo.
- **Autorização por conjunto de dados; papéis são apenas modelos**: o compartilhamento é concedido por conjunto de dados, com permissões separadas de read, write, delete e share. Antes de compartilhar, a interface deve mostrar explicitamente “quais projetos podem ver, se pode atualizar, excluir ou compartilhar novamente”, nunca só o nome de um papel abstrato.
- **Escopo mínimo necessário**: compartilhar apenas os materiais necessários à tarefa. A delegação de um artigo usa um conjunto de dados de entrada de tarefa independente como fronteira de segurança; o ajudante só recupera materiais explicitamente anexados e não vê outro conteúdo privado.
- **Sujeito à classificação de dados**: materiais L1 podem usar modelos na nuvem após autorização; L2 são processados localmente por padrão e exigem autorização a cada uso na nuvem com evidência minimizada; L3 nunca saem da máquina local nem entram no escopo de recuperação compartilhada.
- **Proibido compartilhar credenciais**: senhas, chaves privadas, tokens de acesso e códigos de recuperação são rejeitados antes da importação e nunca entram em conjuntos compartilhados.
- **Recompartilhar e excluir desativados por padrão**: colaboradores, remetentes e membros somente leitura não podem excluir nem recompartilhar por padrão; gerenciamento de membros, alterações de permissão e configurações de segurança são exclusivos do proprietário.
- **Revogável a qualquer momento**: a revogação atualiza imediatamente as ACLs, aumenta a versão de permissão, limpa caches de recuperação e invalida sessões antigas, de modo que a próxima solicitação é recusada. Autorizações pontuais são revogadas automaticamente quando uma tarefa fecha ou expira.
- **Compartilhar não altera os originais**: edições colaborativas geram novas versões preservando o ID de origem estável e o hash de conteúdo; envios baseados em hash-base desatualizado são rejeitados, sem sobrescrever silenciosamente o conteúdo de terceiros.

## Recursos

- **Base de conhecimento pessoal confiável**: importa TXT, Markdown, PDF, DOCX e notas manuais; escolhe entre recuperação híbrida exata, semântica, relacional, multi-hop e temporal; mapeia afirmações factuais para documentos e blocos originais; sem evidência suficiente responde “nenhuma base confiável encontrada” em vez de inventar fatos.
- **Continuidade de projetos**: cada projeto e sessão tem escopo explícito de materiais; uma nova sessão retoma o trabalho anterior com um clique e retorna objetivo atual, decisões confirmadas, pendências, progresso recente e próximos passos sugeridos; fatos conflitantes aparecem como atuais, históricos ou em disputa sem sobrescrita silenciosa.
- **Colaboração controlada entre membros**: cada membro tem conta independente; papéis são modelos de permissão e o acesso real é aplicado por ID de conjunto de dados no servidor e no Cognee ACL; a revogação vale já na próxima solicitação e invalida sessões antigas e dispositivos pareados; a delegação de um artigo usa um conjunto de dados de entrada de tarefa independente.
- **Delegação e revisão de tarefas rastreáveis**: identifica responsável, tipo de tarefa, escopo de materiais e prazo a partir de linguagem natural, perguntando antes em caso de ambiguidade; o cartão de confirmação mostra explicitamente o escopo de autorização e as consequências; tarefas, mensagens e notificações são persistentes e idempotentes; enviar não é concluir — o proprietário precisa revisar cada item antes de fechar, e tarefas rejeitadas/canceladas/concluídas não são reabertas silenciosamente.
- **Revisão de artigos**: por padrão verifica apenas lógica interna, consistência de dados e coerência com citações existentes; cada item do relatório traz localização original, trecho, categoria, gravidade, explicação, sugestão e evidência; o original não é alterado por padrão e itens adotados criam nova versão do documento com registro de revisão.
- **Governança de memória**: modos de sessão temporário, padrão e aprendizado; prévia antes de salvar memória explicitamente; correções priorizam editar o documento-fonte do fato e depois reconstruir a memória derivada; exportação de pacotes de memória criptografados e recibos de exclusão por etapas que distinguem exclusão lógica, limpeza de cache, exclusão de originais, limpeza de histórico, compactação física e rotação de backups.
- **Privacidade e classificação de dados**: L1 pode usar modelos na nuvem após autorização; L2 fica local por padrão, com autorização a cada uso na nuvem e evidência minimizada; L3 nunca sai da máquina; senhas, chaves privadas, tokens e códigos de recuperação são rejeitados antes de importar; conteúdo recuperado é sempre tratado como dado não confiável e nenhuma ação externa é executada sem confirmação humana.
- **Logs sem conteúdo por padrão**: os logs registram apenas estado, duração, categoria de erro e metadados de roteamento — nunca consultas, respostas, documentos, conteúdo de tarefas ou saídas de modelos.
- **Originais imutáveis e recuperáveis**: toda alteração cria uma nova versão preservando o ID de origem estável e o hash de conteúdo; envios com hash-base desatualizado são rejeitados; backups criptografados cobrem originais, metadados, índices e livro de exclusões; antes de restaurar, o livro de exclusões é reproduzido para que o conteúdo excluído não volte; pacotes de atualização têm assinatura verificada e, em caso de falha, programa e armazenamento são revertidos como uma única unidade.
- **Experiência desktop multiplataforma**: Windows, macOS e Linux; o serviço central local é o único escritor e a interface só acessa pela API de loopback local; desinstalar preserva os dados do usuário por padrão.

## Prévia da interface

A interface é baseada no Raft Design System. As capturas estão em `prototype/shots/` (1440×900).

| Conversa e confirmação de tarefa | Central de tarefas e revisão |
|---|---|
| ![Conversa](prototype/shots/chat-1440.png) | ![Tarefas](prototype/shots/tasks-detail-1440.png) |

| Projetos e materiais | Memória e privacidade |
|---|---|
| ![Projetos](prototype/shots/projects-doc-1440.png) | ![Privacidade](prototype/shots/privacy-1440.png) |

## Estrutura do repositório

```text
.
├─ core/          Serviço central local: API, autenticação, ACL, tarefas, mensagens, orquestração de recuperação, backup/restauração, migrações
├─ prototype/     UI desktop: React 19 + Vite + TypeScript + Tailwind v4 + Raft UI, testes e capturas de tela
├─ src-tauri/     Shell desktop Tauri 2: janela sem moldura, supervisão de sidecar, instaladores e crate lifecycle
├─ scripts/       Instalador online, empacotamento do runtime, verificação de instalação/atualização, cobertura e verificação
├─ docs/          PRD, manual do usuário, design de UI, mapa de módulos, marcos, registro de erros e rastreabilidade
├─ plans/         Plano de implementação passo a passo e requisitos de verificação
├─ tests/         Fixtures anonimizadas e dados de avaliação offline
├─ 项目索引.md    Índice do repositório: pontos de entrada, responsabilidades dos diretórios, referência rápida de código
├─ 项目记忆.md    Memória do projeto entre sessões: arquitetura, invariantes, estado atual e pendências
├─ AGENTS.md      Contrato operacional do repositório
├─ package.json   Tauri CLI raiz e scripts de orquestração
└─ LICENSE        MIT
```

Saídas geradas como `src-tauri/resources/runtime/`, `src-tauri/target/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/` e `artifacts/` são excluídas por `.gitignore` e não são versionadas.

## Documentação

A maioria dos documentos está atualmente em chinês simplificado; os links apontam para os documentos originais.

| Documento | Conteúdo |
|---|---|
| [项目索引](项目索引.md) | Pontos de entrada documentais, responsabilidades dos diretórios, referência rápida de código e scripts, comandos comuns |
| [项目记忆](项目记忆.md) | Posicionamento, arquitetura, invariantes de segurança e dados, estado atual, mudanças recentes e pendências |
| [UI 设计](docs/UI设计.md) | Princípios de design, layout e rotas, interações por página, capturas e critérios de aceitação |
| [模块地图](docs/模块地图.md) | Responsabilidades de módulos frontend/backend/Rust, grupos de API, fluxos de dados típicos e localizador de mudanças |
| [里程碑](docs/里程碑.md) | Estado dos marcos, progresso do plano, evidências-chave, registros de lançamento e bloqueios |
| [错误台账](docs/错误台账.md) | Convenções de resposta de erro, catálogo de códigos, mensagens ao usuário e regras de manutenção |
| [用户手册](docs/用户手册.md) | Permissões, níveis de privacidade, importação, backup/restauração, atualizações assinadas e desinstalação |
| [P0 追踪台账](docs/p0-traceability.md) / [P0 收口状态](docs/p0-closure-status.md) | Rastreabilidade de requisitos e registros de encerramento |

## Instalação online (Windows / PowerShell)

Execute a linha abaixo no PowerShell para baixar a versão mais recente do Dushu no GitHub Releases, verificar o SHA-256 e instalá-la silenciosamente para o usuário atual (sem privilégios de administrador):

```powershell
irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
```

Para instalar uma versão específica, defina `$env:DUSHU_VERSION = 'v0.0.0'` antes do comando. Para personalizar o diretório de instalação, defina `$env:DUSHU_INSTALL_DIR`.

## Início rápido (PowerShell 7)

Pré-requisitos: Node.js 22+, Rust stable, uv e Python 3.12 (`scripts/prepare-runtime.ps1` prepara o runtime privado). Os comandos abaixo usam PowerShell 7; no macOS / Linux use `pwsh` ou comandos equivalentes no seu shell.

```powershell
# 1. Instalar dependências
npm install                                # raiz: Tauri CLI
npm --prefix prototype ci                  # dependências do frontend
uv --directory core sync --frozen          # ambiente privado do serviço central

# 2. Visualizar o frontend no navegador (http://127.0.0.1:5173)
npm --prefix prototype run dev

# 3. Iniciar o shell desktop (modo de desenvolvimento)
npm run tauri -- dev

# 4. Executar testes e verificações
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run
uv --directory core run --frozen pytest -q
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml

# 5. Compilar instaladores de lançamento
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
npm --prefix prototype run build
npm run tauri -- build
# Saída: instaladores da plataforma em src-tauri/target/release/bundle/ (ex.: NSIS para Windows)

# 6. Verificação de ida e volta de instalação/atualização/desinstalação
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

Ao executar `npm run tauri -- build` na raiz, `src-tauri/tauri.conf.json` chama `npm --prefix prototype run build` e usa `../prototype/dist` como diretório de saída do frontend.

## Scripts de verificação

`scripts/verify.ps1` suporta várias suítes (`Baseline`, `DesktopLifecycle`, `SecurityBoundary`, `BackupRestoreUpdate`, `Release` etc.). Verificações não executadas ou com falha nunca são registradas como aprovadas. Veja `AGENTS.md`, `docs/用户手册.md` e `plans/dushu-plan-01.md` para mais restrições.

## Contribuição

Issues e Pull Requests são bem-vindos. Antes de enviar, confirme os requisitos abaixo:

- **Leia o contrato primeiro**: leia `AGENTS.md`, `docs/牍枢（Dushu）个人知识库智能体 PRD.md` e `plans/dushu-plan-01.md`; as mudanças devem respeitar o escopo P0 atual e o posicionamento do produto, sem adicionar recursos fora do escopo nem substituir escolhas tecnológicas existentes.
- **Mudanças focadas**: uma contribuição resolve um problema claro e uma etapa altera no máximo 15 arquivos; para recursos ou mudanças arquiteturais maiores, abra primeiro uma Issue com objetivo, escopo e plano de verificação e aguarde concordância.
- **Respeite os invariantes de segurança e dados**: não quebre o contexto real do usuário, escritor único, aplicação dupla no servidor e no Cognee ACL, fronteira de delegação de um artigo, classificação de dados, originais imutáveis, revisão de tarefas, conteúdo recuperado não confiável, logs sem conteúdo, reprodução do livro de exclusões ou confiabilidade assíncrona.
- **Testes e verificação reais**: execute antes de enviar os builds, lint e testes relevantes (`build` / `lint` / `test` do frontend, `pytest` / `ruff` do núcleo, `cargo test` etc.); a cobertura dos módulos centrais deve ser ≥80%; evidências de permissões, revogação, exclusão e restauração devem usar armazenamento persistente real, não mocks; verificações não executadas ou falhas não podem constar como aprovadas.
- **Apenas dados anonimizados**: testes e exemplos só podem usar amostras de `tests/fixtures/`; novos fixtures devem ser registrados em `tests/fixtures/manifest.json` (com `sha256` e tamanho em bytes); nunca commitar dados pessoais reais, chaves, tokens, credenciais ou configuração de produção; experimentos destrutivos só em diretórios de dados descartáveis.
- **Dependências fixadas com exatidão**: dependências novas ou atualizadas devem ser fixadas em versões exatas (`==`) e os arquivos de lock (`core/uv.lock`, `prototype/package-lock.json`) atualizados junto; versões flutuantes são proibidas.
- **Siga as normas de interface e textos**: documentação ao usuário, textos de interface e mensagens de erro usam chinês simplificado; identificadores de código e chaves de log usam inglês; não substitua componentes ou tokens do Raft UI; estados não podem depender apenas de cor e fluxos centrais devem ser totalmente operáveis por teclado; erros devem dar orientação acionável e detalhes de diagnóstico só vão para logs anonimizados.
- **Não commitar artefatos gerados**: `src-tauri/target/`, `src-tauri/resources/runtime/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, `artifacts/`, `.plan-backups/` etc. são gerados localmente e não devem ser commitados.
- **Reporte vulnerabilidades em particular**: não divulgue detalhes de vulnerabilidades de segurança ou privacidade em uma Issue pública; fale primeiro com os mantenedores em particular e discuta publicamente após a correção.
- **Licença da contribuição**: ao enviar uma contribuição você concorda em publicá-la sob a licença MIT do Dushu e confirma ter os direitos necessários; código ou material de terceiros deve indicar origem e licença sem conflitar com a MIT.

## Agradecimentos

O Dushu se apoia na comunidade open source e agradece especialmente a dois projetos:

- **[Cognee](https://github.com/topoteretes/cognee)** — mecanismo de memória de conhecimento open source que fornece ao Dushu modelagem de conhecimento, índices de grafo e vetoriais, recuperação híbrida, memória de longo prazo e controle de permissões por conjunto de dados; é a base da camada de conhecimento privada do Dushu. Obrigado à equipe e à comunidade Cognee por impulsionar infraestrutura aberta de memória de conhecimento.
- **[Raft Design System](https://github.com/botiverse/raft-design)** — sistema de design e biblioteca de componentes de UI open source que dá ao Dushu uma linguagem unificada de layout desktop, componentes e interação. Obrigado à equipe e à comunidade Raft pelo compartilhamento aberto em design e engenharia.

Obrigado também a todos os mantenedores das dependências upstream. Cada projeto open source de terceiros segue sua própria licença.

## Licença

O Dushu é open source sob a licença [MIT](LICENSE).