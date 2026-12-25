# get-expired

**A Python application made to run on Linux for a Hermes Agent.** It is a multi-provider CLI for **recently dropped / expired** and **soon-to-expire / auction** domain lists.

It pulls domain inventories from four providers — two of which work with **no API keys at all** — normalizes them into one record shape, filters them locally, and prints or exports the result as text, JSON, CSV, or a plain domain list.

> **This app does not register, bid on, or purchase domains.** It only lists and hints. Dropped does not mean free to register — many dropped names are still on auction, premium, or pending delete. Verify before buying.

## Features

- **Four providers** — WhoisFreaks (free GitHub feed + paid file API) and CatchDoms (free sample endpoint + paid REST API).
- **Stages** — `dropped`, `expired`, `auction`, `closeout`, `backorder`, `pending_delete`, `all`.
- **Local filtering** — TLD, substring, keyword, SLD length, score, Domain Authority, backlinks, age, price, numeric-only, and a crude “dictionary-like” filter.
- **Four output formats** — `text`, `json`, `csv`, `domains` (one FQDN per line).
- **Availability hints** — RDAP (via `rdap.org`) plus DNS for a short list, either standalone or appended to fetched rows.
- **Free-first defaults** — with no `.env`, free providers work out of the box; paid providers activate automatically when their keys are present.

## Platform

- **Language:** Python application (Python 3.11+)
- **Operating system:** Linux
- **Built for:** a Hermes Agent — agent-owned local tooling; also runs standalone from any Linux shell
- **Interface:** command-line (`uv run get-expired` or the installed `get-expired` script)
- **Network:** HTTPS calls to provider APIs/feeds, plus optional RDAP and DNS lookups

## Requirements

- Python **3.11+**
- [`uv`](https://docs.astral.sh/uv/) (recommended)
- Runtime dependencies: `httpx`, `dnspython`, `python-dotenv`

## Install

```bash
git clone https://github.com/krypterro/get_expired.git
cd get_expired
uv sync

# optional: local config for paid keys and HTTP settings
cp .env.example .env
chmod 600 .env
```

Run via `uv run get-expired …` or install the console script:

```bash
uv pip install -e .
get-expired --help
```

## Providers

| Id | Key required | Stages | What it returns |
|----|--------------|--------|-----------------|
| `whoisfreaks_free` | No | `expired`, `dropped` | Daily public CSV from the `WhoisFreaks/daily-expired-and-dropped-domains` GitHub repo (~10k expired + ~10k dropped names/day, domain names only) |
| `catchdoms_free` | No | `auction`, `closeout`, `backorder` | Public live auction/marketplace sample with SEO fields; rate-limited, small sample per response |
| `whoisfreaks` | `WHOISFREAKS_API_KEY` | `expired`, `dropped` | Full paid daily expired/deleted file feeds (`files.whoisfreaks.com`), including `whois=true` variants and cleaned feeds |
| `catchdoms` | `CATCHDOMS_API_KEY` | `auction`, `closeout`, `backorder`, `pending_delete`, `dropped` | Full CatchDoms REST API (`/api/domains`, `/api/pending-delete`); pending-delete requires a plan that includes it |

Provider aliases accepted by `-p/--provider`: `wf` → `whoisfreaks`, `wf_free` → `whoisfreaks_free`, `cd` → `catchdoms`, `cd_free` → `catchdoms_free`.

### Automatic provider selection

If `-p/--provider` is omitted, providers are chosen per stage from the ones currently available (free providers always; paid providers only when their key is set):

| Stage | Order tried |
|-------|-------------|
| `dropped` / `deleted` | `whoisfreaks`, `whoisfreaks_free`, `catchdoms` |
| `expired` / `expiring` / `soon` / `pending_delete` | `catchdoms`, `whoisfreaks`, `whoisfreaks_free`, `catchdoms_free` |
| `auction` / `closeout` / `backorder` | `catchdoms`, `catchdoms_free` |
| `all` (default for `list`) | `catchdoms`, `catchdoms_free`, `whoisfreaks`, `whoisfreaks_free` |

Pass `-p` one or more times to pin exact providers.

## Commands

```text
get-expired [--env PATH] <command> [options]
```

| Command | Purpose |
|---------|---------|
| `providers` | Print provider readiness as JSON (names, availability, key requirement, stages, env path) |
| `list` | Fetch by `--stage` (`dropped`, `expired`, `auction`, `soon`, `all`; default `all`) |
| `dropped` | Shorthand for `--stage dropped` (recently dropped / deleted) |
| `expiring` (alias `soon`) | Shorthand for `--stage soon` (soon-to-expire / pending-delete / expired lifecycle lists) |
| `auctions` | Shorthand for auction/closeout/backorder; `--type auction|closeout|backorder` (default `auction`) |
| `check` | RDAP + DNS availability hint for specific domains |

### Fetch command options

These apply to `list`, `dropped`, `expiring`, and `auctions`:

| Option | Default | Description |
|--------|---------|-------------|
| `-p`, `--provider ID` | auto | Provider id, repeatable |
| `--tld LIST` | none | Comma-separated TLD filter, e.g. `com,net,io` |
| `--contains STR` | none | Substring that must appear in the full domain |
| `--keyword STR` | none | Repeatable; domain must contain at least one (OR) |
| `--min-length N` | none | Minimum SLD label length (the part before the TLD) |
| `--max-length N` | none | Maximum SLD label length |
| `--min-score N` | none | Minimum CatchDoms quality score |
| `--min-da N` | none | Minimum Moz Domain Authority (rows without a value are excluded) |
| `--min-backlinks N` | none | Minimum backlink count (rows without a value are excluded) |
| `--min-age N` | none | Minimum domain age in years (rows without a value are excluded) |
| `--max-price N` | none | Maximum price or current bid; unknown price passes |
| `--dictionary-only` | off | Crude word-like filter: `[a-z0-9-]` label, non-numeric, ≥3 chars, contains a vowel |
| `--exclude-numeric` | off | Drop pure-numeric labels |
| `--limit N` | `50` | Maximum rows returned after local filters |
| `--fetch-limit N` | auto | Max rows requested from the provider before local filtering. Auto scales up for WhoisFreaks (up to 10,000) so filters still have room |
| `--output FMT` | `text` | `text`, `json`, `csv`, or `domains` |
| `-o`, `--out PATH` | stdout | Write output to file instead of stdout |
| `--check-avail` | off | After filtering, add RDAP + DNS hints to each row (slow; use small limits) |
| `--date YYYY-MM-DD` | latest | Date for dated WhoisFreaks free feeds; also accepts `yesterday` |
| `--source SLUG` | none | CatchDoms source slug (e.g. `godaddy`, `dropcatch`, `regfree`) |
| `--score-min N` | none | API-side `score_min` (CatchDoms) |
| `--has-backlinks` | off | API-side `has_backlinks=1` (CatchDoms) |

### Availability hints

`get-expired check` checks domains directly:

```bash
get-expired check example.com some-dropped-name.com
get-expired check --domain-file candidates.txt --output csv -o hints.csv
```

| Option | Default | Description |
|--------|---------|-------------|
| `domains…` | — | One or more FQDNs |
| `--domain-file PATH` | — | File with one domain per line (`#` comments ignored) |
| `--output FMT` | `text` | `text`, `json`, or `csv` |
| `-o`, `--out PATH` | stdout | Write output to file |
| `--concurrency N` | `16` | Parallel lookups |

Each domain gets:

- `dns_present` — `True` if an `A` or `NS` record exists, `False` if not, `None`/blank on resolver failure (resolvers: `1.1.1.1`, `8.8.8.8`, `9.9.9.9`).
- `rdap_status` — `available` (RDAP 404), `registered` (RDAP 200), `unknown`, or `error` (queried via `https://rdap.org/domain/<domain>`).

This is a hint, not a registrar guarantee.

## Usage examples

```bash
# See what is configured
get-expired providers

# Recently dropped .com names, no numeric-only labels
get-expired dropped --tld com --limit 30 --exclude-numeric

# Expired / pending-delete style lists, short SLDs
get-expired expiring --tld com,net --max-length 12 --limit 40

# Live auctions with backlinks
get-expired auctions --has-backlinks --limit 10
get-expired auctions --type closeout --tld com

# Explicit provider, keyword filter, CSV export
get-expired list --stage dropped -p whoisfreaks_free \
  --contains cloud --limit 100 --output csv \
  -o dropped-cloud.csv

# Domain-only file for a downstream availability check
get-expired dropped --tld com --dictionary-only --limit 50 --output domains \
  -o candidates.txt

# Fetch, then attach RDAP/DNS hints (keep the limit small)
get-expired dropped --tld com --limit 5 --check-avail

# Paid providers (when keys are set)
get-expired list -p catchdoms --stage auction --score-min 40 --limit 50
get-expired expiring -p catchdoms --limit 50   # pending-delete if the plan allows
```

## Output formats

- **`text`** — one readable line per domain with stage, provider, and any available metrics (`score=`, `da=`, `bl=`, `age=`, price, auction end, purchase URL).
- **`json`** — array of full record objects (extra provider fields are flattened into the object).
- **`csv`** — stable columns:
  `domain, provider, stage, tld, source, price, max_bid, bids_count, auction_end, score, age_years, domain_authority, backlinks, referring_domains, language, purchase_url, dns_present, rdap_status`
- **`domains`** — one FQDN per line, ideal for piping into another tool.

When `-o` is used, a short `wrote <path>` confirmation goes to stderr so stdout stays clean.

## Configuration

Settings load from the app-root `.env` (optional `--env PATH` overrides and takes precedence). Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `CATCHDOMS_API_KEY` | — | Enables the paid `catchdoms` provider (Bearer token) |
| `WHOISFREAKS_API_KEY` | — | Enables the paid `whoisfreaks` provider |
| `WHOISXML_API_KEY` | — | Reserved for future providers; not used by the built-in providers |
| `GET_EXPIRED_TIMEOUT` | `60` | HTTP timeout in seconds |
| `GET_EXPIRED_USER_AGENT` | `get-expired/0.1 (+local; PortWarden)` | User-Agent header |

Signup links: [CatchDoms](https://catchdoms.com/register), [WhoisFreaks](https://billing.whoisfreaks.com/signup). Never commit `.env` or keys.

## Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success (including when some providers failed but other results were collected) |
| `2` | Provider/config error — unknown provider id, missing key for an explicitly requested paid provider, no domains passed to `check`, or all requested providers failed with no results |
| `130` | Interrupted (Ctrl-C) |

Provider errors that occur alongside usable results are printed to stderr as `warning: …` and do not abort the run.

## Notes and limitations

- **CatchDoms free** (`GET https://catchdoms.com/api/free/domains`) is rate-limited; a 429 surfaces as `catchdoms_free: rate limited (Too Many Attempts). Wait ~60s.` The CatchDoms API takes a single TLD per request — when a comma list is passed, only the first TLD is sent upstream and the rest are applied by local filters.
- **WhoisFreaks free** feeds are daily snapshots on GitHub (~10k rows each). They go stale within hours; do not treat them as current availability.
- **Free lists are mostly junk until filtered.** Raw short dumps are not brand candidates.
- **Pending-delete** is only reachable through the paid CatchDoms provider and depends on the plan.
- **The app never registers or bids on domains.**

## Practical workflow

1. `get-expired dropped` / `expiring` / `auctions` → write a shortlist (`--output domains` or `csv`).
2. Optional: `get-expired check --domain-file …` for RDAP/DNS hints.
3. Confirm buyability with a registrar API (for example the read-only `namecheap-api` domains.check app).
4. Purchase or backorder on the registrar / marketplace (`purchase_url` is included when the provider supplies it).

## Development

```bash
uv sync --group dev
uv run pytest -q
```

Project layout:

```text
src/get_expired/
├── cli.py              # argparse CLI, command handlers, output emitters
├── config.py           # .env loading and Settings
├── filters.py          # local filtering + dedupe
├── models.py           # DomainRecord and helpers
├── availability.py     # RDAP + DNS hints
└── providers/
    ├── base.py         # Provider interface + ProviderError
    ├── whoisfreaks.py  # free GitHub feed + paid file API
    └── catchdoms.py    # free sample + paid REST/pending-delete
```

## License

No license file is included in this repository.
