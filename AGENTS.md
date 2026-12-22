# Repository Guidelines

This is a Django application that implements IndieWeb protocols including IndieAuth and Micropub endpoints. These guidelines apply to any agent or contributor working in this repository.

## Project Structure & Module Organization

- `src/indieweb/` - Django app with IndieAuth, Micropub, Webmention, and WebSub logic (`models.py`, `views.py`,
  `urls.py`, `migrations/`, `management/commands/`, `templatetags/`, `templates/indieweb/`, `static/{css,js,img}/`).
  `specs/2026-12-22_module_boundaries.md` says what belongs in which module and why public names stay importable from
  their old one
- `tests/` - Pytest suite using `tests.settings` (set via `DJANGO_SETTINGS_MODULE` in `pyproject.toml`); test files
  are `tests/test_*.py` and roughly mirror app modules (e.g. `test_auth_endpoint.py`, `test_micropub_endpoint.py`,
  `test_token_endpoint.py`, `test_models.py`)
- `docs/` - Sphinx documentation (`just docs` builds HTML)
- `docs/development.rst` - contributor setup, quality gates, and the detailed release process
- `examples/`, `example_project.py`, `client.py` - Reference integrations and smoke-test helpers
- `specs/` - Design notes and specs for individual work items
- `AGENT_LEARNINGS.md` - Curated, reviewed repo-specific lessons for agents
- `BACKLOG.md` - Planned work items, grouped by priority. The single source of truth for upcoming work; this project no longer uses Beads or any external issue tracker.
- `DONE.md` - Completed backlog items, append-only, grouped by date. Each entry records the completion date, summary, validation commands, documentation note, and changelog note.

## Development Setup

- Python 3.11.5+ (supports 3.11, 3.12, 3.13, 3.14), Django 5.2 / 6.0 / 6.1
- uv for packaging and dependency management (`uv_build` backend)
- Ruff for linting and formatting (line length: 119)
- prek runs the hooks from `.pre-commit-config.yaml`

## Build, Test, and Development Commands

```bash
uv sync                       # or: just install

# Tests (pytest addopts include --reuse-db, --no-migrations and coverage with the fail_under gate)
uv run pytest                 # or: just test
uv run pytest tests/test_file.py::TestClass::test_case -v   # or: just test-one tests/test_file.py::...
uv run pytest -k "keyword"
uv run pytest --cov-report=html   # HTML coverage report in htmlcov/

# Supported Python/Django matrix (also runs the required storage-sqlite lane)
tox
tox -e py313-django52-migrations  # tests with real migrations
uv run tox -e storage-sqlite       # required concurrency/storage regressions on file SQLite

# Type checking, lint, hooks
uv run mypy                   # or: just typecheck
uv run ruff check .
uv run ruff format .
just lint                     # ruff check --fix + ruff format
uv run prek run --all-files   # or: just hooks / tox -e hooks
just check                    # lint + typecheck + test

# Docs and housekeeping
just docs                     # refresh management-command reference, build Sphinx preview, open it
just clean                    # remove build and Python artifacts
```

CI (`.github/workflows/ci.yml`, manual `workflow_dispatch`) runs the `py3xx-django5x/6x` tox envs of its matrix,
mypy, Ruff lint and format check, prek hooks, and `sphinx-build -W`. It does not run the
`storage-sqlite` and `py313-django52-migrations` lanes; run those locally when they apply.

### Building & Publishing

See `docs/development.rst` for the full release checklist, including version bumps, changelog updates, validation,
artifact building, SBOM generation, publishing, and tagging.

Commands that publish artifacts or refs require explicit, in-conversation
approval. Agents may run `uv build` and `just sbom` for validation without
approval; they may run `uv publish`, `git push`, or GitHub publication commands
only when the user explicitly authorizes the exact action and target.

```bash
uv build                      # build sdist and wheel
just sbom                     # CycloneDX SBOM -> dist/django-indieweb-sbom.cdx.json
uv publish --token your_token # upload to PyPI (approval required)
```

## Backlog Workflow

This project tracks all planned work in `BACKLOG.md` and all completed work in `DONE.md`. There is no external issue tracker. Keep both files current as part of every change — they are the project plan.

### `BACKLOG.md`

- Markdown checklist grouped by priority (`## Priority 1`, `## Priority 2`, ...).
- Each item includes enough detail for an agent or contributor to implement without consulting an external system: affected files (`Reference:`/`References:`), the desired outcome, and any upstream links when useful.
- Before starting a backlog item, read the full item plus all referenced files, docs, specs, and upstream issues. Do not start work on summaries alone.
- When the scope of an item changes, edit the item in place rather than starting a parallel one.

### `DONE.md`

- Append-only log of completed work, grouped under date headers (`## YYYY-MM-DD`) with one `### <Item title>` per completed item.
- Each entry records: the completion date, a concise summary of what changed, the validation commands that were run (e.g. `uv run pytest`, `uv run mypy`, ...), a documentation note, and a changelog note.
- If documentation or the changelog did not need an update for that item, say so explicitly in the entry. Silence is not acceptable.

### Completing a Backlog Item

When finishing a backlog item:

1. Remove the item from `BACKLOG.md`.
2. Add a corresponding entry to `DONE.md`.
3. Update `docs/changelog.rst` when the change affects behavior, fixes a bug, adds a feature, changes configuration, or affects users.
4. Update the rest of the project documentation when implementation behavior, configuration, public APIs, workflows, examples, or user-facing usage changes.
5. Treat the work as incomplete until code, tests, documentation, changelog, `BACKLOG.md`, and `DONE.md` are all consistent.

## Agent Session Materials

- Keep raw agent transcripts, prompts, command output, and local session summaries private and untracked.
- If a local summary is useful, write it under `.agent-summaries/` or use a `codex-session-*.md`/`claude-session-*.md` file; these paths are gitignored.
- Do not add hooks or scripts that scrape agent or terminal transcripts into tracked files by default.
- Promote only concise, reviewed, repo-specific guidance into tracked documentation. `AGENT_LEARNINGS.md` holds the
  curated repo-specific lessons; do not use it for raw or generated session material.

## Key Dependencies

Runtime dependencies (see `pyproject.toml`): Django, mf2py, beautifulsoup4, soupsieve, httpx, nh3, filetype,
cryptography.

## Testing Guidelines

- **Framework**: Pytest with pytest-django
- **Preferred style**: New tests should use pytest functions or plain pytest classes with fixtures and plain `assert`
- **Database tests**: Use `@pytest.mark.django_db` or the `db` fixture for tests that need database access
- **Legacy TestCase tests**: Do not mix `pytest.mark.parametrize` into `django.test.TestCase` classes. Convert existing
  `TestCase` files to pytest in focused maintenance slices instead of opportunistically rewriting them during unrelated
  feature work
- **Test location**: New behaviors need coverage under `tests/` with `test_*.py`; mirror module paths for discoverability
- **Coverage**: Tests run with coverage for the `indieweb` package and enforce the documented `fail_under` gate in
  `pyproject.toml`
- **Database**: `--reuse-db` is enabled for faster tests; reset or mark transactional tests if you change schema
- **Migrations**: Disabled during tests (`--no-migrations`); `tox -e py313-django52-migrations` exercises them
- **Concurrency tests**: Two-connection tests need file SQLite or disposable PostgreSQL and are skipped on in-memory
  SQLite; run `uv run tox -e storage-sqlite` (or the opt-in `storage-postgres` lane) for them
- **Django settings**: `tests.settings`
- **Regression tests**: For regression proofs, add focused tests near the bug; prefer fixtures over inline setup to avoid duplication
- **Fast iteration**: Use `pytest -k "keyword"` or `just test-one path::node` for quick feedback

## Coding Style & Naming Conventions

- **Python version**: 3.11.5+ with 4-space indentation
- **Type annotations**: Prefer explicit typing—public functions and classes should be type-annotated
  - Use `list`, `dict`, `set`, `tuple` instead of `List`, `Dict`, `Set`, `Tuple`
  - Use pipe notation `|` instead of `Optional[]` (e.g., `str | None` instead of `Optional[str]`)
  - Use `from typing import Any` when needed, but prefer built-in types
- **Formatting**: Ruff for linting and formatting with 119 character line length
- **Imports**: Follow Ruff rules (`E,W,F,I,B,C90,UP,DJ`); avoid unused symbols and dead code
- **Naming conventions**:
  - Modules/files: `snake_case`
  - Classes: `PascalCase`
  - Functions/methods: `snake_case`
  - Django settings/constants: `UPPER_SNAKE_CASE`
- **Django boundaries**: Keep app boundaries clean
  - Views/handlers in `indieweb`
  - Templates in `templates/indieweb/`
  - Static assets under `src/indieweb/static/` (`css/`, `js/`, `img/`; currently not namespaced)
- **prek hooks**: trailing whitespace, end-of-file, YAML/TOML checks, large-file check, pyupgrade (`--py311-plus`),
  django-upgrade (target 4.1), Ruff lint and format, djhtml for templates

## Commit & Pull Request Guidelines

### Remote Actions and Commits Need Approval

**Commits and remote actions require explicit, in-conversation approval.** Agents may commit, push branches or tags, publish packages, create pull requests, and create GitHub releases when the user authorizes the exact action and target in the current conversation. One request may authorize several clearly named steps, such as committing the current release changes, pushing `develop`, pushing tag `0.6.2`, and creating the `0.6.2` GitHub release.

- Approval is scoped to the named operation and target; it is not standing authorization for later commits, pushes, tags, releases, or repositories.
- Approval to commit does not imply approval to push unless both actions are named. Likewise, approval to push a branch does not imply approval to push a tag or create a release.
- Before a remote action, resolve the exact ref, artifact, and remote with read-only checks. Stop and report unexpected divergence, missing commits, tag collisions, or artifact/version mismatches.
- Force pushes, remote ref deletion, release deletion, and pull-request merges require separate explicit approval that names the destructive or integrating action. Never infer that approval from an ordinary push or release request.
- Hooks and scripts must not publish implicitly. The agent that received approval performs the approved operation directly so its target and result remain visible.

**Committing requires explicit, in-conversation approval.** Do not run `git commit` on your own. Even when all quality gates are green and the implementation looks complete, the user reviews the working-tree changes before they become commits.

- After finishing implementation work, stop at the staging boundary: report what changed, summarize validation results, and wait.
- The user will ask you to commit explicitly. If they do not, do not commit. Approval to commit is *not* approval to push unless the same request explicitly authorizes both.
- "Approved once" is not "approved forever": each commit needs its own go-ahead.
- This rule applies even if a previously written plan, prompt, handoff document, or backlog item says "commit and push at the end". Treat those as descriptions of the eventual outcome, not as standing authorization.
- It is correct to end a session with local commits awaiting separate push approval.
- If you commit or publish prematurely, surface it immediately and ask whether to leave or recover the action. Never conceal it with another remote mutation.

### Commit Mechanics (once the user has approved)

- **Commit messages**: Short, imperative subjects (e.g., "Add Micropub handler validation", "Document justfile workflows").
- **Commit scope**: Keep each commit focused on a single logical change.
- **Before opening a PR**:
  - Run `uv run pytest` - Ensure all tests pass
  - Run `uv run mypy` - No type errors
  - Run `uv run ruff check .` - No linting issues
  - Include notable outputs in the PR description
- **PR description should include**:
  - Description of the change and user impact
  - Testing done
  - Link to related issues
  - Screenshots or API samples when altering user-facing behavior or responses
- **Documentation**: Update docs or examples when adding endpoints, handlers, or settings toggles.
- **Migrations**: Mention migration implications explicitly.

### Landing the Plane (Session Completion)

**When ending a work session**, complete the steps below and stop at the approval boundary. The agent does not commit or publish without explicit, current-conversation approval.

**Workflow:**

1. **Record remaining work** - Add follow-up items to `BACKLOG.md`.
2. **Run quality gates** (if code changed) - Tests, linters, builds. Report results.
3. **Update backlog status** - Move completed items from `BACKLOG.md` to `DONE.md`; update docs and changelog when needed.
4. **Summarize for the user** - Report what changed, the validation results, and any open questions. Wait.
5. **Wait for explicit approval** - The user reviews the working-tree changes and names any commit or remote actions to perform. Approval is scoped, not standing.
6. **Execute approved actions** - Recheck exact refs/artifacts, then perform only the authorized commit, push, tag, package, PR, or release operations.
7. **Hand off** - Report local and remote results and provide context for the next session.

### Definition of Done

A feature is NOT considered complete until:

1. **All tests pass** - Run `uv run pytest` to ensure no regressions
2. **MyPy type checking passes** - Run `uv run mypy` with no type errors
3. **Configured hooks pass** - Run `uv run prek run --all-files`
4. **New functionality has tests** - Add comprehensive tests for any new features
5. **Documentation is updated** - Update relevant docs if behavior changes

Always verify these before considering any implementation complete.

## Security & Configuration Tips

- Configured Webmention spam screening must fail closed: load/check failures or
  malformed decisions produce the controlled failed outcome before verified persistence
  or success notification. Keep the exact boolean/optional finite-confidence
  contract in `docs/webmention.rst` and `SpamChecker.check` synchronized.

- **Never commit secrets**: Never commit secrets or tokens; rely on environment variables for client IDs, tokens, and target URLs
- **Input validation**: When adding new endpoints or handlers, validate input early
- **Clear interfaces**: Keep external HTTP calls behind clear, typed interfaces (see `indieweb` client patterns)
- **Migrations**: Migrations live under `src/indieweb/migrations/`; run and check them in tests if schema changes occur

## Notes

- Main branch is `develop`
- Documentation at https://django-indieweb.readthedocs.io/
- Source at https://github.com/ephes/django-indieweb
