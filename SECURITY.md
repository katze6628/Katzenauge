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
- Installed packages are pinned and checked by hash.

There is no login: anyone using your user account on this computer can open Katzenauge.
Data is not encrypted by Katzenauge. Use disk encryption for that.

## Arriving with the features that need it

SSRF protection, source rate limits, robots.txt checks, isolated file parsing, and treating collected
content as untrusted all arrive together with the first code that fetches or opens such content.

## Limits that will stay

Katzenauge is for public information and data you are authorized to analyse. It will not include
access to accounts, bypassing logins or paywalls, face recognition, finding someone's home or
workplace, ongoing monitoring of a person, or unmasking of anonymous authors.
