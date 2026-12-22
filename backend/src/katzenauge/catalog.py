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
        available=True,
        summary="What a photo shows, and the details stored inside it.",
        capabilities=[
            "Camera, date and location details",
            "Text inside the image",
            "Signs of editing, with reasons",
            "Objects and location clues (needs an image model)",
        ],
    ),
    ModuleInfo(
        id="documents",
        name="Documents",
        stage=4,
        available=True,
        summary="Names, dates and topics across your files.",
        capabilities=[
            "Text from common file types and scans",
            "People, places and organizations (needs local AI)",
            "Timeline of dates",
            "Shared mentions and near-duplicates between files",
        ],
    ),
    ModuleInfo(
        id="web",
        name="Websites",
        stage=5,
        available=True,
        summary="Public pages and documents about a topic, compared side by side.",
        capabilities=[
            "Search with your own SearXNG or a Brave key",
            "Main text and page details",
            "Links, dates and mentions on each page",
            "Near-identical pages and documents",
        ],
    ),
    ModuleInfo(
        id="usernames",
        name="Usernames",
        stage=5,
        available=True,
        summary="Where a username appears publicly. For your own accounts or authorized work.",
        capabilities=[
            "Public accounts on 8 sites, such as GitHub and Keybase",
            "Common spelling variations",
            "Similarities, never treated as proof of identity",
        ],
    ),
]
