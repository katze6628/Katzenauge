# Architecture

```
Browser (React)  --HTTP-->  FastAPI on 127.0.0.1
                              |-- settings_store, audit --> SQLite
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
| `catalog.py` | Which research modules exist, and whether they work |
| `migrations/` | Database schema, applied automatically at start |

## Decisions

- **SQLite in WAL mode.** One user and one computer need no database server.
- **One AI request at a time.** Parallel requests on one graphics card compete for memory.
- **The interface shows only real states.** Labels such as "Planned" come from the catalog or the
  navigation list, never from invented data.
- **No CDN, fonts or scripts from outside.** The content security policy enforces this.
- **The built interface is committed** in `backend/src/katzenauge/web`, so users do not need Node.

## Planned

The research engine, the evidence store and the guarded network client arrive in stage 2 and will be
described here when they exist.
