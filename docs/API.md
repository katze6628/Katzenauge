# API

The complete machine-readable description is at `/api/openapi.json` while Katzenauge runs.

| Method and path | Purpose |
|---|---|
| `GET /api/v1/health` | Is the server running? |
| `GET /api/v1/modules` | Research modules and their availability |
| `GET /api/v1/settings` | All settings |
| `PATCH /api/v1/settings/{section}` | Change part of a section: `appearance`, `ai`, `research`, `sources`, `export`, `privacy`, `logging` |
| `GET /api/v1/ai/status` | State of the local AI and its models |
| `POST /api/v1/ai/test` | Run one real request on the chosen model |
| `GET /api/v1/diagnostics` | Checks of this computer |
| `GET /api/v1/storage` | Where data is kept |
| `GET /api/v1/activity?limit=50` | Recent activity |

### Files

| Method and path | Purpose |
|---|---|
| `POST /api/v1/files?name=photo.jpg` | Upload one file as the raw request body, up to 100 MB |
| `GET /api/v1/files/{id}/view/{view}` | `original`, `preview` or `ela` picture of an image |

Plans and investigations take uploaded file ids in `files`, next to `starting_points`. When a
starting point is a username (`@name`), creating an investigation also needs `purpose`: `own`,
`authorized` or `organization`.

### Investigations

| Method and path | Purpose |
|---|---|
| `POST /api/v1/plan` | Show the steps for starting points, without running anything |
| `POST /api/v1/plan/advice` | Ask the local AI which steps help with the objective |
| `POST /api/v1/investigations` | Create and start |
| `GET /api/v1/investigations` | List, newest first |
| `GET /api/v1/investigations/{id}` | Everything found so far |
| `POST /api/v1/investigations/{id}/{action}` | `pause`, `resume`, `cancel`, `retry` or `analyse` |
| `DELETE /api/v1/investigations/{id}` | Delete permanently |
| `GET /api/v1/investigations/{id}/events` | Server-sent events, one for each change |
| `GET /api/v1/investigations/{id}/export` | Download as JSON |
| `GET /api/v1/investigations/{id}/report.pdf` | The report as PDF |
| `GET /api/v1/evidence/recent` | Latest evidence of all investigations |

Requests that change something need the header `X-Katzenauge: 1`:

```bash
curl -X PATCH http://127.0.0.1:8420/api/v1/settings/appearance \
  -H 'X-Katzenauge: 1' -H 'Content-Type: application/json' -d '{"theme": "light"}'
```

Errors always look like `{"error": {"code": "...", "message": "..."}}`.
