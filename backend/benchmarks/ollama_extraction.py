import asyncio
import itertools
import json
import math
import subprocess
import time
from pathlib import Path
from statistics import median

import httpx2

from booking_draft import BookingDraftSession, OllamaBookingExtractor

MODEL = "qwen3:4b-instruct"
BASE_URL = "http://127.0.0.1:11434"
MODEL_DIGEST_PREFIX = "0edcdef34593"
REPO_REVISION = "3ad2e4599237461b7aeecce748f657ee3974ecf8"
OUTPUT = Path("colab-ollama-extraction-timings.json")
CPU_BASELINE_MS = {
    "wall_ms": (3559.14, 4119.0509),
    "eval_ms": (2849.61, None),
    "prompt_eval_ms": (345.19, None),
    "load_ms": (17.18, None),
}
FULL_DRAFT = {"date": "tomorrow", "time": "7 pm", "party_size": 4, "guest_name": "priya"}
CASES = [
    ("missing details", "I'd like to book a table.", None, {}),
    ("one-field answer", "Four.", "party_size", {"party_size": 4}),
    ("full request", "Tomorrow at 7 PM for four under Priya.", None, FULL_DRAFT),
    ("self-correction", "Tomorrow at 7 PM for six, actually make that four, under Priya.", None, FULL_DRAFT),
    ("read-back correction", "Actually, please change the party size to six guests.", None, {"party_size": 6}),
]


class TimedClient(httpx2.AsyncClient):
    async def post(self, url, **kwargs):
        response = await super().post(url, **kwargs)
        response.raise_for_status()
        self.last_response = response.json()
        return response


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def summarize(samples):
    warm = [sample for sample in samples if not sample["first_request"]]
    summary = {}
    for stage in CPU_BASELINE_MS:
        values = sorted(row[stage] for row in warm)
        summary[stage] = {
            "median": median(values),
            "p95": values[math.ceil(0.95 * len(values)) - 1],
        }
    return summary


async def run():
    async with TimedClient(timeout=180.0, trust_env=False) as client:
        model_list = (await client.get(f"{BASE_URL}/api/tags")).json()["models"]
        model = next(item for item in model_list if item["name"] == MODEL)
        if not model["digest"].removeprefix("sha256:").startswith(MODEL_DIGEST_PREFIX):
            raise RuntimeError(f"Model digest changed since the CPU baseline: {model['digest']}")
        running = (await client.get(f"{BASE_URL}/api/ps")).json()["models"]
        if running:
            # Stop only this run's model so a rerun starts unloaded.
            if {item["name"] for item in running} != {MODEL}:
                raise RuntimeError("Another model is already loaded. Use a fresh Colab runtime.")
            await client.post(f"{BASE_URL}/api/generate", json={"model": MODEL, "keep_alive": 0})
            for _ in range(50):
                if not (await client.get(f"{BASE_URL}/api/ps")).json()["models"]:
                    break
                await asyncio.sleep(0.2)
            else:
                raise RuntimeError("Ollama did not unload the model")

        gpu = command("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader")
        version = (await client.get(f"{BASE_URL}/api/version")).json()["version"]
        extractor = OllamaBookingExtractor(client, BASE_URL, MODEL)
        samples = []
        report = {
            "extractor_commit": REPO_REVISION,
            "model": MODEL,
            "digest": model["digest"],
            "ollama_version": version,
            "gpu": gpu,
            "cpu_baseline_ms": CPU_BASELINE_MS,
            "samples": samples,
        }

        cases = itertools.chain([CASES[2]], *(CASES[i:] + CASES[:i] for i in range(4)))
        for index, (name, transcript, field, expected) in enumerate(cases):
            started = time.perf_counter_ns()
            update = await extractor.extract(transcript, field)
            elapsed = (time.perf_counter_ns() - started) / 1_000_000
            data = client.last_response
            if index == 0:
                processor = command("ollama", "ps")
                print(f"{gpu}\nOllama {version}\n{processor}", flush=True)
                if "100% GPU" not in processor:
                    raise RuntimeError("Ollama did not fit the full model on GPU. Check the runtime and Ollama log.")
                report["ollama_ps"] = processor

            draft = BookingDraftSession()
            draft.apply(update, transcript)
            actual = {
                key: value.casefold() if isinstance(value, str) else value
                for key, value in draft.draft.model_dump(exclude_none=True).items()
            }
            sample = {
                "case": name,
                "first_request": index == 0,
                "wall_ms": elapsed,
                **{key.removesuffix("_duration") + "_ms": data[key] / 1_000_000 for key in
                   ("total_duration", "load_duration", "prompt_eval_duration", "eval_duration")},
                **{key: data.get(key) for key in ("prompt_eval_count", "prompt_eval_cached_count", "eval_count")},
                "matches_expected": actual == expected and not update.unclear_fields,
                "draft": draft.draft.model_dump(exclude_none=True),
                "unclear_fields": update.unclear_fields,
            }
            samples.append(sample)
            OUTPUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"{index:02d} {name:<23} {elapsed:7.1f} ms   "
                  f"generation {sample['eval_ms']:6.1f} ms   "
                  f"draft {'matches' if sample['matches_expected'] else 'differs'}", flush=True)

        summary = summarize(samples)
        report["warm_summary_ms"] = summary
        OUTPUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("\nStage               Laptop median     GPU median        GPU p95")
        for name, (cpu_median, _) in CPU_BASELINE_MS.items():
            values = summary[name]
            print(f"{name:<20} {cpu_median:9.1f} ms   {values['median']:9.1f} ms   {values['p95']:9.1f} ms")
        print(f"\nEnd-to-end extraction median speedup: {CPU_BASELINE_MS['wall_ms'][0] / summary['wall_ms']['median']:.2f}x")
        print(f"Drafts matching expected fields: {sum(r['matches_expected'] for r in samples)}/{len(samples)}")
        print(f"Raw results: {OUTPUT.resolve()}")


if __name__ == "__main__":
    asyncio.run(run())
