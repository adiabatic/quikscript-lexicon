.PHONY: all artifacts site payload preview books pages serve-locally bundle vsix install-vsix check lint test validate freshness

VSIX = dist/quikscript-vscode-$(shell node -p "require('./editor/vscode/package.json').version").vsix

all: artifacts

artifacts:
	uv run python -m qslex.build

site:
	uv run python -m qslex.desk
	uv run python -m qslex.lookup_page

payload:
	uv run python -m qslex.payload

preview:
	uv run python -m qslex.preview

books:
	uv run python -m qslex.books

# The directory GitHub Pages serves: the committed site/ plus the books' web pages, which are built here and never committed. The Pages workflow runs this target with PAGES_PYTHON set to a Python with no packages installed, so the site command must need none.
PAGES ?= tmp/site
PAGES_PYTHON ?= uv run python
PORT ?= 8000

pages:
	rm -rf $(PAGES)
	mkdir -p $(PAGES)
	cp -R site/. $(PAGES)/
	PYTHONPATH=src $(PAGES_PYTHON) -m qslex.books site --out $(PAGES)

# Serves the deploy directory at / on all interfaces, so a phone on the same network can load it. `::` also answers .local names that resolve to IPv6 addresses.
serve-locally: pages
	uv run python -m http.server $(PORT) --bind :: --directory $(PAGES)

bundle:
	cd editor/server && npm ci --no-audit --no-fund && npm run bundle

vsix:
	cd editor/server && npm ci --no-audit --no-fund && node bundle.js ../vscode/dist/quikscript-lsp
	cd editor/vscode && npm ci --no-audit --no-fund && npx --yes @vscode/vsce@3.9.2 package --out ../../dist/

install-vsix: vsix
	code --install-extension $(VSIX) --force

check: lint test validate freshness

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

test:
	uv run pytest

validate:
	uv run python -m qslex.validate

freshness:
	uv run python -m qslex.build --check
	uv run python -m qslex.desk --check
	uv run python -m qslex.lookup_page --check
	uv run python -m qslex.payload --check
	uv run python -m qslex.preview --check
	uv run python -m qslex.books --check
