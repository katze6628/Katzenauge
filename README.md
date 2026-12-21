# Katzenauge

*See beyond the surface.*

Katzenauge is a local, privacy-first platform for researching public information. It runs in your
browser, and the AI that analyses the findings runs on your own computer through Ollama.

## Status: stage 3 of 7

Domains and IP addresses can be investigated, with a summary by your local AI and a PDF report. This
table is updated with every stage.

| Stage | Contents | State |
|---|---|---|
| 1. Foundation | Interface, settings, local AI connection, system check, database | Working |
| 2. First investigation | Domains, IP addresses, wizard, live progress, evidence, JSON export | Working |
| 3. AI research | Planning, cross-checking, contradictions, PDF reports | Working |
| 4. Files | Documents and images | Planned |
| 5. Web and usernames | Search, page extraction, public profile checks | Planned |
| 6. Connections | Interactive graph, comparison across documents | Planned |
| 7. Hardening | Security tests, accessibility, performance, final documentation | Planned |

## Quick start (Debian 13)

```bash
sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0
sudo apt install python3-venv libimage-exiftool-perl tesseract-ocr tesseract-ocr-deu
./install.sh
./katzenauge
```

Your browser opens http://127.0.0.1:8420. Press **Start new investigation** and enter a domain.

## Documentation

- [Installation](INSTALLATION.md) and [configuration](CONFIGURATION.md)
- [User guide](USER_GUIDE.md)
- [Architecture](ARCHITECTURE.md), [API](docs/API.md) and [modules](docs/MODULES.md)
- [Security](SECURITY.md) and [development](DEVELOPMENT.md)
