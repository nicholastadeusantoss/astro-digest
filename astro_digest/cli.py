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
                    log.info("%s: feed vazio (fim de semana, feriado ou antes do anúncio das 20h ET).", category)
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


def cmd_show(args: argparse.Namespace, settings: Settings) -> int:
    with PaperStore(args.db or settings.db_path) as store:
        for p in store.latest(args.limit):
            authors = ", ".join(p["authors"][:3]) + (" et al." if len(p["authors"]) > 3 else "")
            print(f"{p['arxiv_id']} [{p['primary_category']}] {p['title']}\n    {authors}\n    {p['link']}\n")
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
