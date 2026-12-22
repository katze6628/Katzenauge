# Configuration

Most options are in the Settings page and are saved in the database. A few are needed before the
program starts, so they are environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `KATZENAUGE_PORT` | `8420` | Port of the web interface |
| `KATZENAUGE_HOST` | `127.0.0.1` | Only addresses of this computer are accepted, because there is no login |
| `KATZENAUGE_DATA_DIR` | `~/.local/share/katzenauge` | Database and logs |
| `KATZENAUGE_ALLOW_REMOTE_OLLAMA` | `false` | Allows an Ollama server on another computer. Your data is then sent there |

## Settings

| Setting | Default | Range |
|---|---|---|
| Creativity (temperature) | 0.2 | 0 to 2 |
| Working memory (context tokens) | 8192 | 2048 to 131072, never more than the model supports |
| Longest wait | 180 s | 10 to 1800 |
| Image understanding | Automatic | Automatic, always on, always off |
| Research limits | 30 min, 60 sources, 80 steps, depth 3 | Copied into each new investigation |
| Outside services | none | Your SearXNG address, and optional keys for Brave Search, AbuseIPDB and Cert Spotter |
| Reports | A4, with source text | A4 or Letter, with or without what each source said |
| Keep activity for | 90 days | 1 to 3650 |

Keys are stored unencrypted in the database, which only your user account can read. They are never
sent to the browser or written to logs and exports.

Models that Ollama marks as running on its cloud are always blocked.
