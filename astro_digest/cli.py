"""Linha de comando: `python -m astro_digest collect` e `python -m astro_digest show`."""

from __future__ import annotations

import argparse
import logging
import sys

from astro_digest.arxiv_client import ArxivClient
from astro_digest.config import Settings
from astro_digest.storage import PaperStore

log = logging.getLogger("astro_digest")


def cmd_collect(args: argparse.Namespace, settings: Settings) -> int:
    categories = args.categories or settings.categories
    client = ArxivClient(settings.user_agent, settings.request_delay)
    total_new = 0
    with PaperStore(args.db or settings.db_path) as store:
        for category in categories:
            if args.source == "rss":
                papers = client.fetch_daily(category)
                papers = [p for p in papers if p.announce_type in settings.announce_types]
                if not papers:
                    log.info("%s: feed vazio (fim de semana, feriado ou antes da atualização do RSS do arXiv).", category)
            else:
                papers = client.fetch_recent(category, days=args.days, max_results=args.max_results)

            if args.dry_run:
                for p in papers:
                    print(f"[{p.announce_type or p.source}] {p.arxiv_id}  {p.title}")
                log.info("%s: %d papers (dry-run, nada salvo).", category, len(papers))
                continue

            inserted, updated = store.save(papers)
            store.log_run(category, args.source, len(papers), inserted, updated)
            total_new += inserted
            log.info("%s: %d recebidos, %d novos, %d atualizados.", category, len(papers), inserted, updated)
        if not args.dry_run:
            log.info("Total no banco: %d papers (%d novos nesta execução).", store.count(), total_new)
    return 0


def _make_provider(offline: bool, name: str | None = None, max_tokens: int = 4000):
    import os

    from astro_digest.resumo import ClaudeCodeProvider, ClaudeProvider, FakeProvider

    if offline:
        return FakeProvider()
    name = name or os.getenv("LLM_PROVIDER", "claude-code")
    if name == "claude-code":
        return ClaudeCodeProvider()
    if name == "api":
        return ClaudeProvider(max_tokens=max_tokens)
    raise ValueError(f"LLM_PROVIDER inválido: {name!r} (use 'api' ou 'claude-code')")


def cmd_summarize(args: argparse.Namespace, settings: Settings) -> int:
    from astro_digest.resumo import ResumoInvalido, resumir_paper
    from astro_digest.resumo.custo import Uso, custo_usd, estimar_tokens_entrada
    from astro_digest.resumo.prompt import SYSTEM_PROMPT, build_user_message
    from astro_digest.resumo.providers import ErroProvider

    with PaperStore(args.db or settings.db_path) as store:
        ids = args.ids
        if args.selected:
            ids = [p["arxiv_id"] for p in store.selection(_today())]
            if not ids:
                log.info("Nenhum paper selecionado hoje. Rode `select` antes.")
                return 0
        papers = store.pending_summaries(limit=args.limit, ids=ids)
        if not papers:
            log.info("Nenhum paper pendente de resumo. Rode `collect` antes.")
            return 0

        if args.estimate:
            import os

            model = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
            tokens_in = sum(
                estimar_tokens_entrada(SYSTEM_PROMPT + build_user_message(p["title"], p["abstract"], p["categories"]))
                for p in papers
            )
            uso = Uso(tokens_in, 600 * len(papers))  # ~600 tokens de saída por resumo
            try:
                cost = f"US$ {custo_usd(model, uso):.4f}"
            except KeyError:
                cost = "sem preço cadastrado"
            log.info("%d papers pendentes, ~%d tokens de entrada (estimativa offline). %s: %s.",
                     len(papers), tokens_in, model, cost)
            return 0

        provider = _make_provider(args.offline, args.provider)
        ok = failed = 0
        spent = 0.0
        for p in papers:
            try:
                result = resumir_paper(p["title"], p["abstract"], provider, categorias=p["categories"])
            except (ResumoInvalido, ErroProvider, ValueError) as exc:
                failed += 1
                log.warning("%s: resumo falhou: %s", p["arxiv_id"], exc)
                continue
            data = result.to_dict()
            store.save_summary(p["arxiv_id"], p["version"], data)
            ok += 1
            spent += result.custo_usd
            flag = "" if result.fidelidade.ok else "  [avisos de fidelidade]"
            print(f"{p['arxiv_id']}  {result.resumo.titulo_pt}{flag}\n    {result.resumo.o_que_fez}\n")
        log.info("%d resumidos, %d falharam. Custo desta execução: US$ %.4f (total acumulado: US$ %.4f).",
                 ok, failed, spent, store.total_cost())
    return 0 if failed == 0 else 1


def _today() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).date().isoformat()


def cmd_select(args: argparse.Namespace, settings: Settings) -> int:
    import os

    from astro_digest.ranking import choose

    top = args.top or int(os.getenv("TOP_N", "3"))
    with PaperStore(args.db or settings.db_path) as store:
        if store.selection(_today()) and not args.force:
            log.info("Já existe seleção para hoje (%s); use --force para refazer.", _today())
            return 0
        if args.force:
            store.clear_selection(_today())
        papers = store.candidates(hours=args.hours)
        if not papers:
            log.info("Nenhum candidato novo nas últimas %dh.", args.hours)
            return 0
        provider = None if args.no_llm else _make_provider(args.offline, args.provider)
        picks = choose(papers, provider=provider, top=top, log=log)
        store.save_selection(_today(), picks)
    log.info("%d candidatos, %d selecionados:", len(papers), len(picks))
    for i, p in enumerate(picks, 1):
        print(f"{i}. {p.arxiv_id}  dados={p.score_ds:g} geral={p.score_geral:g} [{p.method}]  {p.motivo}")
    return 0


def cmd_analyze(args: argparse.Namespace, settings: Settings) -> int:
    """Análise de investigador (texto completo) dos papers selecionados hoje ou de --ids."""
    from astro_digest.analise import analisar_paper
    from astro_digest.fulltext import fetch_fulltext
    from astro_digest.resumo import ResumoInvalido
    from astro_digest.resumo.providers import ErroProvider

    with PaperStore(args.db or settings.db_path) as store:
        ids = args.ids or [p["arxiv_id"] for p in store.selection(_today())]
        papers = store.pending_analyses(ids)
        if not papers:
            log.info("Nada a analisar (sem seleção hoje ou já analisados).")
            return 0
        if args.offline:
            from astro_digest.analise import exemplo_offline_json
            from astro_digest.resumo import FakeProvider

            provider = FakeProvider(exemplo_offline_json())
        else:
            provider = _make_provider(False, args.provider, max_tokens=8000)
        client = None if (args.no_fulltext or args.offline) else ArxivClient(settings.user_agent, settings.request_delay)
        ok = failed = 0
        spent = 0.0
        for p in papers:
            texto, origem = fetch_fulltext(client, p["arxiv_id"], p["version"]) if client else (None, "")
            try:
                r = analisar_paper(p["title"], p["abstract"], provider, fulltext=texto, categorias=p["categories"])
            except (ResumoInvalido, ErroProvider, ValueError) as exc:
                failed += 1
                log.warning("%s: análise falhou: %s", p["arxiv_id"], exc)
                continue
            store.save_analysis(p["arxiv_id"], p["version"], r.to_dict())
            ok += 1
            spent += r.custo_usd
            log.info("%s [%s] evidências %d/%d  %s", p["arxiv_id"], origem or r.fonte, r.evidencias.encontrados,
                     r.evidencias.total, r.analise.tldr)
        log.info("%d analisados, %d falharam. Custo: US$ %.4f (acumulado US$ %.4f).", ok, failed, spent, store.total_cost())
    return 0 if failed == 0 else 1


def cmd_translate(args: argparse.Namespace, settings: Settings) -> int:
    """Versão em inglês das análises já feitas (seleção de hoje, ou de todos os dias com --all)."""
    from astro_digest.analise.traducao import chave_origem, exemplo_offline_json, traduzir_analise
    from astro_digest.resumo import FakeProvider, ResumoInvalido
    from astro_digest.resumo.providers import ErroProvider

    with PaperStore(args.db or settings.db_path) as store:
        days = store.selection_days() if args.all else [_today()]
        pending = []
        for day in days:
            for p in store.selection(day):
                if not p["analysis"]:
                    continue
                key = chave_origem(p["analysis"]["analysis"], p["reason"])
                t = p["translation_en"]
                if args.force or not t or t["source_key"] != key:
                    pending.append((p, key))
        if not pending:
            log.info("Nada a traduzir (sem análises novas).")
            return 0
        provider = None if args.offline else _make_provider(False, args.provider, max_tokens=6000)
        ok = failed = 0
        spent = 0.0
        for p, key in pending:
            analise = p["analysis"]["analysis"]
            prov = provider or FakeProvider(exemplo_offline_json(analise, p["reason"]))
            try:
                r = traduzir_analise(analise, p["reason"], prov)
            except (ResumoInvalido, ErroProvider, ValueError) as exc:
                failed += 1
                log.warning("%s: tradução falhou: %s", p["arxiv_id"], exc)
                continue
            store.save_translation(p["arxiv_id"], "en", key, r)
            ok += 1
            spent += r.custo_usd
            log.info("%s traduzido%s  %s", p["arxiv_id"], " (com avisos)" if r.avisos else "", r.analise_en["tldr"])
        log.info("%d traduzidos, %d falharam. Custo: US$ %.4f.", ok, failed, spent)
    return 0 if failed == 0 else 1


def cmd_paper(args: argparse.Namespace, settings: Settings) -> int:
    """Paper avulso (PDF ou arXiv): análise em três passagens, tradução e página própria no site."""
    import json
    import os
    from pathlib import Path

    from astro_digest import avulso
    from astro_digest.analise import analisar_paper, exemplo_offline_json
    from astro_digest.analise.traducao import chave_origem, traduzir_analise
    from astro_digest.digest import SITE_URL, render_markdown
    from astro_digest.fulltext import fetch_fulltext, pdf_to_text
    from astro_digest.resumo import FakeProvider, ResumoInvalido
    from astro_digest.resumo.providers import ErroProvider

    def falha(msg: str) -> int:
        log.error(msg)
        if args.out_json:
            Path(args.out_json).write_text(json.dumps({"ok": False, "erro": msg}, ensure_ascii=False), encoding="utf-8")
        return 1

    try:
        if args.pdf:
            data = Path(args.pdf).read_bytes()
            fonte = avulso.Fonte("pdf", args.ref or "")  # sem link público (PDF local ou enviado pelo site)
        else:
            texto_pedido = Path(args.from_file).read_text(encoding="utf-8") if args.from_file else (args.fonte or "")
            fonte = avulso.achar_fonte(texto_pedido)
            data = None
        if fonte.tipo == "pdf":
            data = data or avulso.baixar(fonte.valor, token=os.getenv("GITHUB_TOKEN"))
            texto = pdf_to_text(data)
            if len(texto) < 2_000:
                return falha("O PDF não tem texto extraível (é uma imagem escaneada?).")
            paper = avulso.paper_de_pdf(data, fonte.valor, texto, args.title)
            origem = "pdf"
        else:
            client = ArxivClient(settings.user_agent, settings.request_delay)
            paper = avulso.paper_do_arxiv(client, fonte.valor)
            texto, origem = (None, "") if args.offline else fetch_fulltext(client, paper.arxiv_id, paper.version)
    except Exception as exc:  # rede, PDF inválido, ID inexistente
        return falha(f"Não consegui ler o paper: {exc}")

    with PaperStore(args.db or settings.db_path) as store:
        store.save([paper])
        store.save_on_demand(paper.arxiv_id, args.ref or "")
        row = store.on_demand(paper.arxiv_id)[0]
        feita = row["analysis"]
        if args.force or not feita or feita["paper_version"] < paper.version or feita["source"] == "abstract":
            provider = (FakeProvider(exemplo_offline_json()) if args.offline
                        else _make_provider(False, args.provider, max_tokens=8000))
            try:
                r = analisar_paper(row["title"], row["abstract"], provider, fulltext=texto, categorias=row["categories"])
            except (ResumoInvalido, ErroProvider, ValueError) as exc:
                return falha(f"A análise falhou: {exc}")
            store.save_analysis(paper.arxiv_id, paper.version, r.to_dict())
            log.info("%s [%s] evidências %d/%d  %s", paper.arxiv_id, origem or r.fonte, r.evidencias.encontrados,
                     r.evidencias.total, r.analise.tldr)
        else:
            log.info("%s já tinha análise; use --force para refazer.", paper.arxiv_id)
        row = store.on_demand(paper.arxiv_id)[0]

        # versão em inglês para o site (se falhar, a página EN mostra o português com aviso)
        analise = row["analysis"]["analysis"]
        key = chave_origem(analise, "")
        t = row["translation_en"]
        if args.force or not t or t["source_key"] != key:
            try:
                from astro_digest.analise.traducao import exemplo_offline_json as fake_en
                prov = (FakeProvider(fake_en(analise, "")) if args.offline
                        else _make_provider(False, args.provider, max_tokens=6000))
                store.save_translation(paper.arxiv_id, "en", key, traduzir_analise(analise, "", prov))
            except (ResumoInvalido, ErroProvider, ValueError) as exc:
                log.warning("%s: tradução falhou: %s", paper.arxiv_id, exc)
        row = store.on_demand(paper.arxiv_id)[0]

    pagina = f"{SITE_URL}/avulsos/{paper.arxiv_id}.html"
    print(f"{paper.arxiv_id}\t{row['title']}\t{pagina}")
    if args.out_json:
        Path(args.out_json).write_text(json.dumps({
            "ok": True, "id": paper.arxiv_id, "titulo": row["title"], "pagina": pagina,
            "comentario": render_markdown(row, pagina),
        }, ensure_ascii=False), encoding="utf-8")
    return 0


def cmd_digest(args: argparse.Namespace, settings: Settings) -> int:
    from datetime import datetime
    from pathlib import Path

    from astro_digest.digest import clean_latex, recent_items, render_html, render_text, send_email

    with PaperStore(args.db or settings.db_path) as store:
        if args.paper:
            items = store.on_demand(args.paper)
        else:
            items = recent_items(store, hours=args.hours) if args.all else store.selection(_today())
    if not items:
        log.info("Nada para enviar hoje (sem seleção do dia: fim de semana, feriado ou coleta falhou).")
        return 0
    date = datetime.now().strftime("%d/%m/%Y")
    html, text = render_html(items, date), render_text(items, date)
    if args.print:
        print(text)
    if args.out:
        Path(args.out).write_text(html, encoding="utf-8")
        log.info("Digest salvo em %s (%d papers).", args.out, len(items))
    if args.send:
        subject = (f"🔭 Paper avulso · {clean_latex(items[0]['title'])[:80]}" if args.paper
                   else f"🔭 Digest astro-ph · {date} · {len(items)} papers")
        send_email(subject, html, text)
        log.info("Digest enviado por e-mail (%d papers).", len(items))
    return 0


def cmd_site(args: argparse.Namespace, settings: Settings) -> int:
    from astro_digest.site import build_site

    with PaperStore(args.db or settings.db_path) as store:
        n = build_site(store, args.out)
    log.info("Site gerado em %s/ (%d dias).", args.out, n)
    return 0


def cmd_show(args: argparse.Namespace, settings: Settings) -> int:
    with PaperStore(args.db or settings.db_path) as store:
        for p in store.latest(args.limit):
            authors = ", ".join(p["authors"][:3]) + (" et al." if len(p["authors"]) > 3 else "")
            print(f"{p['arxiv_id']} [{p['primary_category']}] {p['title']}\n    {authors}\n    {p['link']}")
            summary = store.get_summary(p["arxiv_id"])
            if summary:
                r = summary["summary"]
                print(f"    PT: {r['titulo_pt']}\n    O que fez: {r['o_que_fez']}\n"
                      f"    Incerteza: {r['incerteza']['nivel']}")
                if summary["warnings"]:
                    print(f"    Avisos: {'; '.join(summary['warnings'])}")
            print()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="astro-digest", description="Coletor diário do arXiv astro-ph.")
    parser.add_argument("--db", help="caminho do SQLite (padrão: DB_PATH do .env)")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("collect", help="baixa e salva os papers")
    c.add_argument("-c", "--categories", nargs="+", help="ex.: astro-ph.CO astro-ph.GA")
    c.add_argument("--source", choices=["rss", "api"], default="rss",
                   help="rss = anúncio do dia (padrão); api = últimos N dias por data de submissão")
    c.add_argument("--days", type=int, default=1, help="janela em dias para --source api")
    c.add_argument("--max-results", type=int, default=500, help="teto de papers por categoria na API")
    c.add_argument("--dry-run", action="store_true", help="mostra sem salvar")
    c.set_defaults(func=cmd_collect)

    r = sub.add_parser("summarize", help="resume em PT-BR os papers ainda sem resumo (Claude)")
    r.add_argument("-n", "--limit", type=int, default=10, help="máximo de papers nesta execução (controla custo)")
    r.add_argument("--ids", nargs="+", help="resumir só estes IDs do arXiv")
    r.add_argument("--selected", action="store_true", help="resumir só os papers selecionados hoje (`select`)")
    r.add_argument("--estimate", action="store_true", help="só estima tokens e custo, sem chamar a API")
    r.add_argument("--offline", action="store_true", help="usa resposta fixa (sem API, sem custo) para testar o fluxo")
    r.add_argument("--provider", choices=["api", "claude-code"],
                   help="api = chave da Anthropic; claude-code = sua assinatura via `claude -p` (padrão: LLM_PROVIDER, ou claude-code)")
    r.set_defaults(func=cmd_summarize)

    an = sub.add_parser("analyze", help="análise de investigador (texto completo) dos selecionados de hoje")
    an.add_argument("--ids", nargs="+", help="analisar estes IDs em vez da seleção do dia")
    an.add_argument("--no-fulltext", action="store_true", help="usar só o abstract")
    an.add_argument("--offline", action="store_true", help="LLM falso, sem rede (testes)")
    an.add_argument("--provider", choices=["api", "claude-code"])
    an.set_defaults(func=cmd_analyze)

    tr = sub.add_parser("translate", help="versão em inglês das análises (para o site bilíngue)")
    tr.add_argument("--all", action="store_true", help="todos os dias selecionados, não só hoje (backfill)")
    tr.add_argument("--force", action="store_true", help="refaz mesmo as traduções em dia")
    tr.add_argument("--offline", action="store_true", help="LLM falso, sem rede (testes)")
    tr.add_argument("--provider", choices=["api", "claude-code"])
    tr.set_defaults(func=cmd_translate)

    sel = sub.add_parser("select", help="escolhe os N papers do dia (prioriza ciência de dados)")
    sel.add_argument("--top", type=int, help="quantos papers (padrão TOP_N ou 3)")
    sel.add_argument("--hours", type=int, default=30, help="janela de papers coletados (padrão 30h)")
    sel.add_argument("--no-llm", action="store_true", help="só palavras-chave, sem chamar o LLM")
    sel.add_argument("--force", action="store_true", help="refaz a seleção de hoje (descarta a anterior)")
    sel.add_argument("--offline", action="store_true", help="LLM falso (testes)")
    sel.add_argument("--provider", choices=["api", "claude-code"])
    sel.set_defaults(func=cmd_select)

    d = sub.add_parser("digest", help="gera o digest dos papers mais recentes (HTML) e opcionalmente envia por e-mail")
    d.add_argument("--all", action="store_true", help="todos os papers recentes em vez da seleção do dia")
    d.add_argument("--hours", type=int, default=30, help="janela de papers coletados com --all (padrão 30h)")
    d.add_argument("--out", help="salva o HTML neste arquivo")
    d.add_argument("--print", action="store_true", help="mostra a versão em texto no terminal")
    d.add_argument("--send", action="store_true", help="envia por e-mail (SMTP_USER, SMTP_PASSWORD, EMAIL_TO)")
    d.add_argument("--paper", help="só este paper avulso (ID do comando `paper`)")
    d.set_defaults(func=cmd_digest)

    pa = sub.add_parser("paper", help="analisa um paper avulso (PDF ou arXiv) no formato do digest")
    pa.add_argument("fonte", nargs="?", help="ID ou link do arXiv, ou URL de um PDF")
    pa.add_argument("--from-file", help="acha o PDF/link do arXiv dentro deste arquivo de texto (ex.: corpo da issue)")
    pa.add_argument("--pdf", help="caminho de um PDF local")
    pa.add_argument("--title", help="título (PDFs costumam não trazer nos metadados)")
    pa.add_argument("--ref", default="", help="de onde veio o pedido (ex.: link da issue)")
    pa.add_argument("--force", action="store_true", help="refaz a análise mesmo se já existir")
    pa.add_argument("--offline", action="store_true", help="LLM falso, sem custo (testes)")
    pa.add_argument("--provider", choices=["api", "claude-code"])
    pa.add_argument("--out-json", help="grava o resultado (id, página, comentário em Markdown) neste arquivo")
    pa.set_defaults(func=cmd_paper)

    st = sub.add_parser("site", help="gera o site estático (GitHub Pages)")
    st.add_argument("--out", default="site", help="pasta de saída (padrão: site)")
    st.set_defaults(func=cmd_site)

    s = sub.add_parser("show", help="lista os papers mais recentes do banco")
    s.add_argument("-n", "--limit", type=int, default=10)
    s.set_defaults(func=cmd_show)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    try:
        return args.func(args, Settings.from_env())
    except Exception as exc:  # mensagem curta para o usuário; traceback com -v
        log.error("%s", exc, exc_info=args.verbose)
        return 1


if __name__ == "__main__":
    sys.exit(main())
