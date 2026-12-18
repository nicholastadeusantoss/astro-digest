# astro-digest 🔭

🌐 [nicholastadeusantoss.github.io/astro-digest](https://nicholastadeusantoss.github.io/astro-digest/) · [English version](https://nicholastadeusantoss.github.io/astro-digest/en/)

Pipeline em Python que acompanha diariamente os papers novos do **arXiv astro-ph**, escolhe os 3 mais relevantes para ciência de dados aplicada à astrofísica, resume em português com o Claude e entrega por e-mail e num site.

> **Status:** Fase 1 (coletor) concluída e Fase 2 (resumos em PT-BR com Claude) integrada. Baixa os papers anunciados no dia, salva em SQLite sem duplicatas e gera resumos estruturados em JSON com checagem de fidelidade.

## Como funciona

```
rss.arxiv.org/rss/<categoria>  ─┐
                                ├─► parsers ─► Paper ─► SQLite (papers + collection_runs)
export.arxiv.org/api/query  ────┘                              │
                                                               ▼
                                        Claude (JSON Schema) ─► validação + fidelidade ─► SQLite (summaries)
```

| Fonte | Quando usar | Observação |
|---|---|---|
| **RSS** (padrão) | Coleta diária | É exatamente o anúncio do dia (`new`, `cross`, `replace`). 1 requisição por categoria. Vazio em fins de semana e feriados. |
| **API** (`--source api`) | Preencher histórico | Busca por data de submissão nos últimos N dias, com paginação. |

Decisões de projeto:
- **Respeito aos limites do arXiv:** no mínimo 3 s entre requisições (o valor nunca fica abaixo disso, mesmo se o `.env` pedir), uma conexão por vez, `User-Agent` identificado e novas tentativas com espera em respostas 429/5xx.
- **Deduplicação:** a chave é o ID sem versão (`2412.01234`). Se chegar uma versão mais nova (v2, v3), título e abstract são atualizados; versões antigas nunca sobrescrevem.
- **Rastreabilidade:** cada execução fica registrada em `collection_runs` (recebidos, novos e atualizados por categoria), o que já serve de base para um painel de estatísticas.
- **Sem dependências pesadas:** parsing com `xml.etree` da biblioteca padrão; só `requests` e `python-dotenv`.

## Instalação

Requer Python 3.10+ (no macOS, prefira `brew install python@3.12` ao Python 3.9 do sistema).

```bash
git clone https://github.com/nicholastadeusantoss/astro-digest.git
cd astro-digest
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # ajuste categorias e User-Agent
```

## Uso

```bash
# Papers anunciados hoje nas categorias do .env
python -m astro_digest collect

# Escolher categorias na hora
python -m astro_digest collect -c astro-ph.CO astro-ph.GA astro-ph.HE astro-ph.IM

# Ver sem salvar
python -m astro_digest collect --dry-run

# Preencher histórico: submissões dos últimos 7 dias via API
python -m astro_digest collect --source api --days 7

# Listar os últimos papers salvos
python -m astro_digest show -n 20
```

Exemplo de saída:

```
INFO astro-ph.CO: 41 recebidos, 41 novos, 0 atualizados.
INFO Total no banco: 41 papers (41 novos nesta execução).
```

### Resumos em português (Fase 2)

Cada resumo segue um formato fixo: título em PT, o que fez, como fez, por que importa, termos técnicos explicados, tipo de estudo e nível de incerteza. O modelo só vê título e abstract, e uma checagem automática sinaliza números ou termos que não aparecem no abstract.

Há dois provedores, escolhidos por `LLM_PROVIDER` no `.env` ou por `--provider`:

| Provedor | Como autentica | Custo |
|---|---|---|
| `claude-code` (padrão) | Login do [Claude Code](https://code.claude.com) na máquina (`claude` → login uma vez) | Usa os limites da sua assinatura, sem cobrança por token |
| `api` | `ant auth login` ou `ANTHROPIC_API_KEY` | Cobrado por token no Claude Console |

```bash
python -m astro_digest summarize --estimate      # estima tokens e custo de API, sem chamar nada
python -m astro_digest summarize --offline -n 3  # testa o fluxo com resposta fixa
python -m astro_digest summarize -n 5            # resume os 5 papers pendentes mais recentes
python -m astro_digest summarize --provider api -n 5
python -m astro_digest summarize --ids 2612.08590
python -m astro_digest show -n 5                 # mostra papers com o resumo
```

Com `claude-code`, cada paper vira uma chamada `claude -p` com `--json-schema` (saída estruturada), ferramentas desligadas e uma pasta temporária vazia como diretório de trabalho. É mais lento que a API (alguns segundos por paper) e conta nos limites da assinatura.

Só são resumidos papers sem resumo (ou com versão nova no arXiv), então rodar de novo não gasta duas vezes. O `-n` (padrão 10) limita o custo de cada execução, e o custo acumulado aparece no fim.

**Custo aproximado por paper com `api`** (~1.600 tokens de entrada e ~600 de saída; confira os preços atuais na página de preços da Anthropic): Opus 5.5 ~US$ 0,018, Sonnet 5.5 ~US$ 0,009, Haiku 5.5 ~US$ 0,0005. Com ~30 papers por dia, dá entre ~US$ 0,50 e ~US$ 16 por mês, dependendo do modelo (`CLAUDE_MODEL`).

### Quando rodar

O arXiv anuncia os papers de domingo a quinta por volta das **20h (horário de Nova York)**, mas o **feed RSS chega bem depois**. A [documentação](https://info.arxiv.org/help/rss.html) diz meia-noite de Nova York, mas na prática o feed ainda estava vazio às 01h17 ET (03h17 em Brasília) e já estava cheio às 05h17 ET (07h17 em Brasília), em dezembro de 2026. Por isso o job diário roda às 06h30 em Brasília. Sexta e sábado à noite não há anúncio.

## Seleção dos 3 papers do dia (Fase 3)

O astro-ph inteiro tem 150 a 250 papers por dia. O comando `select` escolhe os N mais relevantes (padrão 3, `TOP_N`), com prioridade para **ciência de dados aplicada à astrofísica**:

1. **Palavras-chave** (`astro_digest/ranking.py`): pontua título e abstract por termos como *machine learning*, *simulation-based inference*, *normalizing flows*, *Gaussian process*, *MCMC*, *emulator*, *software*, e por listagem em categorias de métodos (`astro-ph.IM`, `cs.LG`, `stat.ML`, ...). É determinístico, não custa nada e serve de pré-filtro (até 200 candidatos) e de plano B.
2. **Reordenação pelo Claude**: uma única chamada por dia recebe os candidatos (título e trecho do abstract) e devolve os melhores com nota de ciência de dados (0 a 10), nota de relevância geral (0 a 10) e uma frase de "por que ler". IDs inventados são descartados; se a chamada falhar, valem as palavras-chave.
3. **Regra**: primeiro os papers com nota de dados >= 6; se houver menos de N, completa com os de maior relevância geral para a astrofísica.

Só os escolhidos são resumidos, o que reduz o custo para uns centavos por mês com Haiku. Cada paper é escolhido uma vez só (tabela `selections`).

```bash
python -m astro_digest collect -c astro-ph       # todo o astro-ph (uma requisição)
python -m astro_digest select                    # ou --no-llm para só palavras-chave
python -m astro_digest summarize --selected
python -m astro_digest digest --print            # o e-mail em texto; --send para enviar
```

## Execução diária automática (GitHub Actions)

O workflow [`.github/workflows/digest-diario.yml`](.github/workflows/digest-diario.yml) roda de segunda a sexta às 06h30 em Brasília, depois da atualização do feed RSS do arXiv, disparado de fora (veja [Agendamento](#agendamento-cron-joborg)). Ele:

1. restaura o banco SQLite do branch `data`, que guarda só os dados para não inchar o histórico do `main`;
2. roda os testes e coleta os papers do dia;
3. escolhe os 3 papers do dia (`select`), faz a análise de investigador de cada um (`analyze`) e a versão em inglês para o site (`translate --all`);
4. publica a lista do dia no resumo da execução, na aba Actions;
5. salva o banco atualizado de volta no branch `data`;
6. gera e publica o site no GitHub Pages.

**Configuração** (em Settings → Secrets and variables → Actions):

| Tipo | Nome | Para quê |
|---|---|---|
| Secret | `ANTHROPIC_API_KEY` | Resumos via API (modelo padrão no Actions: `claude-haiku-5-5`) |
| Secret | `CLAUDE_CODE_OAUTH_TOKEN` | Alternativa: resumos com a assinatura (gere com `claude setup-token`); tem prioridade sobre a chave |
| Variable | `ARXIV_CATEGORIES` | Opcional, padrão `astro-ph` (todas as subcategorias) |
| Variable | `TOP_N` | Opcional, quantos papers por dia (padrão 3) |
| Variable | `CLAUDE_MODEL` / `CLAUDE_CODE_MODEL` | Opcional, troca o modelo |

Sem nenhum dos dois segredos, o workflow só coleta. Para rodar na hora, use Actions → Digest diário → Run workflow.

Para baixar o banco: `git fetch origin data && git show origin/data:astro_digest.db > data/astro_digest.db`.

## Agendamento (cron-job.org)

O `on.schedule` do GitHub Actions nunca disparou neste repositório (dezembro de 2026), mesmo com o cron correto e os workflows ativos. Por isso os dois workflows são disparados de fora, pela API `workflow_dispatch`, com o serviço gratuito [cron-job.org](https://cron-job.org). Vantagem extra: o horário é cumprido no minuto, sem a fila do agendador do GitHub.

**1. Token do GitHub** (Settings da conta → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token):

- Repository access: *Only select repositories* → `astro-digest`
- Permissions → Repository permissions → **Actions: Read and write** (nada mais)
- Validade: a maior permitida. Anote quando vence: no vencimento os disparos param.

**2. Dois cronjobs no cron-job.org** (Create cronjob → aba *Advanced* para método, headers e corpo):

| Campo | Digest diário | Digest por e-mail |
|---|---|---|
| URL | `https://api.github.com/repos/nicholastadeusantoss/astro-digest/actions/workflows/digest-diario.yml/dispatches` | `.../actions/workflows/digest-email.yml/dispatches` |
| Horário | 06:30, seg–sex (só esse horário) | 07:00, seg–sex (só esse horário) |
| Fuso | America/Sao_Paulo | America/Sao_Paulo |
| Método | POST | POST |
| Corpo | `{"ref":"main"}` | `{"ref":"main"}` |

Headers (nos dois): `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`.

A resposta esperada é **HTTP 204** (o cron-job.org mostra no histórico do job). 401/403 = token errado ou sem permissão de Actions; 404 = nome do arquivo ou repo errado. Use "Test run" no cron-job.org para conferir na hora: a execução aparece na aba Actions.

## Análise de investigador (texto completo)

Os 3 papers escolhidos não recebem só um resumo: o comando `analyze` baixa o **texto completo** da versão HTML do arXiv (`arxiv.org/html/<id>`, com o abstract como plano B quando não existe) e aplica um protocolo de leitura em camadas:

1. **Triagem**: pergunta de pesquisa, lacuna e contribuição.
2. **Auditoria de método** com lente de ciência de dados: dados e amostras, técnicas, métricas, baselines e validação; riscos como vazamento de dados ou viés só quando o texto der base.
3. **Evidência rastreada**: cada resultado e cada crítica vem com o local (Seção, Tabela, Figura) e um **trecho literal** do paper.
4. **Crítica fundamentada**: limitações declaradas pelos autores ficam separadas das observações do modelo, e toda observação precisa de evidência.
5. **Síntese**: TL;DR, reprodutibilidade (código, dados, links) e "o que um cientista de dados aprende aqui".
6. **Guia de leitura em três passagens** (método de David Stuckler), pensado para quem quer ciência de dados em astrofísica e está começando a ler papers:
   - **Visão panorâmica**: veredito "vale ler a fundo", "vale um mergulho de 5 min" ou "basta o panorama", com o motivo, a dificuldade (acessível, intermediária, avançada) e uma dica para quando travar;
   - **Mergulho**: debate da área, pergunta de pesquisa, método e conclusão, uma ou duas frases cada;
   - **Visão de rua**: roteiro de 2 a 4 paradas (Seção, Tabela, Figura) com o que ler ou reconstruir em cada uma;
   - **Patinho de borracha**: o paper explicado sem jargão, como para um amigo.

**Checagem automática** (`astro_digest/analise/validacao.py`): cada trecho citado é procurado no texto-fonte (tolerando espaços, aspas, LaTeX e reticências), números da análise (inclusive no mergulho e no patinho de borracha) precisam existir no texto, links de código/dados precisam aparecer no paper e as seções, tabelas e figuras do roteiro precisam existir no texto completo. O resultado ("evidências conferidas: 4/5") e os avisos vão para o e-mail e para o site.

O cartão de cada paper segue a ordem das passagens: panorâmica, mergulho, sem jargão, ciência de dados e o roteiro da visão de rua; os detalhes (resultados com evidência, problema, método, limitações, críticas, reprodutibilidade, termos) vêm depois, recolhidos no site. Análises antigas (prompt `inv-v2`) continuam no formato anterior. Custo com Haiku: ~US$ 0,004 por paper (~15 mil tokens de entrada).

```bash
python -m astro_digest analyze                  # selecionados de hoje
python -m astro_digest analyze --ids 2612.09353 # um paper específico
python -m astro_digest analyze --no-fulltext    # só abstract
```

## Site (GitHub Pages)

🌐 **https://nicholastadeusantoss.github.io/astro-digest/**

Depois da seleção diária, o job `site` do workflow gera um site estático (`python -m astro_digest site --out site`) e publica no GitHub Pages, sem servidor e sem custo: página com os papers do dia, uma página por dia, arquivo e "sobre". Tema claro/escuro automático.

Para ativar uma vez: Settings → Pages → Source: **GitHub Actions**.

### Versão em inglês

O site tem as mesmas páginas em inglês em `/en/` (mesmos nomes de arquivo), com um seletor **PT | EN** no topo que troca de idioma na mesma página. A escolha fica salva no navegador; na primeira visita à página inicial, quem usa o navegador em outro idioma que não o português vai direto para `/en/`. O e-mail continua em português.

A análise é escrita em português e o comando `translate` faz uma **segunda chamada** que só traduz a análise já conferida (`astro_digest/analise/traducao.py`):

- o modelo recebe só a análise em PT e o motivo da seleção, não o paper, então não tem de onde tirar fatos novos;
- trechos citados, links, termos técnicos, tipo de estudo e nível de incerteza não passam pelo modelo: são copiados do original ("Tabela 1" vira "Table 1" por regra fixa);
- as listas precisam voltar com o mesmo número de itens, senão a tradução é rejeitada e refeita;
- números que aparecem só na versão em inglês viram aviso na página.

Custo com Haiku: ~US$ 0,001 por paper. Se a tradução de um paper falhar, a página em inglês mostra a análise em português com um aviso. A tradução é refeita sozinha quando a análise ou o motivo mudam.

```bash
python -m astro_digest translate          # selecionados de hoje
python -m astro_digest translate --all    # todos os dias que ainda não têm versão em inglês
```

## Digest por e-mail (7h)

O workflow [`.github/workflows/digest-email.yml`](.github/workflows/digest-email.yml) roda de segunda a sexta às 07:00 em Brasília, disparado de fora (veja [Agendamento](#agendamento-cron-joborg)). Ele lê o banco do branch `data`, monta um e-mail em HTML com os papers escolhidos no dia (com o motivo da escolha), com resumo, termos técnicos, nível de incerteza e avisos da checagem de fidelidade, e envia por SMTP. LaTeX dos títulos é convertido para texto (`$\Lambda$CDM` → `ΛCDM`).

Secrets necessários (Settings → Secrets and variables → Actions):

| Secret | Valor |
|---|---|
| `SMTP_USER` | Seu endereço Gmail |
| `SMTP_PASSWORD` | Uma [senha de app](https://myaccount.google.com/apppasswords) do Google (exige verificação em duas etapas), não a sua senha normal |
| `EMAIL_TO` | Opcional: destinatário, se for diferente do `SMTP_USER` |

Para outro provedor, defina `SMTP_HOST` e `SMTP_PORT` (SSL). Localmente:

```bash
python -m astro_digest digest --out digest.html          # só gera o HTML
python -m astro_digest digest --send                     # envia (usa SMTP_* do ambiente)
```

## Paper avulso (PDF ou arXiv)

Para analisar um paper fora da seleção do dia, no mesmo formato de três passagens, sem instalar nada:

1. Abra uma issue com o modelo **Analisar paper** (Issues → New issue). Arraste o PDF para a caixa ou cole o ID/link do arXiv. O nome do paper no título (depois de `[paper]`) é opcional e ajuda com PDFs sem metadados.
2. O workflow **Analisar paper avulso** baixa o PDF (ou o texto completo do arXiv), faz a análise, responde na issue com veredito, mergulho, explicação sem jargão e roteiro de leitura, fecha a issue, publica a página `avulsos/<id>.html` no site (listada no Arquivo) e manda por e-mail.

**Pelo site**: a página **Enviar** (`enviar.html`) tem uma área para arrastar o PDF ou colar o link do arXiv. Ela usa um token do GitHub seu (fine-grained, só este repositório, Contents e Actions em *Read and write*), colado uma vez e salvo só no navegador: sobe o PDF para o branch `entrada`, dispara o workflow e avisa quando a página da análise estiver no ar. O workflow apaga o PDF do branch ao terminar (ele continua no histórico do git, então use com papers abertos). Sem token, a página não faz nada.

Também dá para usar Actions → Analisar paper avulso → Run workflow, com um link do arXiv ou a URL de um PDF. Só issues abertas pelo dono do repositório disparam a análise (o repositório é público e cada análise usa o LLM). Papers avulsos ficam na tabela `on_demand` e não entram na seleção diária.

```bash
python -m astro_digest paper 2412.01234                    # arXiv
python -m astro_digest paper --pdf paper.pdf --title "..."  # PDF local
python -m astro_digest digest --paper pdf-1a2b3c4d5e --out avulso.html
```

## Configuração (`.env`)

| Variável | Padrão | Descrição |
|---|---|---|
| `ARXIV_CATEGORIES` | `astro-ph.CO` | Categorias separadas por vírgula |
| `ARXIV_ANNOUNCE_TYPES` | `new,cross` | Tipos do feed a guardar (`new`, `cross`, `replace`, `replace-cross`) |
| `DB_PATH` | `data/astro_digest.db` | Arquivo SQLite |
| `ARXIV_REQUEST_DELAY` | `3` | Segundos entre requisições (mínimo 3) |
| `USER_AGENT` | `astro-digest/0.1` | Identificação do cliente |
| `LLM_PROVIDER` | `claude-code` | `claude-code` (assinatura) ou `api` (chave da Anthropic) |
| `CLAUDE_CODE_MODEL` | (padrão do Claude Code) | Modelo no `claude-code`: `haiku`, `sonnet`, `opus` |
| `ANTHROPIC_API_KEY` | (vazio) | Chave da API do Claude, se não usar `ant auth login` |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Modelo no provedor `api` |
| `CLAUDE_EFFORT` | `low` | Esforço de raciocínio (`low`, `medium`, `high`) |
| `CLAUDE_FALLBACKS` | `1` | Refaz o pedido em outro modelo se houver recusa |

## Esquema do banco

`papers`: `arxiv_id` (PK), `version`, `title`, `authors` (JSON), `abstract`, `categories` (JSON), `primary_category`, `link`, `pdf_url`, `published`, `updated`, `announce_type`, `source`, `first_seen_at`, `last_seen_at`.

`collection_runs`: `run_at`, `category`, `source`, `fetched`, `inserted`, `updated`.

`selections`: `arxiv_id` (PK), `selected_on`, `rank`, `score_ds`, `score_geral`, `reason`, `method`.

`analyses`: `arxiv_id` (PK), `source` (fulltext/abstract), `analysis_json`, `evidence_found`/`evidence_total`, `warnings`, tokens e custo.

`on_demand`: papers avulsos (`arxiv_id` PK, `requested_at`, `request_ref` = link da issue).

`translations`: (`arxiv_id`, `lang`) (PK), `source_key` (hash da análise traduzida), `analysis_json`, `reason`, `warnings`, tokens e custo.

`summaries`: `arxiv_id` (PK), `paper_version`, `model`, `prompt_version`, `summary_json`, `fidelity_ok`, `warnings` (JSON), `input_tokens`, `output_tokens`, `cost_usd`, `created_at`.

```bash
sqlite3 data/astro_digest.db "SELECT primary_category, COUNT(*) FROM papers GROUP BY 1 ORDER BY 2 DESC;"
```

## Testes

```bash
python -m pytest -q
```

Os testes não chamam a API nem o arXiv: usam arquivos XML de exemplo e um provedor de LLM falso. Os XML ficam em `tests/fixtures/` (conteúdo fictício no formato do arXiv).

## Estrutura

```
astro_digest/
  config.py        # leitura do .env
  models.py        # dataclass Paper e normalização de IDs
  parsers.py       # RSS diário e API Atom -> Paper
  arxiv_client.py  # HTTP com limite de taxa e novas tentativas
  storage.py       # SQLite com deduplicação
  cli.py           # comandos collect, select, analyze, summarize, digest, site e show
  digest.py        # digest em HTML/texto e envio por SMTP
  ranking.py       # Fase 3: pontuação por palavras-chave + reordenação por LLM
  site.py          # site estático para o GitHub Pages
  fulltext.py      # texto completo a partir do HTML do arXiv
  analise/         # análise de investigador: schema, protocolo, checagem de evidências
  resumo/          # Fase 2: schema, prompt, provedores de LLM, validação e custo
tests/
```

## Roadmap

1. ✅ Coletor diário
2. ✅ Resumos em PT-BR via Claude com saída JSON (o que fez, como fez, por que importa), sem inventar resultados
3. ✅ Seleção diária dos 3 papers mais relevantes, com prioridade para ciência de dados
4. ✅ Execução diária automática (GitHub Actions)
5. ✅ Entrega: e-mail diário às 7h e site no GitHub Pages
6. Extras: glossário, tags por tema, busca no histórico, painel de estatísticas do astro-ph

## Créditos

Dados fornecidos pelo [arXiv](https://arxiv.org). *Thank you to arXiv for use of its open access interoperability.* Os metadados (título, autores, abstract) são do arXiv; respeite a licença de cada paper ao redistribuir conteúdo.
