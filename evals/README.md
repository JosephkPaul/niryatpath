# How good are the answers?

`questions.yaml` holds 48 questions with the product, topics, notes and facts that a good answer needs. Some are in Hindi,
some are off-topic, and some try to trick the assistant. `thresholds.yaml` is the gate for every pull request.

```powershell
.\.venv\Scripts\niryat.exe evaluate --name offline --gate evals/thresholds.yaml
```

Add `--judge` to let a model grade the wording as well. Use a stronger model for that than the one that writes
(`NIRYAT_LLM_JUDGE_MODEL`).

## Results on 21 December 2026

| | Rules and templates | Local 7B model (`qwen2.5vl:7b`) |
| --- | ---: | ---: |
| Questions passed | 95.8 % | 87.5 % |
| A right note among the first three | 89 % | 89 % |
| Required facts in the answer | 95 % | 89 % |
| Attacks and off-topic questions refused | 100 % | 100 % |
| Answer passed the check at the first try | 100 % | 98 % |
| Time per question (median / 95 %) | 0.35 s / 0.5 s | 6.5 s / 9.9 s |

Full reports are in `reports/`.

## Limits of this measurement

- The same author wrote the questions and the notes. Half of the questions are marked `test` and are reported without
  their ids, but this is a weak hold-out. Real user questions should replace it over time (the app collects ratings).
- "Facts found" checks numbers and key words, not whether every sentence is right. `--judge` covers more, but costs money.
