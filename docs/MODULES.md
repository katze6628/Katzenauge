# Research modules

| Module | State |
|---|---|
| Domains | Working |
| IP addresses | Working |
| Documents | Working |
| Images | Working |
| Websites, usernames | Stage 5 |

## Steps

| Step | Source | Quick scope | Key |
|---|---|---|---|
| `domain.registration` | Registry via RDAP, or WHOIS where there is no RDAP | yes | |
| `domain.dns` | Your DNS server: A, AAAA, MX, NS, TXT, DMARC | yes | |
| `domain.certificates` | Cert Spotter: names in certificates that are still valid | | optional |
| `ip.routing` | RIPEstat: network and operator | yes | |
| `ip.registration` | IP registry via RDAP | yes | |
| `ip.reverse` | Your DNS server | | |
| `ip.location` | MaxMind GeoLite2 through RIPEstat | | |
| `ip.reputation` | AbuseIPDB | | required |

| `document.text` | The file itself: text, details, words, mentions, dates, style | yes | |
| `document.names` | Local AI: people, organizations, places, topics | | needs AI |
| `image.metadata` | The file itself: EXIF, IPTC, XMP, location data | yes | |
| `image.text` | Tesseract: text in the image | yes | |
| `image.checks` | Rules: editing software, dates, embedded preview, error level picture | | |
| `image.describe` | A local model that understands images | | needs an image model |

## Closing steps

| Step | Uses AI | What it does |
|---|---|---|
| `research.follow_up` | yes | Picks discovered targets that are worth examining |
| `research.compare` | no | Compares name servers, countries and names across sources, finds shared infrastructure, shared mentions between files and near-identical documents |
| `research.analysis` | yes | Writes summary, conclusions and open questions |

Known limits: expired certificates and ownership history are not covered. Only the first page of
certificates is read. At most four addresses of a domain are examined.

Source terms: without a key, Cert Spotter is meant for personal or evaluation use. RIPEstat and
GeoLite2 have their own terms, so check them before commercial use.

## Adding a module

1. Write a file in `modules/` with async functions that take a `Context` and a target and return a
   `Result`. Use `ctx.http` and `ctx.dns`, never your own connections.
2. Raise `SourceUnavailable` for temporary problems and `SourceError` for permanent ones, with a
   message a user understands.
3. Give every `Finding` a plain `meaning`, a source and an excerpt. Leave out private contact data.
4. List the functions as `Step` objects in `STEPS`, and add the file to `registry.py`.
5. Mark the module available in `catalog.py`. A test compares both lists.
