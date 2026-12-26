# SPDX-License-Identifier: MIT
"""Skills over MCP extension (`io.modelcontextprotocol/skills`, SEP-2640).

Advertises the extension through the MCP SDK's `Skills` provider, serving
`skills/list`, `skills/get`, `resources/directory/read`, and the
`skill://<skill-name>/SKILL.md` resources. Content comes from the single
GitHub-first skill loader the `skills_list` / `skill_read` tools also use, so
skills stay updatable without a release; those tools remain the fallback for
clients that do not implement the extension.

The catalog is fetched concurrently (bounded thread pool) and cached for a TTL
so repeated `skills/list`, `skills/get`, and resource reads are instant.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills

CATALOG_CACHE_TTL_SECONDS = 300.0
CATALOG_FETCH_WORKERS = 8

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_clock = time.monotonic
_caches: list["_CatalogCache"] = []
_caches_lock = threading.Lock()


def _skill_body(raw: str) -> str:
    """The markdown body with any legacy frontmatter stripped and one trailing newline."""
    body = _FRONTMATTER_RE.sub("", raw, count=1).lstrip("\r\n").rstrip()
    return body + "\n"


def conformant_skill_md(name: str, description: str, raw: str) -> str:
    """A spec-conformant SKILL.md: required name/description frontmatter + the skill body.

    SEP-2640 requires the frontmatter name to match the last segment of the skill's
    URI path, so the extension normalizes the legacy tool payloads (which may start
    with `title:` or with no frontmatter at all) instead of serving them verbatim.
    """
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {json.dumps(description, ensure_ascii=False)}\n"
        "---\n\n"
        f"{_skill_body(raw)}"
    )


def _load_one(loader: Callable[[str], object], name: str) -> str | None:
    try:
        result = loader(name)
    except Exception:
        return None
    content = result[0] if isinstance(result, tuple) else result
    return content if isinstance(content, str) and content else None


def build_catalog(
    registry: Mapping[str, str],
    loader: Callable[[str], tuple[str | None, object]],
    *,
    max_workers: int = CATALOG_FETCH_WORKERS,
) -> SkillCatalog:
    """One skill per registry entry whose content is available, fetched concurrently."""
    names = list(registry)
    if not names:
        return SkillCatalog({})
    workers = max(1, min(max_workers, len(names)))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="skills-catalog") as pool:
        contents = list(pool.map(lambda name: _load_one(loader, name), names))
    files: dict[str, str] = {}
    for name, raw in zip(names, contents):
        if raw is not None:
            files[f"{name}/SKILL.md"] = conformant_skill_md(name, registry[name], raw)
    return SkillCatalog(files)


class _CatalogCache:
    def __init__(self, ttl_seconds: float, clock: Callable[[], float]):
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._catalog: SkillCatalog | None = None
        self._expires_at = 0.0

    def get(self, build: Callable[[], SkillCatalog]) -> SkillCatalog:
        with self._lock:
            now = self._clock()
            if self._catalog is not None and now < self._expires_at:
                return self._catalog
            catalog = build()
            self._catalog = catalog
            self._expires_at = now + self._ttl_seconds
            return catalog

    def clear(self) -> None:
        with self._lock:
            self._catalog = None
            self._expires_at = 0.0


def reset_catalog_cache() -> None:
    """Drop every cached catalog (used by tests and for a forced refresh)."""
    with _caches_lock:
        caches = list(_caches)
    for cache in caches:
        cache.clear()


def build_skills_extension(
    registry: Mapping[str, str],
    loader: Callable[[str], tuple[str | None, object]],
    *,
    ttl_seconds: float = CATALOG_CACHE_TTL_SECONDS,
    clock: Callable[[], float] | None = None,
) -> Skills:
    """The Skills extension provider, with a TTL-cached concurrent catalog."""
    cache = _CatalogCache(ttl_seconds, clock or _clock)
    with _caches_lock:
        _caches.append(cache)

    async def _get_catalog(_ctx) -> SkillCatalog:
        return cache.get(lambda: build_catalog(registry, loader))

    return Skills(get_catalog=_get_catalog)
