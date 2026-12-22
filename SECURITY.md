# Security and responsible use

## In place now

- The server accepts connections from this computer only and refuses to start on other addresses.
- Requests from other websites are refused by checks of the host, the origin and a custom header.
- The interface loads nothing from the internet.
- The data folder can be read by your user account only.
- Prompts go only to an Ollama server on this computer, unless you allow another one explicitly.
  System proxies are bypassed, and models that run on Ollama's cloud are blocked.
- System tools are started with fixed arguments and never through a shell.
- The activity record stores which settings changed, not their values. It does store model names.
- Outside services are contacted over https through one guarded client (WHOIS, which has no encryption,
  is used only where a registry offers nothing else). It refuses names that lead into private networks,
  connects to the exact address it checked, checks every redirect, and limits size, time and rate.
- Service keys never follow a redirect to another service and are never shown again.
- The AI has no tools. It can only pick from lists and write statements, and both are checked. Collected
  text is passed to it as quoted data (see ARCHITECTURE.md).
- Pages are read as text and never run. robots.txt is respected.
- Username lookups require a stated purpose, use official public interfaces only, and leave out
  location, employer and email.
- PDF reports cannot load anything from outside.
- Uploaded files are identified by their content, stored under their hash, and read in a separate
  process with limits on memory, time and written data, and without your environment. That process
  is not cut off from the network, but the readers it uses do not open connections.
- Internal storage paths are removed from metadata before it is shown.
- Deleted files are removed from disk. On SSDs this does not guarantee that the data cannot be recovered.
- Collected text is displayed as plain text only.
- Names, addresses and emails of private people in registration records are discarded, not stored.
- Deleted investigations are overwritten in the database file.
- Installed packages are pinned and checked by hash.

There is no login: anyone using your user account on this computer can open Katzenauge.
Data is not encrypted by Katzenauge. Use disk encryption for that.

## What outside services learn

The plan names every service before it is asked. It learns the domain or IP address and your internet
address, but not your objective or results. DNS lookups go to the DNS server your computer uses, and
from there to the servers of the domain, so its operator could notice the lookup.

## Arriving with the features that need it

Remaining hardening arrives together with the first code that needs them.

## Limits that will stay

Katzenauge is for public information and data you are authorized to analyse. It will not include
access to accounts, bypassing logins or paywalls, face recognition, finding someone's home or
workplace, ongoing monitoring of a person, or unmasking of anonymous authors.
