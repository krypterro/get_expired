from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from typing import Any

import httpx

from get_expired.config import Settings
from get_expired.models import DomainRecord, normalize_domain, tld_of
from get_expired.providers.base import Provider, ProviderError

# Public daily free feeds (domain-only, ~10k each). No API key.
GITHUB_LATEST_EXPIRED = (
    "https://raw.githubusercontent.com/WhoisFreaks/daily-expired-and-dropped-domains/"
    "main/0-latest-free-expired-domains.csv"
)
GITHUB_LATEST_DROPPED = (
    "https://raw.githubusercontent.com/WhoisFreaks/daily-expired-and-dropped-domains/"
    "main/0-latest-free-dropped-domains.csv"
)
GITHUB_DATED = (
    "https://raw.githubusercontent.com/WhoisFreaks/daily-expired-and-dropped-domains/"
    "main/{date}-free-{kind}-domains.csv"
)

# Paid file download API (needs WHOISFREAKS_API_KEY)
WF_FILE_EXPIRED = "https://files.whoisfreaks.com/v3.1/download/domainer/expired"
WF_FILE_DELETED = "https://files.whoisfreaks.com/v3.1/download/domainer/deleted"


class WhoisFreaksFreeProvider(Provider):
    """GitHub public CSV: free expired + dropped lists (~10k/day each)."""

    name = "whoisfreaks_free"
    requires_key = False
    stages = ("expired", "dropped")

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    def available(self) -> bool:
        return True

    def _http(self) -> httpx.Client:
        if self._client is not None:
            return self._client
        return httpx.Client(
            timeout=self.settings.timeout,
            headers={"User-Agent": self.settings.user_agent},
            follow_redirects=True,
        )

    def fetch(self, **filters: Any) -> list[DomainRecord]:
        stage = (filters.get("stage") or "both").lower()
        day = filters.get("date")  # YYYY-MM-DD or None for latest
        limit = filters.get("limit")
        tlds = _normalize_tlds(filters.get("tld"))
        contains = (filters.get("contains") or "").strip().lower() or None
        min_len = filters.get("min_length")
        max_len = filters.get("max_length")

        urls: list[tuple[str, str]] = []
        if stage in ("expired", "both", "all", "soon", "expiring"):
            urls.append(("expired", self._url("expired", day)))
        if stage in ("dropped", "deleted", "both", "all"):
            urls.append(("dropped", self._url("dropped", day)))
        if not urls:
            urls = [
                ("expired", self._url("expired", day)),
                ("dropped", self._url("dropped", day)),
            ]

        own_client = self._client is None
        client = self._http()
        out: list[DomainRecord] = []
        try:
            for stage_name, url in urls:
                try:
                    r = client.get(url)
                    r.raise_for_status()
                except httpx.HTTPError as e:
                    raise ProviderError(f"{self.name}: failed {url}: {e}") from e
                text = r.text
                domains = _parse_domain_list_csv(text)
                for d in domains:
                    if contains and contains not in d:
                        continue
                    tld = tld_of(d)
                    if tlds and (tld is None or tld not in tlds):
                        continue
                    label = d.rsplit(".", 1)[0] if "." in d else d
                    if min_len is not None and len(label) < int(min_len):
                        continue
                    if max_len is not None and len(label) > int(max_len):
                        continue
                    out.append(
                        DomainRecord(
                            domain=d,
                            provider=self.name,
                            stage=stage_name,
                            tld=tld,
                            source="whoisfreaks_github",
                        )
                    )
                    if limit is not None and len(out) >= int(limit):
                        return out[: int(limit)]
        finally:
            if own_client:
                client.close()
        return out

    @staticmethod
    def _url(kind: str, day: str | None) -> str:
        if not day:
            return GITHUB_LATEST_EXPIRED if kind == "expired" else GITHUB_LATEST_DROPPED
        # allow yesterday default helpers
        if day in ("yesterday", "y"):
            day = (date.today() - timedelta(days=1)).isoformat()
        return GITHUB_DATED.format(date=day, kind=kind)


class WhoisFreaksPaidProvider(Provider):
    """Full WhoisFreaks file API (requires API key + subscription for full feeds)."""

    name = "whoisfreaks"
    requires_key = True
    stages = ("expired", "dropped")

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    def available(self) -> bool:
        return bool(self.settings.whoisfreaks_api_key)

    def fetch(self, **filters: Any) -> list[DomainRecord]:
        if not self.settings.whoisfreaks_api_key:
            raise ProviderError(
                "whoisfreaks: set WHOISFREAKS_API_KEY in /home/zino/apps/get_expired/.env"
            )
        stage = (filters.get("stage") or "dropped").lower()
        day = filters.get("date")
        whois = bool(filters.get("whois", False))
        cleaned = bool(filters.get("cleaned", False))
        limit = filters.get("limit")
        tlds = _normalize_tlds(filters.get("tld"))
        contains = (filters.get("contains") or "").strip().lower() or None

        if stage in ("expired", "expiring", "soon", "pending_delete"):
            base = WF_FILE_EXPIRED
            stage_name = "expired"
            if cleaned:
                base = base.rstrip("/") + "/cleaned"
        else:
            base = WF_FILE_DELETED
            stage_name = "dropped"

        params: dict[str, str] = {"apiKey": self.settings.whoisfreaks_api_key}
        if whois and not cleaned:
            params["whois"] = "true"
        if day:
            params["date"] = day

        own = self._client is None
        client = self._client or httpx.Client(
            timeout=self.settings.timeout,
            headers={"User-Agent": self.settings.user_agent},
            follow_redirects=True,
        )
        try:
            r = client.get(base, params=params)
            if r.status_code == 401:
                raise ProviderError("whoisfreaks: unauthorized (bad API key)")
            if r.status_code == 402:
                raise ProviderError(
                    "whoisfreaks: payment/credits required for this feed "
                    "(free GitHub feed still works via whoisfreaks_free)"
                )
            if r.status_code >= 400:
                raise ProviderError(
                    f"whoisfreaks: HTTP {r.status_code}: {r.text[:300]}"
                )
            ctype = (r.headers.get("content-type") or "").lower()
            body = r.content
            text = _maybe_unzip_to_text(body, ctype, r.headers)
            rows = _parse_wf_table(text)
        finally:
            if own:
                client.close()

        out: list[DomainRecord] = []
        for row in rows:
            domain = normalize_domain(row.get("domain") or row.get("domain_name") or "")
            if not domain or "." not in domain:
                # single-column free-style
                if len(row) == 1:
                    domain = normalize_domain(next(iter(row.values())))
            if not domain or "." not in domain:
                continue
            if contains and contains not in domain:
                continue
            tld = tld_of(domain)
            if tlds and (tld is None or tld not in tlds):
                continue
            extra = {k: v for k, v in row.items() if k not in ("domain", "domain_name")}
            out.append(
                DomainRecord(
                    domain=domain,
                    provider=self.name,
                    stage=stage_name,
                    tld=tld,
                    source="whoisfreaks_api",
                    extra=extra,
                )
            )
            if limit is not None and len(out) >= int(limit):
                break
        return out


def _normalize_tlds(raw: Any) -> set[str] | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (list, tuple, set)):
        parts = list(raw)
    else:
        parts = str(raw).replace(" ", ",").split(",")
    out = {p.strip().lower().lstrip(".") for p in parts if p and str(p).strip()}
    return out or None


def _parse_domain_list_csv(text: str) -> list[str]:
    """Parse one-domain-per-line or single-column CSV."""
    out: list[str] = []
    seen: set[str] = set()
    sample = text[:2000]
    # detect header
    first = text.splitlines()[0].strip().lower() if text.strip() else ""
    has_header = first in ("domain", "domain_name", "domains") or "," in first and "domain" in first

    if has_header and "," in sample:
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            val = row.get("domain") or row.get("domain_name") or row.get("Domain")
            if not val:
                # first column
                val = next(iter(row.values()), None)
            if not val:
                continue
            d = normalize_domain(str(val))
            if "." not in d or d in seen:
                continue
            seen.add(d)
            out.append(d)
        return out

    for line in text.splitlines():
        line = line.strip().strip('"')
        if not line or line.startswith("#"):
            continue
        if "," in line:
            line = line.split(",", 1)[0].strip().strip('"')
        d = normalize_domain(line)
        if "." not in d or d in seen:
            continue
        # skip obvious headers
        if d in ("domain", "domain_name"):
            continue
        seen.add(d)
        out.append(d)
    return out


def _parse_wf_table(text: str) -> list[dict[str, str]]:
    if not text.strip():
        return []
    # try dict csv
    try:
        sample = text.splitlines()[0]
        if "," in sample and any(
            h in sample.lower() for h in ("domain", "tld", "name")
        ):
            return list(csv.DictReader(io.StringIO(text)))
    except Exception:
        pass
    return [{"domain": d} for d in _parse_domain_list_csv(text)]


def _maybe_unzip_to_text(body: bytes, ctype: str, headers: Any) -> str:
    import zipfile

    disp = str(headers.get("content-disposition") or "").lower()
    if (
        body[:2] == b"PK"
        or "zip" in ctype
        or disp.endswith(".zip")
        or ".zip" in disp
    ):
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            if not names:
                return ""
            # prefer csv
            names.sort(key=lambda n: (0 if n.lower().endswith(".csv") else 1, n))
            return zf.read(names[0]).decode("utf-8", errors="replace")
    return body.decode("utf-8", errors="replace")
