# Justfile for django-indieweb project development

# Default recipe - show available commands
default:
    @just --list

SLOPSCOPE_SPEC := env_var_or_default("SLOPSCOPE_SPEC", "slopscope")

# Install Python dependencies via uv
install:
    uv sync

# Run the full test suite
test:
    uv run pytest

# Run a specific test (pass path or node id)
test-one TARGET:
    uv run pytest {{TARGET}} -v

# Run lint, typecheck, and tests
check:
    just lint
    just typecheck
    just test

# Run linting and formatting with ruff
lint:
    uv run ruff check --fix .
    uv run ruff format .

# Run type checks with mypy
typecheck:
    uv run mypy

# Run configured repository hooks
hooks:
    uv run prek run --all-files

# Count repository lines with language, area, and directory summaries
loc:
    @uv run --prerelease allow --with "{{SLOPSCOPE_SPEC}}" --with rich slopscope .

# Generate a CycloneDX SBOM from the locked runtime dependency graph
sbom:
    mkdir -p dist
    uv export --format cyclonedx1.5 --preview-features sbom-export --frozen --no-dev > dist/django-indieweb-sbom.cdx.json

# Remove build artifacts
clean-build:
    rm -fr build/
    rm -fr dist/
    rm -fr *.egg-info

# Remove Python file artifacts
clean-pyc:
    find . -name '*.pyc' -exec rm -f {} +
    find . -name '*.pyo' -exec rm -f {} +
    find . -name '*~' -exec rm -f {} +

# Remove all build and Python artifacts
clean: clean-build clean-pyc

# Refresh the generated management-command reference
docs-api:
    #!/usr/bin/env sh
    set -eu
    mkdir -p docs/_build
    stubs=$(mktemp -d docs/_build/api.XXXXXX)
    trap 'rm -rf "$stubs"' EXIT
    uv run sphinx-apidoc --no-toc -o "$stubs" src/indieweb "**/migrations/*"
    mv "$stubs/indieweb.management.commands.rst" docs/

# Generate Sphinx HTML documentation and open in browser
docs: docs-api
    uv run python docs/build_preview.py
    uv run python -c "import webbrowser; from pathlib import Path; webbrowser.open(Path('docs/_build/html/index.html').absolute().as_uri())"
