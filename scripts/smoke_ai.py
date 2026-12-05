"""Opt-in Groq smoke test. Sends synthetic text and never prints provider bodies."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import from_env
from backend.services.intelligence import ANSWER_SCHEMA, answer_sections, decode
from backend.services.providers import Groq, ProviderError, Transport, objects, web_sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Allow real requests using the configured Groq key")
    parser.add_argument("--web", action="store_true", help="Also exercise paid browser search with a public query")
    options = parser.parse_args()
    if not options.live:
        parser.error("--live is required because the smoke test uses real provider capacity")
    config = from_env().ai
    if not config.enabled or not config.api_key:
        print("Groq is disabled or GROQ_API_KEY is missing.", file=sys.stderr)
        return 2
    client = Groq(config, Transport())
    deadline = lambda: time.monotonic() + config.timeout
    try:
        catalog = client.request("/models", deadline=deadline())
        models = {row["id"] for row in objects(catalog.get("data")) if isinstance(row.get("id"), str)}
        if config.chat_model not in models:
            print("Configured chat model was not listed.", file=sys.stderr)
            return 1
        print("Model catalog: connected; chat model listed")
        message, _ = client.chat(config.chat_model, [
            {"role": "system", "content": "Return the specified answer JSON with a single cited section. "
             "Use heading, text, citations and code_example fields. Cite S1. Set insufficient=false."},
            {"role": "user", "content": "Evidence S1: An inverted index maps terms to documents. What does an inverted index do?"},
        ], deadline=deadline(), schema=ANSWER_SCHEMA, max_tokens=256)
        sections = answer_sections(decode(message), [{"id": "S1"}])
        if not sections:
            print("Structured generation returned no answer.", file=sys.stderr)
            return 1
        print("Cited generation: verified")
        if options.web:
            message, _ = client.chat(config.web_model, [
                {"role": "user", "content": "Use browser search to find Python's official documentation homepage."}
            ], deadline=deadline(), web=True)
            if not web_sources(message):
                print("Browser search: no verifiable source metadata returned.", file=sys.stderr)
                return 1
            print("Browser search: verified source metadata")
    except ProviderError as err:
        print(f"Groq smoke failed ({err.code}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
