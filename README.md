# astro-digest 🔭

Pipeline que acompanha diariamente os papers novos do **arXiv astro-ph** e (nas próximas fases) gera resumos em português com um LLM.

> **Status:** Fase 1 (MVP do coletor) concluída. Baixa os papers anunciados no dia, salva em SQLite e evita duplicatas.

## Como funciona

```
rss.arxiv.org/rss/<categoria>  ─┐
                                ├─► parsers ─► Paper ─► SQLite (papers + collection_runs)
export.arxiv.org/api/query  ────┘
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

Requer Python 3.10+.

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

### Quando rodar

O arXiv anuncia os papers de domingo a quinta por volta das **20h (horário de Nova York)**, ou seja, cerca de **22h em Brasília**. Rodar depois disso, ou na manhã seguinte, pega o anúncio do dia. Sexta e sábado à noite não há anúncio.

## Configuração (`.env`)

| Variável | Padrão | Descrição |
|---|---|---|
| `ARXIV_CATEGORIES` | `astro-ph.CO` | Categorias separadas por vírgula |
| `ARXIV_ANNOUNCE_TYPES` | `new,cross` | Tipos do feed a guardar (`new`, `cross`, `replace`, `replace-cross`) |
| `DB_PATH` | `data/astro_digest.db` | Arquivo SQLite |
| `ARXIV_REQUEST_DELAY` | `3` | Segundos entre requisições (mínimo 3) |
| `USER_AGENT` | `astro-digest/0.1` | Identificação do cliente |

## Esquema do banco

`papers`: `arxiv_id` (PK), `version`, `title`, `authors` (JSON), `abstract`, `categories` (JSON), `primary_category`, `link`, `pdf_url`, `published`, `updated`, `announce_type`, `source`, `first_seen_at`, `last_seen_at`.

`collection_runs`: `run_at`, `category`, `source`, `fetched`, `inserted`, `updated`.

```bash
sqlite3 data/astro_digest.db "SELECT primary_category, COUNT(*) FROM papers GROUP BY 1 ORDER BY 2 DESC;"
```

## Testes

```bash
python -m pytest -q
```

Os testes usam arquivos XML de exemplo em `tests/fixtures/` (conteúdo fictício no formato do arXiv), então rodam sem internet.

## Estrutura

```
astro_digest/
  config.py        # leitura do .env
  models.py        # dataclass Paper e normalização de IDs
  parsers.py       # RSS diário e API Atom -> Paper
  arxiv_client.py  # HTTP com limite de taxa e novas tentativas
  storage.py       # SQLite com deduplicação
  cli.py           # comandos collect e show
tests/
```

## Roadmap

1. ✅ Coletor diário (este MVP)
2. Resumos em PT-BR via LLM com saída JSON (o que fez, como fez, por que importa), sem inventar resultados
3. Filtro e ranking por palavras-chave, categorias e autores
4. Execução diária automática (GitHub Actions)
5. Entrega: HTML/Markdown, e-mail, Telegram ou GitHub Pages
6. Extras: glossário, tags por tema, busca no histórico, painel de estatísticas do astro-ph

## Créditos

Dados fornecidos pelo [arXiv](https://arxiv.org). *Thank you to arXiv for use of its open access interoperability.* Os metadados (título, autores, abstract) são do arXiv; respeite a licença de cada paper ao redistribuir conteúdo.
