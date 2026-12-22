# What the cloud version costs

This is a calculation, not a bill: nobody has released this version to a real AWS account yet. Prices are list prices without
tax, read on 22 December 2026. AWS prices are those of US East; Singapore and Mumbai can differ a little.
Check them in the [AWS calculator](https://calculator.aws) before you decide.

## 100 users in one month

The assumption: 100 people use the app on 22 working days. Everybody asks 5 questions a day and opens pages that need 20 other
requests. That is 11,000 questions and 44,000 requests. There are 100 export plans.

| Part | Use | Free every month | Per month |
|---|---|---|---:|
| Lambda, computing | 11,000 questions of 8 s, 44,000 requests of 0.2 s, 100 plans of 60 s, with 1.73 GB: about 178,000 GB-seconds | [400,000 GB-seconds](https://aws.amazon.com/lambda/pricing/) | 0 $ |
| Lambda, requests | about 100,000, with the rules engine | 1 million | 0 $ |
| CloudFront | a few GB | [1 TB](https://aws.amazon.com/blogs/networking-and-content-delivery/introducing-flat-rate-pricing-plans-with-no-overages) | 0 $ |
| Database (Neon) | awake for 10 hours on 22 days with a quarter of a unit: 55 hours of a full unit | [100 hours, 1 GB](https://neon.com/pricing) | 0 $ |
| Claude Haiku 5.5 | 6,000 tokens in and 1,500 out for each question | nothing | 15 $ |
| Images, files, logs, queue, alarms | up to five releases of two images, and three more for plans | partly | 1 to 3 $ |
| **Together** | | | **about 16 to 18 $** |

Without a language model (`LLM_PROVIDER=offline`) only the last small line is left.

The model is the largest part and the least certain. The tokens per question are an estimate, because nobody has measured them
with this model yet. After the first week, the cost report in the back office shows the real number. The price is
[0.10 $ per million tokens in and 0.50 $ out](https://platform.claude.com/docs/en/models/haiku-5-5/overview), for prompts of up to
100,000 tokens. Ours are far below that.

## What can become more expensive

- **More users.** Without the free amount, the computing above costs about 3 $ (0.0000166667 $ per GB-second on x86; our
  functions use Arm, which is cheaper). So the model stays the largest part: ten times the users is about ten times the model.
- **The database outgrows the free plan.** Then [Neon](https://neon.com/pricing) takes 0.106 $ for one hour of a full unit and
  0.35 $ per GB and month. The 55 hours above would cost about 6 $.
- **`SNAP_START=true`** keeps a picture of the memory of the API, for about 7 $ per month.
- **`LLM_MODEL=in.anthropic.claude-haiku-5-5`** keeps questions in India, and costs
  [10 % more](https://platform.claude.com/docs/en/build-with-claude/claude-on-amazon-bedrock-legacy) per token.
- **A larger model.** Claude Sonnet 5.5 costs 20 times as much per token. The budget below still holds, because the program
  knows the prices. A Claude model that is missing in its list counts as the most expensive one.

## The brakes

| Brake | Default | What happens |
|---|---|---|
| `daily_question_limit` | 40 per user | the user can go on the next day |
| `daily_budget_usd` | 2 $ for all users | rules and templates answer until midnight UTC. So models cost at most about 62 $ in a month |
| two plans at the same time | fixed | the others wait in the queue |
| `monthly_budget_usd` | 30 $ | AWS sends a mail at 80 %, and when the forecast is above 100 %. It switches nothing off |

The daily budget is checked before each question. Questions that already run may finish, so a day can end a little above it.

## Is it fast enough for 100 users?

An instance of the API works on one request at a time. So what counts is not how many people have the app open, but how many
requests run in the same moment: requests per second, times seconds per request.

- 100 people who all click or ask every 10 seconds make 10 requests per second.
- If one in four is a question of 8 seconds with a model, and the others take 0.2 seconds, about 22 instances work at the same time.
- In normal use, 11,000 questions in 220 hours, it is less than one on average.

**A new AWS account may only have a limit of 10 instances at the same time.** Look at Service Quotas, Lambda, "Concurrent
executions", before you invite 100 people, and ask for 1,000. It costs nothing. Above the limit, visitors see errors, and the
alarm `api-throttled` tells you.

The load test plays those 100 people:

```powershell
.\scripts\stack.ps1
uv run python loadtest/users.py http://localhost:8080 --users 90 --minutes 3
```

(90, because one address may only sign up 100 times in five minutes. CI raises that limit and tests 100.)
It fails when a request fails, or when more than 5 of 100 searches take longer than 1 second or answers longer than 3. CI runs it
against the open-source stack with offline answers, and shows the result in the summary of the run. It measures our program and
the database, not Lambda. Do the same with the real address after the first release.

This is the run of 22 December 2026 with 100 people: 1,956 requests in 3 minutes, and none failed. One small machine of GitHub ran
everything at once: the app, the database, the tracing, the dashboards, the back office and the 100 people.

| Step | Median | 95 of 100 are faster than | Slowest | Goal for the 95 |
| --- | ---: | ---: | ---: | ---: |
| Sign up | 0.14 s | 0.61 s | 1.07 s | |
| Search | 0.04 s | 0.13 s | 0.33 s | 1 s |
| Duty and savings | 0.02 s | 0.06 s | 0.23 s | 1 s |
| Rules of origin | 0.01 s | 0.04 s | 0.22 s | 1 s |
| Ask the assistant | 0.51 s | 1.71 s | 2.28 s | 3 s |

The first run failed: half of the answers took longer than 18 seconds. There were two reasons.

- **Connections.** Every request of a signed-in person kept one connection to the database while it waited for a second one. Ten
  such requests held all there were, and then waited for each other.
- **Computing.** The model that sorts the notes kept the processor busy most of the time. A compressed form of the same model
  finds the right notes just as often, and a question needs about a quarter of the computing time.

The test changed too. The 100 people used to arrive within 10 seconds, and now they arrive within 40. The old program fails the
new test as well: with it, half of the answers took longer than 11 seconds on another machine with two cores.

**The machine matters as much as the program.** GitHub gives every run another machine. Two runs of the same evening needed
0.32 and 0.55 seconds for a question, with three changed lines between them. On a slow machine, the test failed again with 8 seconds. The tracing (MLflow) takes a fifth of the
computing time, so CI now stops it, the dashboards and the back office before the test. That is also what the commands above
start. If your own server runs all of them for 100 people, give it four cores.
