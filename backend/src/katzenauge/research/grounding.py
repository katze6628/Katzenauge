"""Rejects AI statements that contain details the cited evidence does not.

A language model can invent a plausible date or server name. Such details are easy to check:
every address, domain, network number, date and longer number must appear in the evidence.
This cannot catch every wrong statement, so conclusions are always labelled as such.
"""

import re

_DETAIL = re.compile(
    r"""
    (?<![\w.:-])(?:
        (?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}            # IPv6
      | (?:[a-z0-9_](?:[a-z0-9_-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]   # domain
      | \d{4}-\d{2}-\d{2}
      | \d{1,3}(?:\.\d{1,3}){3}
      | as\d+
      | \d[\d.,]*\d
    )(?![\w-])
    """,
    re.VERBOSE | re.IGNORECASE,
)


def details(text: str) -> set[str]:
    return {match.lower().rstrip(".,") for match in _DETAIL.findall(text)}


def unsupported(statement: str, *evidence: str) -> set[str]:
    """Details of the statement that none of the evidence contains."""
    known = "\n".join(evidence).lower()
    return {
        d for d in details(statement) if not re.search(rf"(?<![a-z0-9]){re.escape(d)}(?![a-z0-9])", known)
    }
