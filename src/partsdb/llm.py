"""Thin wrapper over the Anthropic Messages API, with every call's cost written to the ledger.

Only the extractor's fallback (Phase 2) and `preflight` use the model. Tests never call it.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from partsdb.config import load_config, repo_path

# ANTHROPIC_API_KEY is the SDK's usual variable. The Claude desktop app removes it from the
# shells it starts, so a project-specific name is accepted as a fallback (docs/DECISIONS.md).
KEY_VARIABLES = ("ANTHROPIC_API_KEY", "PARTSDB_ANTHROPIC_KEY")


class MissingApiKey(RuntimeError):
    pass


def api_key() -> str | None:
    return next((os.environ[v] for v in KEY_VARIABLES if os.environ.get(v)), None)


@dataclass
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0  # includes thinking tokens
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    @property
    def usd(self) -> float:
        price = load_config()["pricing_usd_per_mtok"].get(self.model)
        if not price:
            raise KeyError(f"no price for model {self.model} in config.yaml")
        return (
            self.input_tokens * price["input"]
            + self.cache_creation_input_tokens * price["cache_write"]
            + self.cache_read_input_tokens * price["cache_read"]
            + self.output_tokens * price["output"]
        ) / 1_000_000


@dataclass
class Reply:
    text: str
    stop_reason: str | None
    served_by: str
    usage: Usage


_client = None
_ledger_lock = threading.Lock()


def get_client():
    global _client
    if _client is None:
        key = api_key()
        if not key:
            raise MissingApiKey(
                "No API key found. Set ANTHROPIC_API_KEY (or PARTSDB_ANTHROPIC_KEY)."
            )
        import anthropic

        _client = anthropic.Anthropic(api_key=key, max_retries=4)
    return _client


def call(
    run: str,
    system: str,
    user: str,
    *,
    effort: str = "medium",
    max_tokens: int = 4000,
    schema: dict | None = None,
    client=None,
) -> Reply:
    """One Messages call with the configured extraction model. Logs the cost before returning."""
    client = client or get_client()
    model = load_config()["models"]["extract"]
    output_config: dict[str, Any] = {"effort": effort}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    resp = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config=output_config,
    )
    u = resp.usage
    usage = Usage(
        model=model,
        input_tokens=getattr(u, "input_tokens", 0) or 0,
        output_tokens=getattr(u, "output_tokens", 0) or 0,
        cache_read_input_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        cache_creation_input_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
    )
    log_cost(run, usage, resp.stop_reason, getattr(resp, "_request_id", None))
    text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
    return Reply(text, resp.stop_reason, getattr(resp, "model", model), usage)


def log_cost(run: str, usage: Usage, stop: str | None, request_id: str | None) -> dict[str, Any]:
    cfg = load_config()
    rec = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "run": run,
        "model": usage.model,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_read": usage.cache_read_input_tokens,
        "cache_write": usage.cache_creation_input_tokens,
        "usd": round(usage.usd, 6),
        "gbp": round(usage.usd * cfg["usd_to_gbp"], 6),
        "stop_reason": stop,
        "request_id": request_id,
    }
    path = repo_path(cfg["paths"]["ledger"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with _ledger_lock, open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec) + "\n")
    return rec
