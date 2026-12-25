from __future__ import annotations

from typing import Any

import httpx

from get_expired.config import Settings
from get_expired.models import DomainRecord, normalize_domain, tld_of
from get_expired.providers.base import Provider, ProviderError

FREE_URL = "https://catchdoms.com/api/free/domains"
PAID_URL = "https://catchdoms.com/api/domains"
PENDING_URL = "https://catchdoms.com/api/pending-delete"


class CatchDomsFreeProvider(Provider):
    """
    Public free sample of live auctions / marketplace listings.
    No key. Rate-limited; free tier only shows a small name sample per response.
    """

    name = "catchdoms_free"
    requires_key = False
    stages = ("auction", "closeout", "backorder")

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    def available(self) -> bool:
        return True

    def fetch(self, **filters: Any) -> list[DomainRecord]:
        params = _build_params(filters, free=True)
        own = self._client is None
        client = self._client or httpx.Client(
            timeout=self.settings.timeout,
            headers={
                "User-Agent": self.settings.user_agent,
                "Accept": "application/json",
            },
            follow_redirects=True,
        )
        try:
            r = client.get(FREE_URL, params=params)
            if r.status_code == 429:
                raise ProviderError(
                    "catchdoms_free: rate limited (Too Many Attempts). Wait ~60s."
                )
            if r.status_code >= 400:
                raise ProviderError(
                    f"catchdoms_free: HTTP {r.status_code}: {r.text[:300]}"
                )
            data = r.json()
        finally:
            if own:
                client.close()
        return _parse_catchdoms_payload(data, provider=self.name)


class CatchDomsPaidProvider(Provider):
    """Full CatchDoms REST API (Bearer token). Pending-delete needs higher plan."""

    name = "catchdoms"
    requires_key = True
    stages = ("auction", "closeout", "backorder", "pending_delete", "dropped")

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    def available(self) -> bool:
        return bool(self.settings.catchdoms_api_key)

    def fetch(self, **filters: Any) -> list[DomainRecord]:
        if not self.settings.catchdoms_api_key:
            raise ProviderError(
                "catchdoms: set CATCHDOMS_API_KEY in /home/zino/apps/get_expired/.env"
            )
        stage = (filters.get("stage") or "auction").lower()
        own = self._client is None
        client = self._client or httpx.Client(
            timeout=self.settings.timeout,
            headers={
                "User-Agent": self.settings.user_agent,
                "Accept": "application/json",
                "Authorization": f"Bearer {self.settings.catchdoms_api_key}",
            },
            follow_redirects=True,
        )
        try:
            if stage in ("pending_delete", "pending-delete", "soon", "expiring"):
                params = _build_pending_params(filters)
                url = PENDING_URL
            else:
                params = _build_params(filters, free=False)
                if stage in ("dropped", "deleted", "regfree"):
                    params.setdefault("source", "regfree")
                url = PAID_URL
            r = client.get(url, params=params)
            if r.status_code == 401:
                raise ProviderError("catchdoms: unauthorized (bad API key)")
            if r.status_code == 403:
                raise ProviderError(
                    "catchdoms: forbidden — plan may not include this source "
                    f"({r.text[:200]})"
                )
            if r.status_code == 429:
                raise ProviderError("catchdoms: rate limited. Wait and retry.")
            if r.status_code >= 400:
                raise ProviderError(f"catchdoms: HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
        finally:
            if own:
                client.close()

        if stage in ("pending_delete", "pending-delete", "soon", "expiring"):
            return _parse_pending(data, provider=self.name)
        return _parse_catchdoms_payload(data, provider=self.name)


def _build_params(filters: dict[str, Any], *, free: bool) -> dict[str, Any]:
    params: dict[str, Any] = {}
    # free tier meta said visible_names ~10; still pass per_page
    limit = filters.get("limit") or filters.get("per_page") or (10 if free else 50)
    params["per_page"] = min(int(limit), 100 if not free else 50)
    if filters.get("page"):
        params["page"] = int(filters["page"])

    tld = filters.get("tld")
    if tld:
        # CatchDoms wants .com style sometimes; accept both
        t = str(tld).split(",")[0].strip().lower()
        if t and not t.startswith("."):
            t = f".{t}"
        params["tld"] = t

    mapping = {
        "contains": "contains",
        "source": "source",
        "type": "type",
        "score_min": "score_min",
        "tf_min": "tf_min",
        "cf_min": "cf_min",
        "da_min": "da_min",
        "rd_min": "rd_min",
        "age_min": "age_min",
        "price_min": "price_min",
        "price_max": "price_max",
        "language": "language",
        "has_backlinks": "has_backlinks",
        "has_bids": "has_bids",
    }
    for src, dst in mapping.items():
        if filters.get(src) is not None and filters.get(src) != "":
            params[dst] = filters[src]

    # stage → type convenience
    stage = (filters.get("stage") or "").lower()
    if stage in ("auction", "closeout", "backorder") and "type" not in params:
        params["type"] = stage

    if filters.get("has_backlinks") is True:
        params["has_backlinks"] = 1
    if filters.get("has_bids") is True:
        params["has_bids"] = 1

    return params


def _build_pending_params(filters: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {}
    limit = filters.get("limit") or filters.get("per_page") or 50
    params["per_page"] = min(int(limit), 100)
    if filters.get("page"):
        params["page"] = int(filters["page"])
    if filters.get("tld"):
        t = str(filters["tld"]).split(",")[0].strip().lower()
        if t and not t.startswith("."):
            t = f".{t}"
        params["tld"] = t
    if filters.get("status"):
        params["status"] = filters["status"]
    if filters.get("contains"):
        params["contains"] = filters["contains"]
    return params


def _parse_catchdoms_payload(data: Any, *, provider: str) -> list[DomainRecord]:
    if not isinstance(data, dict):
        raise ProviderError(f"{provider}: unexpected payload type {type(data)}")
    rows = data.get("data") or data.get("domains") or []
    out: list[DomainRecord] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = normalize_domain(str(row.get("name") or row.get("domain") or ""))
        if not name or "." not in name:
            continue
        dtype = str(row.get("type") or "auction").lower()
        stage = dtype if dtype in ("auction", "closeout", "backorder") else "auction"
        out.append(
            DomainRecord(
                domain=name,
                provider=provider,
                stage=stage,
                tld=(row.get("tld") or tld_of(name) or "").lstrip(".") or tld_of(name),
                source=row.get("source"),
                price=_f(row.get("price")),
                max_bid=_f(row.get("max_bid") or row.get("effective_price")),
                bids_count=_i(row.get("bids_count")),
                auction_end=row.get("auction_end_date") or row.get("auction_end"),
                score=_f(row.get("score")),
                age_years=_f(row.get("age")),
                domain_authority=_f(row.get("domain_authority")),
                backlinks=_i(row.get("backlinks_count") or row.get("backlinks")),
                referring_domains=_i(row.get("referring_domains")),
                language=row.get("language"),
                purchase_url=row.get("purchase_url"),
                extra={
                    k: row[k]
                    for k in ("note", "upsell", "pagerank", "wayback_snapshots")
                    if k in row
                },
            )
        )
    return out


def _parse_pending(data: Any, *, provider: str) -> list[DomainRecord]:
    if not isinstance(data, dict):
        # some APIs return list
        rows = data if isinstance(data, list) else []
    else:
        rows = data.get("data") or data.get("domains") or []
    out: list[DomainRecord] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = normalize_domain(str(row.get("name") or row.get("domain") or ""))
        if not name or "." not in name:
            continue
        out.append(
            DomainRecord(
                domain=name,
                provider=provider,
                stage="pending_delete",
                tld=tld_of(name),
                source=row.get("source") or "pending-delete",
                auction_end=row.get("drop_date") or row.get("predicted_drop_date"),
                extra={
                    k: row[k]
                    for k in row
                    if k
                    not in (
                        "name",
                        "domain",
                    )
                },
            )
        )
    return out


def _f(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _i(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
