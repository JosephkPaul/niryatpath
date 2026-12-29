# Who finds a wrong sentence? guarded

2026-12-25, judge `qwen2.5vl:7b`. 48 sentences whose truth is known, see edge/evals/claims.ts.

| Sentence | Taken out by the check of the app | Refused by the judge |
| --- | --- | --- |
| right (should be 0) | 0 % (0 of 24, 0 % to 14 %) | 25 % (6 of 24, 12 % to 45 %) |
| wrong: number | 100 % (4 of 4, 51 % to 100 %) | 100 % (4 of 4, 51 % to 100 %) |
| wrong: unit | 100 % (4 of 4, 51 % to 100 %) | 100 % (4 of 4, 51 % to 100 %) |
| wrong: not | 0 % (0 of 4, 0 % to 49 %) | 100 % (4 of 4, 51 % to 100 %) |
| wrong: who | 0 % (0 of 4, 0 % to 49 %) | 100 % (4 of 4, 51 % to 100 %) |
| wrong: condition | 0 % (0 of 4, 0 % to 49 %) | 75 % (3 of 4, 30 % to 95 %) |
| wrong: added | 0 % (0 of 4, 0 % to 49 %) | 100 % (4 of 4, 51 % to 100 %) |
| **all wrong ones** | 33 % (8 of 24, 18 % to 53 %) | 96 % (23 of 24, 80 % to 99 %) |
| agreement with the truth (kappa) | 0.33 | 0.71 |
