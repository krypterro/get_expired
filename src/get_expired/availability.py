from __future__ import annotations

"""Lightweight availability hints (not a registrar purchase API)."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Iterable

import httpx
import dns.resolver
import dns.exception


@dataclass(slots=True)
class AvailabilityHint:
    domain: str
    dns_present: bool | None
    rdap_status: str | None  # available | registered | unknown | error
    detail: str | None = None


def check_domains(
    domains: Iterable[str],
    *,
    concurrency: int = 16,
    timeout: float = 5.0,
    do_rdap: bool = True,
    do_dns: bool = True,
) -> list[AvailabilityHint]:
    items = list(dict.fromkeys(d.strip().lower().rstrip(".") for d in domains if d.strip()))
    if not items:
        return []

    out: dict[str, AvailabilityHint] = {
        d: AvailabilityHint(domain=d, dns_present=None, rdap_status=None) for d in items
    }

    def one(domain: str) -> AvailabilityHint:
        dns_present = _dns_signal(domain) if do_dns else None
        rdap_status, detail = (None, None)
        if do_rdap:
            rdap_status, detail = _rdap_status(domain, timeout=timeout)
        return AvailabilityHint(
            domain=domain,
            dns_present=dns_present,
            rdap_status=rdap_status,
            detail=detail,
        )

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futs = {pool.submit(one, d): d for d in items}
        for fut in as_completed(futs):
            try:
                h = fut.result()
            except Exception as e:  # noqa: BLE001
                d = futs[fut]
                h = AvailabilityHint(domain=d, dns_present=None, rdap_status="error", detail=str(e))
            out[h.domain] = h
    return [out[d] for d in items]


def _dns_signal(domain: str) -> bool | None:
    """True if A or NS exists. None on flaky resolver."""
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = ["1.1.1.1", "8.8.8.8", "9.9.9.9"]
    resolver.lifetime = 3.0
    resolver.timeout = 1.5
    fqdn = domain.rstrip(".") + "."
    transient = False
    for rdtype in ("A", "NS"):
        try:
            ans = resolver.resolve(fqdn, rdtype, raise_on_no_answer=False)
            if ans.rrset is not None and len(ans.rrset) > 0:
                return True
        except dns.resolver.NXDOMAIN:
            return False
        except (dns.exception.Timeout, dns.resolver.LifetimeTimeout, dns.resolver.NoNameservers, OSError):
            transient = True
        except dns.resolver.NoAnswer:
            continue
        except Exception:
            transient = True
    return None if transient else False


def _rdap_status(domain: str, *, timeout: float) -> tuple[str, str | None]:
    """
    Best-effort via rdap.org bootstrap.
    available ≈ 404 not found; registered ≈ 200 with object.
    """
    url = f"https://rdap.org/domain/{domain}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            r = client.get(url, headers={"Accept": "application/rdap+json, application/json"})
    except httpx.HTTPError as e:
        return "error", str(e)
    if r.status_code == 404:
        return "available", "rdap 404"
    if r.status_code == 200:
        try:
            data = r.json()
            statuses = data.get("status") or []
            return "registered", ",".join(statuses) if statuses else "rdap 200"
        except Exception:
            return "registered", "rdap 200"
    if r.status_code in (301, 302):
        return "unknown", f"rdap redirect {r.status_code}"
    return "unknown", f"rdap {r.status_code}"
