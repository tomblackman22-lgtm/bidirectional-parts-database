.PHONY: check lint test scan names emails numbers generate calibrate extraction preflight costs heldout roundtrip site site-check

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

# Writes the fictional world for the development seeds into out/ and results/world_summary.json.
generate:
	uv run --locked partsdb generate

# Private: reads the owner's own data from PARTSDB_CALIBRATION_SOURCE. Never run in CI.
calibrate:
	uv run --locked --group calibrate python calibrate/measure.py

# Paid: Phase 2 extraction measurement (model calls on the labelled sample; resumable).
extraction:
	uv run --locked partsdb extraction

# Paid: one minimal model call. Needs an API key.
preflight:
	uv run --locked partsdb preflight

costs:
	uv run --locked partsdb costs

# Phase 4: held-out stories, baseline and validator-v1 (refuses if the validator changed).
heldout:
	uv run --locked partsdb heldout

# Phase 5: H3 round trip and conflicts on the held-out seeds (run heldout first).
roundtrip:
	uv run --locked partsdb roundtrip

# Phase 6: build the demo site into docs/ (run heldout first).
site:
	uv run --locked partsdb site

# Phase 6: open each demo page from the file system in headless Chrome, network blocked.
site-check:
	uv run --locked python scripts/check_site_offline.py
