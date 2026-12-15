# Booking extraction model comparison

Measured on December 15, 2026, on a Windows laptop with an Intel Core i7-1370P, 14 cores / 20 threads, and 31.5 GiB RAM. Ollama 0.40.19 ran `qwen3:4b-instruct` on **100% CPU**. Hosted models used the configured server-side OpenAI key. Each model received the same five synthetic reservation phrases, including a self-correction and a read-back correction. One warmup request per model was excluded. The main comparison used two measured repeats of each phrase, interleaved by model. Times cover the complete booking extractor request and draft validation, after a transcript is available. They exclude transcription, speech synthesis, and audio playback.

| Booking model | Measured turns | Correct drafts | Median | p95 | Published input / output price per 1M tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Local Qwen3 4B instruct (CPU) | 10 | 10 | 3.17 s | 3.98 s | No token fee |
| GPT-6 Luna | 10 | 9 | 2.73 s | 7.27 s | $0.10 / $0.50 |
| GPT-5.4 mini | 10 | 10 | **1.06 s** | **1.21 s** | $0.75 / $4.50 |
| GPT-6.1 Terra | 10 | 10 | 2.62 s | 4.61 s | $1.00 / $5.00 |

Luna's incorrect turn was a read-back correction: it returned an empty draft for “Actually, please change the party size to six guests.” All requests in the main comparison completed. GPT-5.4 mini was about **3.0× faster** than the local Qwen3 4B median in this run. Published prices are Standard text token rates as of the measurement date; actual charges depend on token counts and any pricing changes. See the [OpenAI pricing page](https://developers.openai.com/api/docs/pricing).

## Additional local models

A bounded local-only follow-up used a 12-second request timeout and one measured pass of the same five phrases. This is exploratory and has fewer samples than the main comparison.

| Local model | Completed / measured | Correct drafts | Median of completed turns | Result |
| --- | ---: | ---: | ---: | --- |
| Qwen3.5 4B | 0 / 5 | 0 | — | All five requests timed out at 12 s |
| Qwen3 1.7B | 2 / 5 | 2 | 9.09 s | Three requests timed out at 12 s |

The alternative local models were installed on this machine but are not choices in the app UI. They are not faster options on this CPU under the measured configuration. A timeout is not counted as a successful latency sample. The observed p95 values are nearest-rank values from only ten turns, so they are sensitive to individual slow requests.

## Reproduce

The script is [`backend/benchmarks/model_choice.py`](../../backend/benchmarks/model_choice.py). Install `backend/requirements.txt`, run Ollama locally, pull the intended local model, and set `OPENAI_API_KEY` in the backend environment or ignored `backend/.env`. From `backend/`, run:

```powershell
python benchmarks/model_choice.py --ollama-model qwen3:4b-instruct --repeats 2 --timeout 15 --output ../benchmarks/model-choice/new-main.json
python benchmarks/model_choice.py --local-only --ollama-model qwen3.5:4b --ollama-model qwen3:1.7b --repeats 1 --timeout 12 --output ../benchmarks/model-choice/new-local.json
```

The script never prints or stores the key. The [main raw results](raw-main.json) and [local follow-up results](raw-local.json) include every warmup and measured sample, model digests, and draft match results. No real booking data was used. Live request timing varies with network and provider load.
