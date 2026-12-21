# Development

Needs Python 3.11+ and, for the interface, Node 22.22+.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e './backend[dev]'
cd frontend && npm ci
```

Run `katzenauge serve --no-browser` and, in a second terminal, `npm run dev`. Open http://localhost:5173.

## Checks

```bash
cd backend && ruff check && ruff format --check && mypy && pytest
cd frontend && npm run build && npm test
```

`npm run build` writes the interface into `backend/src/katzenauge/web`. Commit the result.

## Common changes

- **Database:** edit the tables in `db.py`, then add a file to `migrations/versions`. A test compares both.
- **Setting:** add the field to its class in `settings_store.py`, the type in `frontend/src/api.ts`, and a control.
- **AI runtime:** implement `AIProvider` from `ai/base.py`.
- **Dependency:** edit `pyproject.toml`, then run in the project folder:
  `uv pip compile --universal --python-version 3.11 --generate-hashes backend/pyproject.toml -o backend/requirements.lock`

Tests use a stand-in for Ollama (`tests/conftest.py`). Check real models with `katzenauge doctor --live`.
