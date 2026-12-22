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
| `research/compare.py` | Agreement and contradiction between sources, by fixed rules |
| `research/analyst.py` | The tasks for the language model, and the checks its answers must pass |
| `research/grounding.py` | Finds details in a statement that the cited evidence does not contain |
| `research/evaluator.py` | Connects the three above with the database |
| `report/` | Builds the report from saved results and turns it into a PDF |
| `files/store.py` | Stores uploads under their SHA-256 hash and removes unused ones |
| `files/isolate.py` | Starts the file reader as a separate, limited process |
| `files/worker.py` | The file reader: text, metadata, OCR, previews, error level pictures |
| `files/text.py` | Language, frequent words, dates, mentions and writing statistics, by rules |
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
4. When no lookup is left, the AI may pick up to three discovered targets. Their steps run one level
   deeper. This repeats until the AI sees no use in more, or the depth limit is reached.
5. Searching ends when nothing is left or a limit is reached (time, sources, steps, depth).
6. The findings are compared, and the AI writes the summary. These two steps run even after a limit.

## Files

Uploads are checked by their first bytes, not their name, and stored under their hash. They are read
by `files/worker.py` in its own process with at most 2 GB of memory, 240 seconds of processor time and
an empty environment. A file that crashes the reader fails only its own step. Steps for one file wait
for the step that reads it (`Step.after`). Deleting an investigation deletes its files, unless another
investigation uses them. Uploads that never became part of an investigation are deleted after a day.

## Web pages and usernames

Pages are read only over https, through the guarded client, and only where robots.txt allows it (RFC 9309:
missing rules allow, unreachable rules forbid). Scripts are never run: the page is read as text. PDF
pages go through the isolated file reader. A search reads its first three results automatically. A
search for a username does not, so that pages about a person are opened only when the AI picks them.

Usernames are looked up through the official public interfaces of eight sites. Location, employer and
email address are left out even when a profile shows them. Looking up usernames requires a stated
purpose (own accounts, authorized work, organization), which is stored with the investigation and in
the activity record. Accounts are related only by rule: a shared website is a low-confidence idea, and
a Keybase proof is a medium-confidence interpretation. A matching name alone relates nothing.

Your SearXNG is the one service that may be on your own network, because you named it. It is contacted
by a separate client that only ever asks that address.

## What the AI may and may not do

The model has no tools and cannot start anything. It answers three questions in a fixed JSON form:

| Task | What it returns | What Katzenauge checks |
|---|---|---|
| Review the plan | Which steps to keep, and why | Unknown steps are ignored. The user decides |
| Look further | Targets from a given list | Anything not on the list is ignored. Limits apply |
| Recognize names | People, organizations, places | Names that do not appear in the document are dropped |
| Describe an image | Description, objects, clues | Always labelled as the AI's reading. Clues are low-confidence ideas |
| Summarize | Statements with evidence numbers | See below |

A statement is discarded if it cites no existing evidence, or if it contains an address, domain, network
number, date or number of two or more digits that the cited evidence (or the objective) lacks. Its confidence is
set by rule: at most medium, never above the weakest cited evidence, and always low for hypotheses.
These checks cannot tell whether a statement draws the right meaning from the evidence, so
conclusions are stored apart from evidence and always labelled.

Collected text reaches the model as quoted JSON data with an instruction not to follow it. Even a model
that is fooled can only write a wrong statement or pick from the list.
