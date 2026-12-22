# Installation on Debian 13

## 1. System packages

```bash
sudo apt update
sudo apt install python3-venv libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0
sudo apt install libimage-exiftool-perl tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu
```

The Pango libraries are needed for PDF reports. ExifTool reads all photo details (without it only
common ones are read). Tesseract reads text in images and scanned PDFs. Install a `tesseract-ocr-*`
package for each language your files use.
Node.js is not needed: the finished interface is included.

## 2. Ollama

Install Ollama from https://ollama.com and download at least one model that fits in your graphics
memory. For a Radeon RX 7900 XTX, Ollama's hardware guide asks for the ROCm v7 driver:
https://docs.ollama.com/gpu

```bash
ollama list    # shows your models
```

## 3. Katzenauge

```bash
./install.sh
./katzenauge
```

The installer creates `.venv` in this folder and installs exact package versions, checked by hash.
It does not use sudo.

## Web search (optional)

Web searches need your own [SearXNG](https://docs.searxng.org) server with JSON answers turned on, or a
Brave Search API key. Add either under Settings, Outside services. Everything else works without them.

## Check everything

```bash
./katzenauge doctor          # this computer
./katzenauge doctor --live   # also tests the chosen model and every public source
```

## Troubleshooting

| Problem | Solution |
|---|---|
| "Ollama is not running" | `systemctl status ollama`, or run `ollama serve` in a second terminal |
| "Ollama was not found" | Install it, or check that `ollama` works in the same terminal |
| The test says less than 100% fits in graphics memory | Choose a smaller model, or lower "Working memory" in the advanced AI settings |
| "address already in use" | Start with `KATZENAUGE_PORT=8421 ./katzenauge` |
| The folder was moved or renamed | Run `./install.sh` again |
| A step says a source "is asking for a pause" | Wait, then press "Repeat failed steps". For Cert Spotter, a key allows more searches |
| Every step fails | Check the internet connection. Katzenauge connects directly and does not use a proxy |
| "The AI ran out of room for its answer" | Raise "Working memory" in the advanced AI settings, if your graphics memory allows it |
| "The AI did not answer in the form Katzenauge needs" | Try a larger model. `doctor --live` shows how a model handles the real tasks |
| "No statement of the AI could be backed by the evidence" | Press "Write AI summary" again, or choose a larger model |
| "The file could not be read: it needed too much memory or time" | The file is very large or damaged. Try a smaller copy |
| Text in images is missing | Install Tesseract and the language packages your files use |
| Web searches fail with "refuses JSON answers" | In your SearXNG `settings.yml`, add `json` under `search: formats:` and restart it |
| A page "asks tools like Katzenauge not to read" it | The site's robots.txt forbids it. Katzenauge respects that |
| Something else | Read `~/.local/share/katzenauge/logs/katzenauge.log` |

## Update and remove

To update, replace the files and run `./install.sh` again. The database is upgraded at the next start.
To remove Katzenauge, delete this folder. Your data is separate, in `~/.local/share/katzenauge`.
