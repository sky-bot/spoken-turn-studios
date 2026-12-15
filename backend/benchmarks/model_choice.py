"""Compare warm booking extraction across local Ollama and offered OpenAI models.

Run from backend with OPENAI_API_KEY set: python benchmarks/model_choice.py --output results.json
The script sends only synthetic booking phrases and never records credentials.
"""

import argparse
import asyncio
import json
import math
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from booking_draft import (
    BookingDraftSession, BookingExtractionError, OllamaBookingExtractor,
    OpenAIBookingExtractor, OPENAI_MODELS, configured_openai_key,
)


CASES = [
    ("missing details", "I'd like to book a table.", None, {}),
    ("one-field answer", "Four.", "party_size", {"party_size": 4}),
    ("full request", "Tomorrow at 7 PM for four under Priya.", None,
     {"date": "tomorrow", "time": "7 pm", "party_size": 4, "guest_name": "priya"}),
    ("self-correction", "Tomorrow at 7 PM for six, actually make that four, under Priya.", None,
     {"date": "tomorrow", "time": "7 pm", "party_size": 4, "guest_name": "priya"}),
    ("read-back correction", "Actually, please change the party size to six guests.", None,
     {"party_size": 6}),
]
API_MODELS = ("gpt-6-luna", "gpt-5.4-mini", "gpt-6.1-terra")
DEFAULT_LOCAL_MODELS = ("qwen3:4b-instruct",)


class TimedClient(httpx2.AsyncClient):
    async def post(self, url, **kwargs):
        response = await super().post(url, **kwargs)
        self.last_response = response
        return response


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[math.ceil(fraction * len(ordered)) - 1]


def summary(samples, models):
    result = {}
    for model in models:
        rows = [row for row in samples if row["model"] == model and not row["warmup"]]
        good = [row["wall_ms"] for row in rows if row["error"] is None]
        result[model] = {
            "samples": len(rows), "successful_requests": len(good),
            "matching_drafts": sum(row["matches_expected"] for row in rows),
            "median_ms": median(good) if good else None,
            "p95_ms": percentile(good, .95) if good else None,
        }
    return result


async def run(output: Path, repeats: int, ollama_url: str, ollama_models: tuple[str, ...],
              local_only: bool, timeout: float):
    key = configured_openai_key()
    if not key and not local_only:
        raise RuntimeError("OPENAI_API_KEY is required for this comparison")
    async with TimedClient(timeout=timeout, trust_env=False) as local_client, TimedClient(timeout=timeout) as api_client:
        tags = (await local_client.get(f"{ollama_url}/api/tags")).json()["models"]
        local_details = {row["name"]: row for row in tags if row["name"] in ollama_models}
        missing = set(ollama_models) - local_details.keys()
        if missing:
            raise RuntimeError(f"Local models unavailable: {', '.join(sorted(missing))}")
        api_models = () if local_only else API_MODELS
        models = tuple(f"local:{name}" for name in ollama_models) + api_models
        extractors = {f"local:{name}": OllamaBookingExtractor(local_client, ollama_url, name)
                      for name in ollama_models}
        extractors.update({name: OpenAIBookingExtractor(api_client, key, name) for name in api_models})
        report = {
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            "machine": platform.platform(),
            "ollama_models": {name: local_details[name]["digest"] for name in ollama_models},
            "ollama_version": (await local_client.get(f"{ollama_url}/api/version")).json()["version"],
            "repeats_per_case": repeats, "models": models, "samples": [],
        }

        async def sample(model, case, warmup=False):
            name, transcript, requested_field, expected = case
            client = local_client if model.startswith("local:") else api_client
            client.last_response = None
            started = time.perf_counter_ns()
            error = None
            actual = None
            unclear = None
            try:
                update = await extractors[model].extract(transcript, requested_field)
                session = BookingDraftSession()
                session.apply(update, transcript)
                actual = session.draft.model_dump(exclude_none=True)
                unclear = update.unclear_fields
            except (BookingExtractionError, httpx2.HTTPError) as exc:
                error = type(exc).__name__
            elapsed = (time.perf_counter_ns() - started) / 1_000_000
            normalized = {k: v.casefold() if isinstance(v, str) else v for k, v in (actual or {}).items()}
            response = client.last_response
            provider_ms = None
            status = response.status_code if response is not None else None
            if response is not None and model.startswith("local:") and status == 200:
                provider_ms = response.json().get("total_duration", 0) / 1_000_000
            elif response is not None:
                value = response.headers.get("openai-processing-ms")
                provider_ms = float(value) if value else None
            row = {
                "model": model, "case": name, "warmup": warmup,
                "wall_ms": elapsed, "provider_ms": provider_ms, "http_status": status,
                "matches_expected": error is None and normalized == expected and not unclear,
                "draft": actual, "unclear_fields": unclear, "error": error,
            }
            report["samples"].append(row)
            output.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"{model:<15} {name:<23} {elapsed:7.1f} ms  "
                  f"{'match' if row['matches_expected'] else 'DIFF'}  {error or ''}", flush=True)

        # Prime every provider once; measured calls are interleaved by case and model.
        for model in models:
            await sample(model, CASES[2], warmup=True)
        for _ in range(repeats):
            for case in CASES:
                for model in models:
                    await sample(model, case)
        report["summary"] = summary(report["samples"], models)
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report["summary"], indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("model-choice-results.json"))
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-model", action="append", dest="ollama_models",
                        help="Local model to include; repeat for several. Defaults to the app local model.")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    asyncio.run(run(args.output, args.repeats, args.ollama_url, tuple(args.ollama_models or DEFAULT_LOCAL_MODELS),
                    args.local_only, args.timeout))
