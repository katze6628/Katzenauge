"""Steps that work on the collected evidence instead of asking an outside source."""

from dataclasses import dataclass


@dataclass(frozen=True)
class InternalStep:
    id: str
    title: str
    contacts: str
    #: Internal steps run one at a time, in this order, when no lookup is left.
    rank: int
    uses_ai: bool


FOLLOW_UP = "research.follow_up"
COMPARE = "research.compare"
ANALYSIS = "research.analysis"

INTERNAL: dict[str, InternalStep] = {
    s.id: s
    for s in (
        InternalStep(FOLLOW_UP, "Decide whether to look further", "your local AI", 1, True),
        InternalStep(COMPARE, "Compare the findings", "no one, this happens here", 2, False),
        InternalStep(ANALYSIS, "Write the summary", "your local AI", 3, True),
    )
}
