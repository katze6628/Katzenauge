# API

The complete machine-readable description is at `/api/openapi.json` while Katzenauge runs.

| Method and path | Purpose |
|---|---|
| `GET /api/v1/health` | Is the server running? |
| `GET /api/v1/modules` | Research modules and their availability |
| `GET /api/v1/settings` | All settings |
| `PATCH /api/v1/settings/{section}` | Change part of a section: `appearance`, `ai`, `research`, `privacy`, `logging` |
| `GET /api/v1/ai/status` | State of the local AI and its models |
| `POST /api/v1/ai/test` | Run one real request on the chosen model |
| `GET /api/v1/diagnostics` | Checks of this computer |
| `GET /api/v1/storage` | Where data is kept |
| `GET /api/v1/activity?limit=50` | Recent activity |

Requests that change something need the header `X-Katzenauge: 1`:

```bash
curl -X PATCH http://127.0.0.1:8420/api/v1/settings/appearance \
  -H 'X-Katzenauge: 1' -H 'Content-Type: application/json' -d '{"theme": "light"}'
```

Errors always look like `{"error": {"code": "...", "message": "..."}}`.
