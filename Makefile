.PHONY: check lint test scan names emails numbers preflight costs

# Everything CI runs that needs no API key. On Windows: powershell -File make.ps1 <target>
check: lint test scan names emails numbers

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .

test:
	uv run --locked pytest

scan:
	uv run --locked python scripts/scan_personal.py --history

names:
	uv run --locked python scripts/check_real_names.py --history

emails:
	uv run --locked python scripts/check_commit_emails.py

numbers:
	uv run --locked python scripts/check_numbers.py

# Paid: one minimal model call. Needs an API key.
preflight:
	uv run --locked partsdb preflight

costs:
	uv run --locked partsdb costs
