# Katzenauge

*See beyond the surface.*

Katzenauge is a local, privacy-first platform for researching public information. It runs in your
browser, and the AI that analyses the findings runs on your own computer through Ollama.

## Status: stage 1 of 7

Investigations do **not** work yet. This table is updated with every stage.

| Stage | Contents | State |
|---|---|---|
| 1. Foundation | Interface, settings, local AI connection, system check, database | Working |
| 2. First investigation | Domains, IP addresses, wizard, live progress, evidence, JSON export | Planned |
| 3. AI research | Planning, cross-checking, contradictions, PDF reports | Planned |
| 4. Files | Documents and images | Planned |
| 5. Web and usernames | Search, page extraction, public profile checks | Planned |
| 6. Connections | Interactive graph, comparison across documents | Planned |
| 7. Hardening | Security tests, accessibility, performance, final documentation | Planned |

## Quick start (Debian 13)

```bash
sudo apt install python3-venv libimage-exiftool-perl tesseract-ocr tesseract-ocr-deu
./install.sh
./katzenauge
```

Your browser opens http://127.0.0.1:8420. Choose a model under Settings, Local AI.

## Documentation

- [Installation](INSTALLATION.md) and [configuration](CONFIGURATION.md)
- [User guide](USER_GUIDE.md)
- [Architecture](ARCHITECTURE.md), [API](docs/API.md) and [modules](docs/MODULES.md)
- [Security](SECURITY.md) and [development](DEVELOPMENT.md)
