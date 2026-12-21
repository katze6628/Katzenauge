# Architecture

```
Browser (React)  --HTTP-->  FastAPI on 127.0.0.1
                              |-- settings_store, audit --> SQLite
                              |-- research/engine --> modules --> net --> public sources
                              |-- ai/service --> ai/ollama --> Ollama
                              '-- diagnostics --> this computer
```

| Part | Responsibility |
|---|---|
| `app.py` | Assembles the server, error format, and the built interface |
| `api/routes.py` | HTTP endpoints. No logic beyond translating requests |
| `security.py` | Host, origin, header and size checks, and security headers |
| `settings_store.py` | Shape, limits and storage of settings |
| `ai/base.py` | What Katzenauge asks of any AI runtime (`AIProvider`) |
| `ai/ollama.py` | The Ollama implementation |
| `ai/service.py` | Turns provider results into states a person can act on |
| `identifiers.py` | Recognises domains and IP addresses, and explains unusable input |
| `net.py` | The only way out to the internet: address checks, rate limits, size limits |
| `modules/` | One file per kind of target. Steps return findings and touch nothing else |
| `research/plan.py` | Turns starting points into steps, by fixed rules |
| `research/engine.py` | Runs steps, retries, enforces limits, saves results |
| `models.py` | Tables for investigations, tasks, evidence, entities and relations |
| `catalog.py` | Which research modules exist, and whether they work |
| `migrations/` | Database schema, applied automatically at start |

## Decisions

- **SQLite in WAL mode.** One user and one computer need no database server.
- **One AI request at a time.** Parallel requests on one graphics card compete for memory.
- **The interface shows only real states.** Labels such as "Planned" come from the catalog or the
  navigation list, never from invented data.
- **No CDN, fonts or scripts from outside.** The content security policy enforces this.
- **The built interface is committed** in `backend/src/katzenauge/web`, so users do not need Node.

- **The database is the checkpoint.** A state is saved before the interface hears about it. After a
  crash, unfinished steps return to "pending" and the investigation waits as "paused".
- **A step and its findings are saved in one transaction**, so repeating a step cannot duplicate them.
- **Relations need evidence.** The database refuses a relation without an evidence record.
- **Live updates** are server-sent events that only say "something changed". The interface then loads
  the current state, so it cannot drift away from the truth.

## How an investigation runs

1. `plan.py` lists the steps for each starting point. The user can remove some.
2. The engine runs up to three steps at once. Temporary errors are tried three times.
3. Findings are saved. Addresses found for a domain become new steps one level deeper.
4. It ends when no steps are left or a limit is reached (time, sources, steps, depth).

## Planned

Stage 3 adds planning by the AI, comparison between sources, and PDF reports. Until then every finding
is marked as coming from a single source.
