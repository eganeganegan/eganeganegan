.PHONY: sync check generate preview

sync:
	uv sync

check:
	uv run ruff check .
	uv run ruff format --check .
	uv run pytest

generate:
	uv run workstation

preview:
	uv run workstation --offline --pdb 1CRN --output data/cache/preview
