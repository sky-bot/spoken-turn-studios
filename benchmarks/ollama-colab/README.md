# Ollama booking extraction on Colab T4

Run on December 14, 2026 using the notebook in this directory. The same booking extractor at commit `3ad2e459`, Ollama `0.40.19`, and `qwen3:4b-instruct` digest `0edcdef34593` were used for the laptop and GPU comparison. The T4 had 15 GiB of VRAM and `ollama ps` reported 100% GPU. Inputs are five synthetic booking transcripts, repeated across 20 warm trials following one unloaded-model trial.

| Stage | Laptop warm median | T4 warm median | T4 warm p95 |
| --- | ---: | ---: | ---: |
| Extraction request | 3,559 ms | 729 ms | 825 ms |
| JSON generation | 2,850 ms | 667 ms | 779 ms |
| Prompt processing | 345 ms | 26 ms | 49 ms |
| Model load | 17 ms | 1.5 ms | 3.3 ms |

The T4 warm extraction median was **4.88× faster**. All **21/21** drafts matched expected fields. The first measured request after unloading the model took 4,293 ms, including 3,219 ms of load time.

A separate first request on a newly started Colab runtime timed out while the Ollama runner was loading. The log reported approximately 63 seconds to start the runner. The measured unloaded-model request therefore does **not** represent a fresh-runtime cold start. Free Colab GPU availability and runtime startup are variable, so this is a benchmark of warm extraction, not a hosting service-level result.

See the notebook for the reproducible procedure and the JSON file for individual samples. No real booking data or service credentials were used.

## Backend script

The exact benchmark program executed by the notebook is also checked in at [`backend/benchmarks/ollama_extraction.py`](../../backend/benchmarks/ollama_extraction.py). The notebook installs dependencies, starts Ollama, then writes and runs this program in Colab. Keeping the script in `backend/` makes the extraction workload reviewable beside the application code.

To run it on another GPU machine, start Ollama `0.40.19`, pull the pinned `qwen3:4b-instruct` model, install the backend dependencies, and run from the `backend` directory:

```powershell
python benchmarks/ollama_extraction.py
```

The script requires `nvidia-smi`, verifies the model digest and full GPU placement, and writes `colab-ollama-extraction-timings.json` in the current directory. It unloads the model before the first measured request. The notebook remains the recorded Colab execution environment for the results above.
