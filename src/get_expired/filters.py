from __future__ import annotations

import re
from typing import Iterable

from get_expired.models import DomainRecord

_WORD_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", re.I)


def apply_filters(
    rows: Iterable[DomainRecord],
    *,
    tld: str | None = None,
    contains: str | None = None,
    keywords: list[str] | None = None,
    min_length: int | None = None,
    max_length: int | None = None,
    min_score: float | None = None,
    min_da: float | None = None,
    min_backlinks: int | None = None,
    min_age: float | None = None,
    max_price: float | None = None,
    dictionary_only: bool = False,
    exclude_numeric: bool = False,
    stages: set[str] | None = None,
    limit: int | None = None,
) -> list[DomainRecord]:
    tlds = None
    if tld:
        tlds = {p.strip().lower().lstrip(".") for p in tld.replace(" ", ",").split(",") if p.strip()}
    contains_l = contains.lower() if contains else None
    kws = [k.lower() for k in (keywords or []) if k.strip()]

    out: list[DomainRecord] = []
    for r in rows:
        if stages and r.stage not in stages:
            continue
        label = r.domain.rsplit(".", 1)[0] if "." in r.domain else r.domain
        rtld = (r.tld or (r.domain.rsplit(".", 1)[-1] if "." in r.domain else "")).lower().lstrip(".")
        if tlds and rtld not in tlds:
            continue
        if contains_l and contains_l not in r.domain:
            continue
        if kws and not any(k in r.domain for k in kws):
            continue
        if min_length is not None and len(label) < min_length:
            continue
        if max_length is not None and len(label) > max_length:
            continue
        if min_score is not None and (r.score is None or r.score < min_score):
            continue
        if min_da is not None and (r.domain_authority is None or r.domain_authority < min_da):
            continue
        if min_backlinks is not None and (r.backlinks is None or r.backlinks < min_backlinks):
            continue
        if min_age is not None and (r.age_years is None or r.age_years < min_age):
            continue
        if max_price is not None:
            price = r.price if r.price is not None else r.max_bid
            if price is not None and price > max_price:
                continue
        if exclude_numeric and label.isdigit():
            continue
        if dictionary_only and not _looks_wordlike(label):
            continue
        out.append(r)
        if limit is not None and len(out) >= limit:
            break
    return out


def _looks_wordlike(label: str) -> bool:
    if not _WORD_RE.match(label):
        return False
    if label.isdigit():
        return False
    # require some vowels for crude english-ish filter
    if not re.search(r"[aeiouy]", label, re.I):
        return False
    if len(label) < 3:
        return False
    return True


def dedupe_keep_order(rows: list[DomainRecord]) -> list[DomainRecord]:
    seen: set[str] = set()
    out: list[DomainRecord] = []
    for r in rows:
        if r.domain in seen:
            continue
        seen.add(r.domain)
        out.append(r)
    return out
