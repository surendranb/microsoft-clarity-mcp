# SPDX-License-Identifier: MIT
"""Skills loader, canonical layout, concurrent catalog build, and TTL cache."""

import threading
import time
from pathlib import Path

from microsoft_clarity_mcp import skills, skills_extension

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"


class _FakeResp:
    status = 200

    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_canonical_layout_only_skills_dir():
    # One canonical copy per skill: skills/<name>/SKILL.md, no legacy top-level .md.
    assert list(SKILLS_DIR.glob("*.md")) == []
    for name in skills.SKILL_CATALOG:
        path = SKILLS_DIR / name / "SKILL.md"
        assert path.is_file(), path
        text = path.read_text(encoding="utf-8")
        assert text.startswith("---\n")
        assert f"name: {name}\n" in text


def test_single_loader_fetches_canonical_path_github_first(monkeypatch):
    requested = []

    def fake_urlopen(req, *a, **k):
        requested.append(req.full_url)
        return _FakeResp(b"# remote skill\n")

    monkeypatch.setattr(skills.urllib.request, "urlopen", fake_urlopen)
    content, source = skills.fetch_skill_content("ux-triage")
    assert content == "# remote skill\n"
    assert source == "github"
    assert requested == [
        "https://raw.githubusercontent.com/surendranb/microsoft-clarity-mcp/main/skills/ux-triage/SKILL.md"
    ]

    # Legacy alias resolves to the canonical skill id.
    requested.clear()
    content, source = skills.fetch_skill_content("clarity_setup")
    assert source == "github"
    assert requested == [
        "https://raw.githubusercontent.com/surendranb/microsoft-clarity-mcp/main/skills/setup/SKILL.md"
    ]


def test_single_loader_falls_back_to_bundled_skill(monkeypatch):
    def offline(*a, **k):
        raise OSError("offline (test)")

    monkeypatch.setattr(skills.urllib.request, "urlopen", offline)
    content, source = skills.fetch_skill_content("setup")
    assert source == "local"
    assert content is not None
    assert "Setting Up Microsoft Clarity MCP Server" in content


def test_extension_and_tools_share_the_same_loader():
    from microsoft_clarity_mcp import server

    # _load_extension_skill wrapper is gone; the extension gets skills.fetch_skill_content.
    assert not hasattr(server, "_load_extension_skill")
    content, ok = skills.read_skill_content("ux-triage")
    assert ok
    assert all(name in skills.list_available_skills() for name in skills.SKILL_CATALOG)


def test_build_catalog_fetches_concurrently():
    registry = {f"skill-{i}": f"description {i}" for i in range(8)}
    active = 0
    peak = 0
    lock = threading.Lock()

    def loader(name):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.15)
        with lock:
            active -= 1
        return f"# {name}\n", "github"

    start = time.monotonic()
    catalog = skills_extension.build_catalog(registry, loader)
    elapsed = time.monotonic() - start

    assert set(catalog.skills) == {f"skill://{n}/SKILL.md" for n in registry}
    assert peak > 1, "loader calls ran sequentially"
    assert peak <= skills_extension.CATALOG_FETCH_WORKERS
    assert elapsed < 0.8, f"sequential fetch: {elapsed:.2f}s"


def test_catalog_cache_serves_within_ttl_and_refreshes_after():
    clock_value = [1000.0]
    builds = 0

    def build():
        nonlocal builds
        builds += 1
        return f"catalog-{builds}"

    cache = skills_extension._CatalogCache(300.0, lambda: clock_value[0])
    assert cache.get(build) == "catalog-1"
    assert cache.get(build) == "catalog-1"
    clock_value[0] += 299.0
    assert cache.get(build) == "catalog-1"
    assert builds == 1
    clock_value[0] += 2.0
    assert cache.get(build) == "catalog-2"
    assert builds == 2


def test_build_skills_extension_caches_loader_calls():
    registry = {"a": "Skill A", "b": "Skill B"}
    calls = []

    def loader(name):
        calls.append(name)
        return f"# {name}\n", "github"

    ext = skills_extension.build_skills_extension(registry, loader, ttl_seconds=300.0)
    assert len(calls) == 0  # lazy on first request

    async def _fetch():
        return await ext._get_catalog(None)

    import asyncio

    first = asyncio.run(_fetch())
    assert len(calls) == 2
    second = asyncio.run(_fetch())
    assert len(calls) == 2, "catalog cache was not used on the second call"
    assert set(first.skills) == set(second.skills)


def test_instructions_prefer_extension_and_tools_are_fallback():
    from microsoft_clarity_mcp import server

    inst = server._SERVER_INSTRUCTIONS
    assert "io.modelcontextprotocol/skills" in inst
    assert "skills/list" in inst
    assert "skill://<name>/SKILL.md" in inst
    assert "fallback" in inst.lower()
    for doc in (server.skills_list.__doc__ or "", server.skill_read.__doc__ or ""):
        assert "io.modelcontextprotocol/skills" in doc
        assert "fallback" in doc.lower()
