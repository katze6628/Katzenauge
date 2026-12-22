import httpx
import pytest
from test_research import API, LIMITS, start, wait
from weasyprint import HTML

from katzenauge import net
from katzenauge.modules.accounts import variations

ARTICLE = """<!doctype html><html lang="de"><head><title>Umzug der Server</title>
<meta name="author" content="Redaktion"><meta property="article:published_time" content="2024-03-04T10:00:00Z">
<link rel="canonical" href="/news/article"><script>alert("never run")</script></head>
<body><nav>Menü Start Kontakt</nav><article><h1>Umzug</h1><p>Die Firma hat ihre Server am 3. März 2024 umgezogen.
Fragen an presse@example.org. Mehr bei <a href="https://partner.example.net/x">Partner</a> und
<a href="https://www.example.org/intern">intern</a>. Die Server stehen jetzt bei example.com.</p></article>
<footer>Impressum</footer></body></html>"""


def html(body, status=200, kind="text/html; charset=utf-8"):
    return httpx.Response(
        status, content=body.encode() if isinstance(body, str) else body, headers={"content-type": kind}
    )


@pytest.fixture
def web(internet):
    internet.replies["www.example.org", "/news/article"] = html(ARTICLE)
    internet.replies["www.example.org", "/copy"] = html(ARTICLE.replace("Umzug der Server", "Kopie"))
    internet.replies["www.example.org", "/report.pdf"] = html(
        HTML(string="<p>Annual report of the example organisation, 2023-11-30.</p>").write_pdf(),
        kind="application/pdf",
    )
    internet.replies["blocked.example.net", "/robots.txt"] = html(
        "User-agent: *\nDisallow: /private", kind="text/plain"
    )
    internet.replies["blocked.example.net", "/private/a"] = html("<p>secret</p>")
    internet.replies["broken.example.net", "/robots.txt"] = html("", status=503)
    internet.replies["api.search.brave.com", "/res/v1/web/search"] = {
        "web": {
            "results": [
                {
                    "title": "<b>Umzug</b>",
                    "url": "https://www.example.org/news/article",
                    "description": "Die Firma...",
                },
                {"title": "Report", "url": "https://www.example.org/report.pdf", "description": "PDF"},
                {"title": "Copy", "url": "https://www.example.org/copy", "description": "Copy"},
                {"title": "Fourth", "url": "https://www.example.org/fourth", "description": "not read"},
                {"title": "Inside", "url": "http://192.168.1.1/admin", "description": "skipped"},
            ]
        }
    }
    return internet


def statements(data):
    return "\n".join(e["statement"] for e in data["evidence"])


def tasks(data, step):
    return [t for t in data["tasks"] if t["step"] == step]


# --- pages -----------------------------------------------------------------------------


def test_a_page_is_read_as_text(client, web):
    data = wait(client, start(client, ["https://www.example.org/news/article"]))
    page = next(e for e in data["evidence"] if e["topic"] == "page")
    assert page["statement"].startswith("The page “Umzug der Server” on www.example.org has about")
    assert page["statement"].endswith("in German.")
    assert (
        "Author: Redaktion" in page["excerpt"]
        and "alert" not in page["excerpt"]
        and "Menü" not in page["excerpt"]
    )
    found = statements(data)
    assert "links to 1 other website: partner.example.net" in found
    assert "mentions 2 domains, 1 email address" in found  # its own host is left out
    assert {"date": "2024-03-04", "label": "The page “Umzug der Server” was published, as it says"} in page[
        "events"
    ]


def test_robots_rules_are_followed(client, web):
    data = wait(
        client, start(client, ["https://blocked.example.net/private/a", "https://broken.example.net/x"])
    )
    failed = {t["target"]: t["message"] for t in data["tasks"] if t["status"] == "failed"}
    assert "asks tools like Katzenauge not to read" in failed["https://blocked.example.net/private/a"]
    assert (
        "asks tools like Katzenauge not to read" in failed["https://broken.example.net/x"]
    )  # unreachable rules mean no
    assert not any(
        "/private" in str(r.url)
        for r in web.requests
        if r.headers["host"] == "blocked.example.net" and r.url.path != "/robots.txt"
    )


def test_pdf_pages_are_read_in_isolation(client, web):
    data = wait(client, start(client, ["https://www.example.org/report.pdf"]))
    assert "The PDF document" in statements(data)
    assert "2023-11-30" in str(data["evidence"])


def test_missing_pages_and_other_files(client, web):
    web.replies["www.example.org", "/pic.png"] = html(b"\x89PNG", kind="image/png")
    data = wait(client, start(client, ["https://www.example.org/gone", "https://www.example.org/pic.png"]))
    messages = [t["message"] for t in data["tasks"] if t["step"] == "web.page"]
    assert any("does not exist" in m for m in messages) and any("image/png" in m for m in messages)


# --- search ----------------------------------------------------------------------------


def test_search_needs_a_service(client):
    groups = client.post(f"{API}/plan", json={"starting_points": ["umzug firma"]}).json()["groups"]
    assert [s["missing"] for s in groups[0]["steps"]] == ["key", "key"]
    assert groups[1]["follow_up"] is True and groups[1]["target_type"] == "page"


def test_search_reads_the_first_results(client, web):
    client.patch(f"{API}/settings/sources", json={"brave_key": "brave-key-123"})
    data = wait(client, start(client, ["umzug firma"], scope="quick"))
    search = next(e for e in data["evidence"] if e["topic"] == "search")
    assert search["statement"] == "A search for “umzug firma” found 4 results, from www.example.org."
    assert "<b>" not in search["excerpt"]
    read = {t["target"] for t in tasks(data, "web.page")}
    assert read == {
        "https://www.example.org/news/article",
        "https://www.example.org/report.pdf",
        "https://www.example.org/copy",
    }
    brave = next(r for r in web.requests if r.headers["host"] == "api.search.brave.com")
    assert brave.headers["x-subscription-token"] == "brave-key-123"
    connects = [x["title"] for x in data["links"] if x["kind"] == "connects"]
    assert any("the same text" in t for t in connects) and not any("both mention" in t for t in connects)
    assert data["name"] == "“umzug firma”"


def test_search_respects_the_depth_limit(client, web):
    client.patch(f"{API}/settings/sources", json={"brave_key": "brave-key-123"})
    data = wait(client, start(client, ["umzug firma"], scope="quick", limits={**LIMITS, "max_depth": 1}))
    assert tasks(data, "web.page") == []


def test_own_searxng(client, web, monkeypatch):
    seen = []

    def searxng(request):
        seen.append(request)
        if "format=json" not in str(request.url):
            return httpx.Response(403)
        return httpx.Response(
            200,
            json={"results": [{"title": "A", "url": "https://www.example.org/news/article", "content": "x"}]},
        )

    monkeypatch.setattr(net, "OWN_TRANSPORT", httpx.MockTransport(searxng))
    assert (
        client.patch(f"{API}/settings/sources", json={"searxng_url": "http://127.0.0.1:8888/"}).status_code
        == 200
    )
    assert client.get(f"{API}/settings").json()["sources"]["searxng_url"] == "http://127.0.0.1:8888"
    data = wait(client, start(client, ['"umzug"'], scope="quick"))
    assert str(seen[0].url).startswith("http://127.0.0.1:8888/search?q=umzug")
    assert "SearXNG" in next(e for e in data["evidence"] if e["topic"] == "search")["source_name"]


def test_searxng_without_json_is_explained(client, monkeypatch):
    monkeypatch.setattr(net, "OWN_TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(403)))
    client.patch(f"{API}/settings/sources", json={"searxng_url": "http://127.0.0.1:8888"})
    data = wait(client, start(client, ['"umzug"'], scope="quick"))
    assert "Add json under search: formats:" in tasks(data, "web.search")[0]["message"]


@pytest.mark.parametrize("address", ["ftp://x", "http://user:pw@host", "http://h/?q=1", "nonsense"])
def test_bad_search_addresses_are_refused(client, address):
    assert client.patch(f"{API}/settings/sources", json={"searxng_url": address}).status_code == 422


# --- usernames ----------------------------------------------------------------------------


@pytest.fixture
def profiles(internet):
    internet.replies["api.github.com", "/users/octo"] = {
        "login": "octo",
        "name": "Octo Cat",
        "bio": "Builds things",
        "blog": "https://www.example.org",
        "created_at": "2011-01-25T18:44:36Z",
        "public_repos": 8,
        "followers": 100,
        "location": "Somewhere Street 1",
        "company": "Secret Employer",
        "email": "octo@private.example",
        "html_url": "https://github.com/octo",
    }
    internet.replies["gitlab.com", "/api/v4/users"] = [{"name": "Octo", "web_url": "https://gitlab.com/octo"}]
    internet.replies["keybase.io", "/_/api/1.0/user/lookup.json"] = {
        "them": [
            {
                "basics": {"username": "octo", "ctime": 1420070400},
                "profile": {"full_name": "O.", "location": "Home"},
                "proofs_summary": {
                    "all": [
                        {"proof_type": "github", "nametag": "octo", "state": 1},
                        {"proof_type": "twitter", "nametag": "gone", "state": 2},
                    ]
                },
            }
        ]
    }
    internet.replies["dev.to", "/api/users/by_username"] = {
        "name": "Octo",
        "website_url": "https://www.example.org/",
    }
    internet.replies["lichess.org", "/api/user/octo"] = httpx.Response(503)
    return internet


def test_usernames_need_a_stated_purpose(client, profiles):
    response = client.post(f"{API}/investigations", json={"starting_points": ["@octo"]})
    assert response.status_code == 422 and "own accounts" in response.json()["error"]["message"]
    assert client.get(f"{API}/investigations").json() == []


def test_public_accounts(client, profiles):
    data = wait(client, start(client, ["@octo"], purpose="own"))
    assert data["purpose"] == "own" and data["name"] == "@octo"
    assert data["tasks"][0]["label"] == "@octo"
    found = statements(data)
    assert "An account named “octo” exists on GitHub, created on 2011-01-25." in found
    assert "exists on GitLab." in found and "exists on Keybase, created on 2015-01-01." in found
    assert "was looked up on 7 sites: found on 4, not found on 3." in found
    text = str(data)
    for private in ("Somewhere Street", "Secret Employer", "octo@private.example", "'Home'"):
        assert private not in text
    summary = next(e for e in data["evidence"] if "looked up on" in e["statement"])
    assert "Could not be checked: Lichess" in summary["excerpt"]
    conclusions = {c["statement"]: c for c in data["conclusions"]}
    proof = conclusions["Keybase: octo and GitHub: octo are probably run by the same person or group."]
    assert (proof["kind"], proof["confidence"]) == ("interpretation", "medium")
    shared = next(c for c in data["conclusions"] if "all link to example.org" in c["statement"])
    assert (shared["kind"], shared["confidence"]) == ("hypothesis", "low")
    assert all("same owner" not in e["statement"] for e in data["evidence"])


def test_variations_are_listed_but_not_looked_up(client, profiles):
    assert variations("anna_smith42") == [
        "anna-smith42",
        "anna.smith42",
        "anna_smith",
        "annasmith42",
        "asmith42",
        "smith42anna",
    ]
    data = wait(client, start(client, ["@octo_cat"], purpose="authorized"))
    looked_up = {r.url.path for r in profiles.requests if r.headers["host"] == "api.github.com"}
    assert looked_up == {"/users/octo_cat"}
    assert "Common variations of “octo_cat”" in statements(data)


def test_mentions_of_a_name_are_not_opened_automatically(client, web, profiles):
    client.patch(f"{API}/settings/sources", json={"brave_key": "brave-key-123"})
    data = wait(client, start(client, ["@octo"], purpose="organization"))
    assert tasks(data, "username.mentions")[0]["status"] == "done"
    assert tasks(data, "web.page") == []
    query = next(r for r in web.requests if r.headers["host"] == "api.search.brave.com").url.params["q"]
    assert query == '"octo"'


def test_ai_may_choose_a_found_page(client, web, ollama):
    client.patch(f"{API}/settings/ai", json={"model": "text:8b"})
    client.patch(f"{API}/settings/sources", json={"brave_key": "brave-key-123"})
    ollama.answers["FollowUp"] = [
        {
            "enough": False,
            "choices": [
                {"target": "https://www.example.org/fourth", "reason": "The fourth result looks relevant."}
            ],
        },
        {"enough": True, "choices": []},
    ]
    web.replies["www.example.org", "/fourth"] = html("<p>Fourth page.</p>")
    data = wait(client, start(client, ["umzug firma"], scope="quick"))
    assert "https://www.example.org/fourth" in {t["target"] for t in tasks(data, "web.page")}


def test_deleting_removes_saved_page_texts(client, web, config):
    identifier = start(client, ["https://www.example.org/news/article"])
    wait(client, identifier)
    folder = config.data_dir / "pages"
    assert any(p.is_file() for p in folder.iterdir())
    client.delete(f"{API}/investigations/{identifier}")
    assert not any(p.is_file() for p in folder.iterdir())
