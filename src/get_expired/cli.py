from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from get_expired import __version__
from get_expired.config import load_settings
from get_expired.filters import apply_filters, dedupe_keep_order
from get_expired.models import DomainRecord
from get_expired.providers import (
    all_providers,
    default_providers_for_stage,
    get_provider,
)
from get_expired.providers.base import ProviderError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="get-expired",
        description=(
            "Fetch recently expired and soon-to-expire / auction domain lists "
            "from multiple providers (free + optional paid API keys)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--env",
        type=Path,
        default=None,
        help="Path to .env (default: /home/zino/apps/get_expired/.env)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prov = sub.add_parser("providers", help="Show configured providers and readiness")
    p_prov.set_defaults(func=cmd_providers)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--provider",
            "-p",
            action="append",
            dest="providers",
            help=(
                "Provider id (repeatable). "
                "whoisfreaks_free, catchdoms_free, whoisfreaks, catchdoms. "
                "Default: auto free+available paid for the stage."
            ),
        )
        p.add_argument("--tld", help="Comma TLD filter, e.g. com,net,io")
        p.add_argument("--contains", help="Substring that must appear in the domain")
        p.add_argument(
            "--keyword",
            action="append",
            default=[],
            help="Keyword that must appear (repeatable; OR match)",
        )
        p.add_argument("--min-length", type=int, help="Min SLD label length")
        p.add_argument("--max-length", type=int, help="Max SLD label length")
        p.add_argument("--min-score", type=float, help="Min CatchDoms quality score")
        p.add_argument("--min-da", type=float, help="Min Moz DA when present")
        p.add_argument("--min-backlinks", type=int, help="Min backlinks when present")
        p.add_argument("--min-age", type=float, help="Min age years when present")
        p.add_argument("--max-price", type=float, help="Max price/bid when present")
        p.add_argument(
            "--dictionary-only",
            action="store_true",
            help="Crude word-like filter (vowels, non-numeric)",
        )
        p.add_argument(
            "--exclude-numeric",
            action="store_true",
            help="Drop pure-numeric labels",
        )
        p.add_argument("--limit", type=int, default=50, help="Max rows after filters (default 50)")
        p.add_argument(
            "--fetch-limit",
            type=int,
            default=None,
            help="Max rows to request from provider before local filters",
        )
        p.add_argument(
            "--output",
            choices=("text", "json", "csv", "domains"),
            default="text",
            help="Output format (domains = one FQDN per line)",
        )
        p.add_argument(
            "-o",
            "--out",
            type=Path,
            default=None,
            help="Write output to file (default stdout). Prefer /home/zino/Deckard/…",
        )
        p.add_argument(
            "--check-avail",
            action="store_true",
            help="After fetch, RDAP+DNS availability hint (slow; best on small limits)",
        )
        p.add_argument("--date", help="Provider date YYYY-MM-DD (WhoisFreaks feeds)")
        p.add_argument("--source", help="CatchDoms source slug (godaddy, dropcatch, regfree…)")
        p.add_argument("--score-min", type=float, dest="score_min_api", help="API-side score_min")
        p.add_argument(
            "--has-backlinks",
            action="store_true",
            help="API-side has_backlinks=1 (CatchDoms)",
        )

    p_list = sub.add_parser("list", help="List domains (stage=all by default)")
    p_list.add_argument(
        "--stage",
        default="all",
        help="dropped|expired|auction|soon|all (default all)",
    )
    add_common(p_list)
    p_list.set_defaults(func=cmd_list)

    p_drop = sub.add_parser("dropped", help="Recently dropped / deleted domains")
    add_common(p_drop)
    p_drop.set_defaults(func=cmd_dropped)

    p_exp = sub.add_parser(
        "expiring",
        aliases=["soon"],
        help="Soon-to-expire / pending-delete / expired lifecycle lists",
    )
    add_common(p_exp)
    p_exp.set_defaults(func=cmd_expiring)

    p_auc = sub.add_parser("auctions", help="Live auction / closeout / backorder lists")
    p_auc.add_argument(
        "--type",
        dest="auction_type",
        choices=("auction", "closeout", "backorder"),
        default="auction",
    )
    add_common(p_auc)
    p_auc.set_defaults(func=cmd_auctions)

    p_chk = sub.add_parser("check", help="Availability hint for given domains (RDAP+DNS)")
    p_chk.add_argument("domains", nargs="*", help="FQDNs")
    p_chk.add_argument("--domain-file", type=Path, help="File with one domain per line")
    p_chk.add_argument("--output", choices=("text", "json", "csv"), default="text")
    p_chk.add_argument("-o", "--out", type=Path, default=None)
    p_chk.add_argument("--concurrency", type=int, default=16)
    p_chk.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except ProviderError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


def cmd_providers(args: argparse.Namespace) -> int:
    settings = load_settings(args.env)
    rows = []
    for p in all_providers(settings):
        st = p.status()
        st["env"] = str(settings.env_path) if settings.env_path else None
        rows.append(st)
    print(json.dumps({"version": __version__, "providers": rows}, indent=2))
    print(
        "\nFree (no key): whoisfreaks_free, catchdoms_free\n"
        "Paid keys in .env: CATCHDOMS_API_KEY, WHOISFREAKS_API_KEY\n"
        "Signup: https://catchdoms.com/register | "
        "https://billing.whoisfreaks.com/signup",
        file=sys.stderr,
    )
    return 0


def cmd_dropped(args: argparse.Namespace) -> int:
    args.stage = "dropped"
    return cmd_list(args)


def cmd_expiring(args: argparse.Namespace) -> int:
    args.stage = "soon"
    return cmd_list(args)


def cmd_auctions(args: argparse.Namespace) -> int:
    args.stage = getattr(args, "auction_type", None) or "auction"
    return cmd_list(args)


def cmd_list(args: argparse.Namespace) -> int:
    settings = load_settings(args.env)
    stage = (getattr(args, "stage", None) or "all").lower()
    providers = _resolve_providers(settings, args.providers, stage)

    fetch_limit = args.fetch_limit
    if fetch_limit is None:
        # pull more than final limit so local filters still have room
        fetch_limit = max(args.limit or 50, 50)
        if any(p.name.startswith("whoisfreaks") for p in providers):
            fetch_limit = max(fetch_limit, min(args.limit * 20 if args.limit else 2000, 10000))

    api_filters: dict[str, Any] = {
        "stage": stage,
        "limit": fetch_limit,
        "tld": args.tld,
        "contains": args.contains,
        "date": args.date,
        "source": args.source,
        "score_min": args.score_min_api,
        "has_backlinks": True if args.has_backlinks else None,
        "min_length": args.min_length,
        "max_length": args.max_length,
    }
    if hasattr(args, "auction_type") and args.auction_type:
        api_filters["type"] = args.auction_type
        api_filters["stage"] = args.auction_type

    collected: list[DomainRecord] = []
    errors: list[str] = []
    for prov in providers:
        try:
            part = prov.fetch(**{k: v for k, v in api_filters.items() if v is not None})
            collected.extend(part)
        except ProviderError as e:
            errors.append(str(e))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{prov.name}: {e}")

    collected = dedupe_keep_order(collected)
    filtered = apply_filters(
        collected,
        tld=args.tld,
        contains=args.contains,
        keywords=args.keyword,
        min_length=args.min_length,
        max_length=args.max_length,
        min_score=args.min_score,
        min_da=args.min_da,
        min_backlinks=args.min_backlinks,
        min_age=args.min_age,
        max_price=args.max_price,
        dictionary_only=args.dictionary_only,
        exclude_numeric=args.exclude_numeric,
        limit=args.limit,
    )

    avail_map: dict[str, Any] = {}
    if args.check_avail and filtered:
        from get_expired.availability import check_domains

        hints = check_domains([r.domain for r in filtered], concurrency=12)
        avail_map = {h.domain: h for h in hints}

    payload = _serialize(filtered, avail_map)
    _emit(payload, args.output, args.out, filtered, avail_map)

    if errors:
        for e in errors:
            print(f"warning: {e}", file=sys.stderr)
        if not filtered and collected == []:
            return 2
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    from get_expired.availability import check_domains

    domains: list[str] = list(args.domains or [])
    if args.domain_file:
        text = args.domain_file.read_text(encoding="utf-8", errors="replace")
        domains.extend(
            ln.strip()
            for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        )
    if not domains:
        print("error: pass domains or --domain-file", file=sys.stderr)
        return 2
    hints = check_domains(domains, concurrency=args.concurrency)
    if args.output == "json":
        data = [
            {
                "domain": h.domain,
                "dns_present": h.dns_present,
                "rdap_status": h.rdap_status,
                "detail": h.detail,
            }
            for h in hints
        ]
        _write(json.dumps(data, indent=2), args.out)
    elif args.output == "csv":
        buf = ["domain,dns_present,rdap_status,detail"]
        for h in hints:
            detail = (h.detail or "").replace('"', "")
            buf.append(f'{h.domain},{h.dns_present},{h.rdap_status},"{detail}"')
        _write("\n".join(buf) + "\n", args.out)
    else:
        lines = [
            f"{h.domain:40} dns={h.dns_present!s:5} rdap={h.rdap_status or '-':12} {h.detail or ''}"
            for h in hints
        ]
        _write("\n".join(lines) + "\n", args.out)
    return 0


def _resolve_providers(settings, names: list[str] | None, stage: str):
    if names:
        return [get_provider(settings, n) for n in names]
    return default_providers_for_stage(settings, stage)


def _serialize(
    rows: list[DomainRecord],
    avail_map: dict[str, Any],
) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = r.to_dict()
        if r.domain in avail_map:
            h = avail_map[r.domain]
            d["dns_present"] = h.dns_present
            d["rdap_status"] = h.rdap_status
            d["avail_detail"] = h.detail
        out.append(d)
    return out


def _emit(
    payload: list[dict[str, Any]],
    fmt: str,
    path: Path | None,
    rows: list[DomainRecord],
    avail_map: dict[str, Any],
) -> None:
    if fmt == "json":
        _write(json.dumps(payload, indent=2, default=str), path)
        return
    if fmt == "domains":
        _write("\n".join(r.domain for r in rows) + ("\n" if rows else ""), path)
        return
    if fmt == "csv":
        if not payload:
            _write("", path)
            return
        # stable columns
        cols = [
            "domain",
            "provider",
            "stage",
            "tld",
            "source",
            "price",
            "max_bid",
            "bids_count",
            "auction_end",
            "score",
            "age_years",
            "domain_authority",
            "backlinks",
            "referring_domains",
            "language",
            "purchase_url",
            "dns_present",
            "rdap_status",
        ]
        import io

        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in payload:
            w.writerow(row)
        _write(buf.getvalue(), path)
        return

    # text table
    lines: list[str] = []
    for r in rows:
        bits = [r.domain, f"[{r.stage}]", r.provider]
        if r.source:
            bits.append(f"src={r.source}")
        if r.score is not None:
            bits.append(f"score={r.score:g}")
        if r.domain_authority is not None:
            bits.append(f"da={r.domain_authority:g}")
        if r.backlinks is not None:
            bits.append(f"bl={r.backlinks}")
        if r.age_years is not None:
            bits.append(f"age={r.age_years:g}y")
        price = r.price if r.price is not None else r.max_bid
        if price is not None:
            bits.append(f"${price:g}")
        if r.auction_end:
            bits.append(f"end={r.auction_end}")
        if r.domain in avail_map:
            h = avail_map[r.domain]
            bits.append(f"rdap={h.rdap_status}")
        if r.purchase_url:
            bits.append(r.purchase_url)
        lines.append("  ".join(str(b) for b in bits))
    if not lines:
        lines = ["(no domains matched)"]
    _write("\n".join(lines) + "\n", path)


def _write(text: str, path: Path | None) -> None:
    if path is None:
        sys.stdout.write(text)
        if text and not text.endswith("\n"):
            sys.stdout.write("\n")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text.endswith("\n") or text == "" else text + "\n", encoding="utf-8")
    print(f"wrote {path}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
