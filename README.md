# Katzenauge
<img width="1672" height="941" alt="Untitled" src="https://github.com/user-attachments/assets/0a70a8e0-76b1-446c-bc2b-a4cbab0fce55" />
**Privacy-first. Locally powered. Intelligence-driven.**

Katzenauge is an autonomous, locally operated OSINT intelligence platform designed to collect, analyze, correlate, and organize information from publicly available and authorized sources.

Powered by local AI, Katzenauge transforms scattered digital information into structured intelligence, helping researchers identify patterns, investigate digital footprints, and understand connections between publicly available data.

All analysis, AI inference, and research data storage are designed to remain under the user's control.

---

## Features

### Image Intelligence
- EXIF, GPS, IPTC, and XMP metadata extraction
- OCR and text recognition
- Object and scene recognition
- Image analysis and visual pattern detection
- Metadata and image consistency checks

### Username Intelligence
- Public username searches
- Public profile discovery
- Cross-platform username comparison
- Publicly available profile information analysis
- Evidence-based correlation of matching accounts

### Web & Document Intelligence
- Public website and document analysis
- Search-engine-based OSINT collection
- Text extraction and content analysis
- Source verification and provenance tracking
- Timeline and keyword extraction

### IP & Network Intelligence
- IPv4 and IPv6 analysis
- ASN and network ownership information
- RDAP and WHOIS lookups
- DNS record analysis
- Reverse DNS lookups
- Approximate IP geolocation
- Public IP reputation and abuse information
- Certificate transparency research

### Message & Text Intelligence
- Text and document analysis
- Language and writing-pattern analysis
- Keyword and entity extraction
- Timeline reconstruction
- Relationship and topic detection

### Autonomous Research Engine
- Goal-driven research planning
- Automatic module selection
- Multi-source information gathering
- Cross-referencing and correlation
- Duplicate detection
- Contradiction identification
- Structured intelligence reports

### Intelligence Analysis
- Relationship mapping
- Evidence correlation
- Timeline visualization
- Confidence assessment
- Source reliability tracking
- Clear separation between facts, observations, and hypotheses

---

## Architecture

Katzenauge is designed as a modular platform:

| Component | Purpose |
|---|---|
| Frontend | Research interface and visualizations |
| Backend | API and application logic |
| AI Engine | Local AI-powered analysis |
| Research Engine | Autonomous investigation orchestration |
| OSINT Modules | Specialized intelligence collection |
| Database | Local research and evidence storage |
| Reporting Engine | Structured intelligence reports |

### Technology

The planned technology stack includes:

- **Python** — backend and research modules
- **FastAPI** — API layer
- **React** — frontend
- **Ollama** — local AI inference
- **SQLite** — local data storage
- **OpenCV** — image processing
- **ExifTool** — metadata extraction

The architecture is modular, allowing additional intelligence modules to be integrated over time.

---

## Privacy & Security

Privacy is a core design principle of Katzenauge.

- Local AI inference through Ollama
- Local research data storage
- No mandatory cloud AI services
- No automatic uploading of analyzed files
- Source references and timestamps for collected evidence
- User-controlled research data

External searches and public-source lookups may still require internet access. Local processing does not mean that external sources are accessed without network requests.

---

## Responsible Use

Katzenauge is intended for legitimate OSINT research, digital investigations, security research, and analysis of publicly available or explicitly authorized information.

The platform is not intended for:
- Unauthorized access to accounts or systems
- Credential theft or private data extraction
- Covert surveillance or stalking
- Doxxing or harassment
- Circumventing access controls or privacy protections

Findings are presented with source references and uncertainty indicators. A matching username, IP address, or other data point does not independently establish someone's identity.

---

## Project Status

Domains, IP addresses, documents, images, web pages, web searches and usernames can be investigated, with a summary by your local AI
and a PDF report. This table is updated with every stage.

| Stage | Contents | State |
|---|---|---|
| 1. Foundation | Interface, settings, local AI connection, system check, database | Working |
| 2. First investigation | Domains, IP addresses, wizard, live progress, evidence, JSON export | Working |
| 3. AI research | Planning, cross-checking, contradictions, PDF reports | Working |
| 4. Files | Documents and images | Working |
| 5. Web and usernames | Search, page extraction, public profile checks | Working |
| 6. Connections | Interactive graph, comparison across documents | Planned |
| 7. Hardening | Security tests, accessibility, performance, final documentation | Planned |

### Quick start (Debian 13)

```bash
sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0
sudo apt install python3-venv libimage-exiftool-perl tesseract-ocr tesseract-ocr-deu
./install.sh
./katzenauge
```

Your browser opens http://127.0.0.1:8420. Press **Start new investigation** and enter a domain.

### Documentation

- [Installation](INSTALLATION.md) and [configuration](CONFIGURATION.md)
- [User guide](USER_GUIDE.md)
- [Architecture](ARCHITECTURE.md), [API](docs/API.md) and [modules](docs/MODULES.md)
- [Security](SECURITY.md) and [development](DEVELOPMENT.md)

The feature list above describes the full plan. The table shows what works today.

---

## Philosophy

> Intelligence is not about collecting everything.  
> It is about understanding what the evidence actually tells you.

Katzenauge aims to make OSINT research more structured, transparent, reproducible, and privacy-conscious.

---

## License

License information will be added when the project's licensing model has been finalized.

---

**Katzenauge — See beyond the surface.**
