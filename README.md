# Bidirectional Parts Database

A parts lookup that works in both directions, built and measured on a fictional parts
catalogue.

**All data in this repository is fictional.** No real vehicle, manufacturer, brand, part
number or fitment appears anywhere.

**Status: in development (Phase 0, setup and plan).** The plan is in
[docs/PLAN.md](docs/PLAN.md), and decisions are logged in
[docs/DECISIONS.md](docs/DECISIONS.md).

## Checks

```
make check                      # lint, tests, personal-data scan, real names, commit identity, figures
powershell -File make.ps1 check # the same on Windows
```

None of the checks needs an API key or makes a network call. `make preflight` makes one
paid model call to confirm the key and model work.
