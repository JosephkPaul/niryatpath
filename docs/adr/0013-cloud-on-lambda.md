# 13. The cloud version sleeps when nobody uses it

Status: accepted, 22 December 2026

## Context

The third stage has two goals that pull in different directions: at least 100 users, and the lowest possible cost. Exporters work
in Indian office hours. At night, and in the first months, almost nobody is there. A server that waits costs the same as a server that works.

## Decision

- **AWS Lambda for the three programs.** The API and the tasks are the same container image as before. The [Lambda Web Adapter](https://github.com/awslabs/aws-lambda-web-adapter)
  translates events into normal web requests, so there is no second version of our code. The Java engine is a zip file, because then Lambda SnapStart is free.
- **CloudFront in front of everything.** One address for files and API means no CORS and first-party cookies. The function URLs accept only signed requests, so nobody can go around CloudFront. Answers of the assistant are streamed.
- **PostgreSQL that also sleeps**: Neon, or Databricks Lakebase. It is the only store, as in stage 2.
- **A queue for slow work.** The table `jobs` stays the truth. SQS only wakes the tasks function up. A lost message is found by the daily run.
- **No secret in the configuration.** Functions know the name of a folder in the Parameter Store. A person puts the secrets there. They never appear in the state of OpenTofu, in GitHub or in a log.
- **Brakes for money.** A limit per user and day, a budget for models per day over all users (after that templates answer), at most two plans at the same time, and alarms before and not after the money is gone.
- **OpenTofu** describes all of it. GitHub signs in with short tokens. The role that shows a plan can change nothing.

## Alternatives

| Alternative | Why not |
|---|---|
| Containers on ECS Fargate behind a load balancer | Good for constant load. Here the load balancer alone costs more per month than everything else together |
| One small virtual machine with the compose file of stage 2 | The cheapest way to 100 users, and a fine choice. But one machine is one point of failure, and somebody has to patch it |
| Kubernetes | Too much to operate for three programs |
| API Gateway instead of function URLs | Costs more per request and adds a second layer that has to be configured for streaming |
| Aurora Serverless | Good, but it costs more at rest, and it needs a private network, which needs a NAT gateway for the way out |
| Lambda "Web Functions" | New and close to what the adapter does, but only for zip files and a preview for Python. Worth a second look later |

## Consequences

- The first visitor after a pause waits: some seconds for Python, and about half a second for the database. SnapStart for the API makes it about one second and costs a few dollars per month, so it is a switch (`snap_start`).
- With SnapStart, secrets are part of the picture of the memory. After you change a secret, start a release.
- Everything runs on a laptop first: [`infra/aws/local`](../../infra/aws/local/compose.yaml) starts the same images in Amazon's emulator, with a pretend queue and Parameter Store. CI does that on every pull request.
- What the emulator cannot show: signatures, permissions, real streaming through CloudFront, and parallel instances. The first real release needs a person who watches it.
- Claude on Bedrock runs through a global profile, so AWS may calculate an answer in another region. That is why personal numbers are removed before a question reaches a model. From Mumbai, the profile `in.anthropic.claude-haiku-5-5` stays in India, for 10 % more.
- Bedrock has two addresses. We use `bedrock-runtime`, which [AWS recommends for new programs](https://docs.aws.amazon.com/bedrock/latest/userguide/endpoints.html). The other one, `bedrock-mantle`, [does not exist in Singapore](https://docs.aws.amazon.com/bedrock/latest/userguide/endpoints-region-availability.html), and in Mumbai it [does not have Haiku 5.5](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html) (December 2026).
