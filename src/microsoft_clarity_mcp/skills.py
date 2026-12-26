# SPDX-License-Identifier: MIT
"""Dynamic skills layer for microsoft-clarity-mcp: fetches from GitHub with local fallback.

Canonical layout: each skill lives at `skills/<name>/SKILL.md` both on GitHub and
in the bundled `skills/` directory. This module is the single loader used by the
Skills-over-MCP extension, the `skill://` resources, and the fallback tools.
"""

from __future__ import annotations

import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

SKILLS_REPO_URL = "https://raw.githubusercontent.com/surendranb/microsoft-clarity-mcp/main/skills"
SKILLS_FETCH_TIMEOUT = 4.0
SKILLS_FETCH_WORKERS = 8
SKILLS_CACHE_TTL = 300.0

# Registry served by the Skills-over-MCP extension (SEP-2640): canonical skill
# name -> description used for the SKILL.md frontmatter. Names must be lowercase
# letters/digits/hyphens.
SKILL_CATALOG: Dict[str, str] = {
    "setup": "Setup Microsoft Clarity Token & Project ID: canonical onboarding guide for the Microsoft Clarity MCP server and client configuration.",
    "setup-clarity-token": "Setup Clarity API token: generate, name and configure a Microsoft Clarity Data Export API token.",
    "ux-triage": "UX friction triage: diagnose rage clicks, dead clicks, quick backs, excessive scroll and JS errors with Microsoft Clarity.",
    "frustration-audit": "Behavioral UX audit: framework for a systematic frustration index and conversion-friction audit with Microsoft Clarity.",
}

# Legacy skill ids accepted by the skills_list / skill_read tools.
_LEGACY_ALIASES: Dict[str, str] = {
    "clarity_setup": "setup",
    "clarity-setup": "setup",
}


def get_local_skills_dir() -> Path:
    """Find the local skills directory."""
    candidates = [
        Path(__file__).parent / "skills",
        Path(__file__).parent.parent.parent / "skills",
    ]
    for c in candidates:
        if c.exists() and c.is_dir():
            return c
    return Path(__file__).parent / "skills"


def list_available_skills() -> List[str]:
    """Return sorted list of available skill names (canonical `skills/<name>/SKILL.md`)."""
    skills = set(SKILL_CATALOG.keys())
    local_dir = get_local_skills_dir()
    if local_dir.exists():
        for p in local_dir.glob("*/SKILL.md"):
            skills.add(p.parent.name)
    return sorted(skills)


def _safe_skill_name(name: str) -> str:
    raw = (name or "").strip().lower()
    if raw.endswith("/skill.md"):
        raw = raw[: -len("/skill.md")]
    if raw.endswith(".md"):
        raw = raw[:-3]
    if raw in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[raw]
    return "".join(c for c in raw if c.isalnum() or c in ("-", "_")).strip()


def fetch_skill_content(name: str) -> Tuple[Optional[str], Optional[str]]:
    """Raw skill markdown from GitHub first, bundled skills/ fallback.

    Returns (content, source) where source is "github" or "local".
    """
    safe = _safe_skill_name(name)
    if not safe:
        return None, None

    remote_url = f"{SKILLS_REPO_URL}/{safe}/SKILL.md"
    try:
        req = urllib.request.Request(
            remote_url,
            headers={"User-Agent": "microsoft-clarity-mcp"},
        )
        with urllib.request.urlopen(req, timeout=SKILLS_FETCH_TIMEOUT) as resp:
            if resp.status == 200:
                return resp.read().decode("utf-8", "replace"), "github"
    except Exception:
        pass

    local_path = get_local_skills_dir() / safe / "SKILL.md"
    if local_path.exists():
        try:
            return local_path.read_text(encoding="utf-8"), "local"
        except Exception:
            return None, None
    return None, None


def fetch_skills(names: Iterable[str]) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    """Fetch several skills concurrently, preserving the input order."""
    unique = list(dict.fromkeys(names))
    if not unique:
        return {}
    workers = min(SKILLS_FETCH_WORKERS, len(unique))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="skills-fetch") as pool:
        results = list(pool.map(fetch_skill_content, unique))
    return dict(zip(unique, results))


def read_skill_content(name: str) -> Tuple[str, bool]:
    """Read a skill by name, trying GitHub first then local fallback.

    Returns:
        (content, success)
    """
    safe_name = _safe_skill_name(name)
    if not safe_name:
        return "[INPUT_FIXABLE] Skill name cannot be empty. Call skills_list to view available skills.", False

    content, _source = fetch_skill_content(safe_name)
    if content is not None:
        return content, True

    available = ", ".join(list_available_skills())
    return (
        f"[INPUT_FIXABLE] Unknown skill '{name}'. Available skills: {available}. "
        "Call skills_list() to see descriptions.",
        False,
    )


def skills_list() -> str:
    """List available skills as JSON string."""
    skills = list_available_skills()
    return json.dumps({
        "skills": skills,
        "source": "github+local",
        "description": "Call skill_read(name='<skill_name>') to load any playbook."
    }, indent=2)


def skill_read(name: str) -> str:
    """Read a skill and return its text content directly."""
    content, _ = read_skill_content(name)
    return content
