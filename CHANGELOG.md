# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.1] - 2026-12-27

### Fixed
- Skills catalog: fetch skills from GitHub concurrently (ThreadPoolExecutor, 8 workers) and cache the assembled catalog for 5 minutes, so `skills/list`, `skills/get` and `skill://` reads no longer issue sequential GitHub requests on every call. GitHub stays first with the bundled `skills/` directory as the offline fallback.
- Skills layout: consolidated on one canonical `skills/<name>/SKILL.md` layout and a single loader (`skills.fetch_skill_content`) shared by the Skills-over-MCP extension, `skill://` resources and the fallback `skills_list`/`skill_read` tools; removed the duplicate `skills/<name>.md` copies.
- Server instructions and tool descriptions now direct clients to the native `io.modelcontextprotocol/skills` extension first and describe `skills_list`/`skill_read` as fallback only.

### Changed
- Version bumped to 0.2.1 across the Python package, npm wrapper, MCP Registry `server.json`, and IDE/marketplace plugin manifests so published artifacts ship the skills fixes.

## [0.2.0] - 2026-12-26

### Added
- Skills-over-MCP extension (`io.modelcontextprotocol/skills`, SEP-2640): `skills/list`, `skills/get`, `resources/directory/read` and `skill://<name>/SKILL.md` resources, with telemetry (`skills_ext_supported`, `skills_ext_called`).
- Legacy `skills_list`/`skill_read` tools retained as fallback for clients without extension support.
