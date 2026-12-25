from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class DomainRecord:
    """Normalized domain row across providers."""

    domain: str
    provider: str
    stage: str  # dropped | expired | auction | pending_delete | closeout | backorder | unknown
    tld: str | None = None
    source: str | None = None  # marketplace / registrar slug when known
    price: float | None = None
    max_bid: float | None = None
    bids_count: int | None = None
    auction_end: str | None = None
    score: float | None = None
    age_years: float | None = None
    domain_authority: float | None = None
    backlinks: int | None = None
    referring_domains: int | None = None
    language: str | None = None
    purchase_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        extra = d.pop("extra", {}) or {}
        # flatten a few useful extras without exploding schema
        for k, v in extra.items():
            if k not in d:
                d[k] = v
        return d


def normalize_domain(name: str) -> str:
    return name.strip().lower().rstrip(".")


def tld_of(domain: str) -> str | None:
    d = normalize_domain(domain)
    if "." not in d:
        return None
    return d.rsplit(".", 1)[-1]
