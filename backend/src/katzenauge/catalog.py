"""The research modules and whether they exist yet.

The interface builds its availability labels from this list, so a module may only be
marked available in the same change that makes it work.
"""

from pydantic import BaseModel


class ModuleInfo(BaseModel):
    id: str
    name: str
    summary: str
    capabilities: list[str]
    stage: int
    available: bool = False


MODULES = [
    ModuleInfo(
        id="domains",
        name="Domains",
        stage=2,
        available=True,
        summary="Who runs a website address, and what is connected to it.",
        capabilities=[
            "Registration records",
            "Name servers and mail servers",
            "Subdomains from public certificates",
            "Hosting provider and approximate region",
        ],
    ),
    ModuleInfo(
        id="network",
        name="IP addresses",
        stage=2,
        available=True,
        summary="Which provider an internet address belongs to, and its reputation.",
        capabilities=[
            "Network owner and provider",
            "Approximate region, never a home address",
            "Reverse lookup",
            "Reports of misuse (needs a free key)",
        ],
    ),
    ModuleInfo(
        id="images",
        name="Images",
        stage=4,
        summary="What a photo shows, and the details stored inside it.",
        capabilities=[
            "Camera, date and location details",
            "Text inside the image",
            "Objects and scene",
            "Signs of editing, with reasons",
        ],
    ),
    ModuleInfo(
        id="documents",
        name="Documents",
        stage=4,
        summary="Names, dates and topics across your files.",
        capabilities=[
            "Text from common file types and scans",
            "People, places and organizations",
            "Timeline of dates",
            "Links between documents",
        ],
    ),
    ModuleInfo(
        id="web",
        name="Websites",
        stage=5,
        summary="Public pages and documents about a topic, compared side by side.",
        capabilities=[
            "Search with your own search service",
            "Main text and page details",
            "Duplicate detection",
            "Comparison of sources",
        ],
    ),
    ModuleInfo(
        id="usernames",
        name="Usernames",
        stage=5,
        summary="Where a username appears publicly. For your own accounts or authorized work.",
        capabilities=[
            "Public profile checks",
            "Common spelling variations",
            "Similarities, never treated as proof of identity",
        ],
    ),
]
