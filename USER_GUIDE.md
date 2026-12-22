# User guide

## First start

1. Run `./katzenauge`. Your browser opens the dashboard.
2. Look at the eye. A narrow pupil means the local AI is not ready. A wide pupil in an amber eye means it is.
3. Press the amber button and follow the message until it says "Local AI is ready".
4. Choose a model and press **Test the model**. This sends one real question to it.

## Your first investigation

1. Press **Start new investigation**.
2. Enter a domain such as `example.com`, a web address or an IP address, or add files.
3. Press **Review the plan**. You see every step and which service it asks. Untick what you do not want.
4. If you described what you want to find out, your local AI says what it understood and may suggest
   leaving out steps. You decide.
5. Press **Start investigation** and watch the findings arrive.

You can pause, continue or cancel at any time, or close Katzenauge and continue later. If a step failed,
**Repeat failed steps** tries only those again.

## Websites and usernames

Write one starting point per line:

| You write | Katzenauge |
|---|---|
| `example.com` | Investigates the domain |
| `https://example.com/news/article` | Reads that page |
| `annual report acme` or `"acme"` | Searches the web and reads the first three results |
| `@name` | Looks for public accounts with that name on eight sites |

Searching needs your own SearXNG or a Brave key (Settings, Outside services). Pages that ask tools not
to read them are left alone.

For usernames you are asked why you look them up: your own accounts, authorized work, or accounts of an
organization. **The same name on two sites can belong to two different people.** Katzenauge only
suggests a shared owner when accounts link to the same website (a weak hint) or Keybase proves it
(stronger), and it never says who the owner is. Location, employer and email are not collected.

## Documents and images

Add files in the wizard, or on the **Documents** and **Images** pages. They are read on this computer.

- **Documents** (PDF, Word, text, HTML): details such as author and dates, frequent words, mentioned
  domains, addresses and dates, and with local AI the names of people, organizations and places.
- **Images** (JPEG, PNG, WebP, TIFF, GIF, BMP): camera details and location data, text in the image,
  signs of later changes and an error level picture. A model that understands images also describes
  it and suggests clues to where it was taken.

Metadata can be removed or changed, so location data is a lead, not proof. Location clues from the
AI are ideas to check in the picture yourself. Katzenauge does not recognize faces or identify people,
and the writing statistics of a document never say who wrote it.

When files mention each other's domains, or two documents are mostly the same text, the section
**Connections between files** shows it.

## Summary, conclusions and contradictions

At the end, Katzenauge compares the sources and the AI writes a summary. Every statement links to its
evidence, such as **E-004**. Press the number to see it.

| Label | Meaning |
|---|---|
| Interpretation | The AI concludes this from the evidence |
| Unverified idea | A possibility. The text says what would confirm it |
| Where sources disagree | Two sources say different things, with the usual reason |

Addresses, dates and numbers in AI statements are checked automatically. The meaning is not, so read the
evidence before relying on a statement. **Write summary again** repeats it, for example with another model.
Investigations also work without AI. You can add the summary later.

## Reading the findings

Each finding has a sentence, an explanation and its origin.

| Label | Meaning |
|---|---|
| Observed directly | Katzenauge measured it itself, for example by asking DNS |
| Reported by a source | A registry or service says so |
| Confidence | How far the statement can be trusted. Regions are always "low" |

**Show evidence** opens the source, the time and what the source said. Private contact details in
registration records are not collected.

An IP address leads to a provider, not to a person or a home.

## Keeping and removing results

**Open report** creates a PDF with summary, findings, timeline, contradictions and all evidence.
**Export as JSON** saves everything in one file. **Delete** removes an investigation permanently.

## What does not work yet

Sidebar entries marked **Planned** say what is coming and in which stage.

## Stopping

Press Ctrl+C in the terminal. Everything is kept, and running investigations are paused.
