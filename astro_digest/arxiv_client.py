"""Cliente HTTP do arXiv com limite de taxa e novas tentativas.

Regras do arXiv (https://info.arxiv.org/help/api/tou.html):
  * no máximo 1 requisição a cada 3 segundos;
  * uma única conexão por vez;
  * identifique seu cliente.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import requests

from astro_digest.models import Paper
from astro_digest.parsers import parse_atom, parse_rss

log = logging.getLogger(__name__)

RSS_URL = "https://rss.arxiv.org/rss/{category}"
API_URL = "https://export.arxiv.org/api/query"


class RateLimiter:
    """Garante um intervalo mínimo entre chamadas (compartilhado pelo cliente)."""

    def __init__(self, min_interval: float, clock=time.monotonic, sleep=time.sleep):
        self.min_interval = min_interval
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None:
            remaining = self.min_interval - (self._clock() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()


class ArxivClient:
    def __init__(self, user_agent: str, request_delay: float = 3.0, max_retries: int = 3, timeout: float = 30.0):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent
        self.limiter = RateLimiter(request_delay)
        self.max_retries = max_retries
        self.timeout = timeout

    def _get(self, url: str, params: dict | None = None) -> bytes:
        for attempt in range(1, self.max_retries + 1):
            self.limiter.wait()
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                log.warning("Falha de rede (%s/%s): %s", attempt, self.max_retries, exc)
                wait = 5 * attempt
            else:
                if resp.status_code == 200:
                    return resp.content
                if resp.status_code in (429, 500, 502, 503, 504):
                    retry_after = resp.headers.get("Retry-After", "")
                    wait = int(retry_after) if retry_after.isdigit() else 10 * attempt
                    log.warning("HTTP %s do arXiv (%s/%s); aguardando %ss", resp.status_code, attempt, self.max_retries, wait)
                else:
                    resp.raise_for_status()
            if attempt < self.max_retries:
                time.sleep(wait)
        raise RuntimeError(f"arXiv não respondeu após {self.max_retries} tentativas: {url}")

    def fetch_daily(self, category: str) -> list[Paper]:
        """Papers anunciados hoje na categoria (feed RSS oficial; vazio em fins de semana/feriados)."""
        return parse_rss(self._get(RSS_URL.format(category=category)))

    def fetch_recent(self, category: str, days: int = 1, page_size: int = 100, max_results: int = 500) -> list[Paper]:
        """Papers submetidos nos últimos `days` dias via API (útil para preencher histórico)."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        collected: list[Paper] = []
        start = 0
        while start < max_results:
            params = {
                "search_query": f"cat:{category}",
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "start": start,
                "max_results": min(page_size, max_results - start),
            }
            papers, total = parse_atom(self._get(API_URL, params))
            if not papers:
                break
            for paper in papers:
                if datetime.fromisoformat(paper.published.replace("Z", "+00:00")) < cutoff:
                    return collected
                collected.append(paper)
            start += len(papers)
            if start >= total:
                break
        return collected
