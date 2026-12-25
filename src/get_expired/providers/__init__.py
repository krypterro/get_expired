from __future__ import annotations

from get_expired.config import Settings
from get_expired.providers.base import Provider
from get_expired.providers.catchdoms import CatchDomsFreeProvider, CatchDomsPaidProvider
from get_expired.providers.whoisfreaks import (
    WhoisFreaksFreeProvider,
    WhoisFreaksPaidProvider,
)


def all_providers(settings: Settings) -> list[Provider]:
    return [
        WhoisFreaksFreeProvider(settings),
        CatchDomsFreeProvider(settings),
        WhoisFreaksPaidProvider(settings),
        CatchDomsPaidProvider(settings),
    ]


def get_provider(settings: Settings, name: str) -> Provider:
    key = name.strip().lower().replace("-", "_")
    aliases = {
        "wf_free": "whoisfreaks_free",
        "whoisfreaks-free": "whoisfreaks_free",
        "wf": "whoisfreaks",
        "cd_free": "catchdoms_free",
        "catchdoms-free": "catchdoms_free",
        "cd": "catchdoms",
    }
    key = aliases.get(key, key)
    for p in all_providers(settings):
        if p.name == key:
            return p
    known = ", ".join(p.name for p in all_providers(settings))
    raise KeyError(f"Unknown provider {name!r}. Known: {known}")


def default_providers_for_stage(settings: Settings, stage: str) -> list[Provider]:
    """Pick sensible providers that can answer for a stage, free-first."""
    stage = stage.lower()
    free_wf = WhoisFreaksFreeProvider(settings)
    free_cd = CatchDomsFreeProvider(settings)
    paid_wf = WhoisFreaksPaidProvider(settings)
    paid_cd = CatchDomsPaidProvider(settings)

    if stage in ("dropped", "deleted"):
        ordered = [paid_wf, free_wf, paid_cd]
    elif stage in ("expired", "expiring", "soon", "pending_delete"):
        ordered = [paid_cd, paid_wf, free_wf, free_cd]
    elif stage in ("auction", "closeout", "backorder"):
        ordered = [paid_cd, free_cd]
    else:
        ordered = [paid_cd, free_cd, paid_wf, free_wf]

    out: list[Provider] = []
    seen: set[str] = set()
    for p in ordered:
        if p.name in seen:
            continue
        if p.available():
            out.append(p)
            seen.add(p.name)
    return out
