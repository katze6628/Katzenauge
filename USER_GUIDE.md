# User guide

## First start

1. Run `./katzenauge`. Your browser opens the dashboard.
2. Look at the eye. A narrow pupil means the local AI is not ready. A wide pupil in an amber eye means it is.
3. Press the amber button and follow the message until it says "Local AI is ready".
4. Choose a model and press **Test the model**. This sends one real question to it.

## Your first investigation

1. Press **Start new investigation**.
2. Enter a domain such as `example.com`, a web address or an IP address.
3. Press **Review the plan**. You see every step and which service it asks. Untick what you do not want.
4. Press **Start investigation** and watch the findings arrive.

You can pause, continue or cancel at any time, or close Katzenauge and continue later. If a step failed,
**Repeat failed steps** tries only those again.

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

**Export as JSON** saves everything in one file. **Delete** removes an investigation permanently.

## What does not work yet

The AI can be chosen and tested but does not take part in investigations until stage 3. Sidebar entries
marked **Planned** say what is coming and in which stage.

## Stopping

Press Ctrl+C in the terminal. Everything is kept, and running investigations are paused.
