from __future__ import annotations

from get_expired.filters import apply_filters, dedupe_keep_order
from get_expired.models import DomainRecord


def test_dedupe() -> None:
    rows = [
        DomainRecord("a.com", "p", "dropped"),
        DomainRecord("a.com", "p", "expired"),
        DomainRecord("b.com", "p", "dropped"),
    ]
    out = dedupe_keep_order(rows)
    assert [r.domain for r in out] == ["a.com", "b.com"]


def test_filters_tld_and_length() -> None:
    rows = [
        DomainRecord("ab.com", "p", "dropped", tld="com"),
        DomainRecord("abcdef.net", "p", "dropped", tld="net"),
        DomainRecord("xyz.io", "p", "dropped", tld="io"),
        DomainRecord("12345.com", "p", "dropped", tld="com"),
    ]
    out = apply_filters(
        rows,
        tld="com,net",
        min_length=3,
        max_length=10,
        exclude_numeric=True,
        limit=10,
    )
    assert [r.domain for r in out] == ["abcdef.net"]
