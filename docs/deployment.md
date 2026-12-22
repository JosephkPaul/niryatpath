# Deployment

Everything runs on your own computer first. Then there are two independent places in the cloud: AWS for the app, Databricks for the data.

| You want to | Command | Costs |
|---|---|---|
| work on the code | `.\scripts\dev.ps1` | nothing |
| run the open-source stack | `.\scripts\stack.ps1 -With office,observe` | nothing |
| try the cloud version without an account | see [the pretend cloud](#the-pretend-cloud) | nothing |
| release the app to AWS | [AWS](#aws) | see [costs.md](costs.md) |
| release the lakehouse to Databricks | [Databricks](#databricks) | nothing on the Free Edition |

## The pretend cloud

The same images that go to AWS run in Amazon's Lambda emulator. Moto pretends to be the queue and the Parameter Store.

```powershell
npm --prefix web run build
```

```powershell
docker compose -f infra/aws/local/compose.yaml up --build --detach
```

```powershell
python scripts/smoke.py http://127.0.0.1:9080 --with-account
```

Open http://localhost:9080. To stop it and delete its data: `docker compose -f infra/aws/local/compose.yaml down --volumes`.

## AWS

> Nobody has released this version to a real AWS account yet. The infrastructure is checked with `tofu validate`, with tests against invented answers, and against a pretend AWS (Moto).
> Permissions, signatures and streaming through CloudFront show themselves only in a real account. So stay close to the first release, and read the plan before you say yes.

### Once: prepare the account

You need the [AWS CLI](https://aws.amazon.com/cli/), [OpenTofu](https://opentofu.org/docs/intro/install/) 1.10 or newer, and the [GitHub CLI](https://cli.github.com/). Do these steps yourself: they need your passwords, and some of them can cost money.

1. **Database.** Create a PostgreSQL database with the extension `vector`. [Neon](https://neon.com) has a free plan; its region closest to India is Singapore. If your data must stay in India, use Databricks Lakebase in Mumbai,
   `ap-south-1` for everything else, and the model `in.anthropic.claude-haiku-5-5`. You need two addresses: the pooled one (Neon: with `-pooler` in the name) for the app, and the direct one for changes of the structure.
2. **Models.** AWS switches a model on for your account [when somebody uses it for the first time](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html). This needs rights for the AWS Marketplace, which the app does not have.
   So do it once yourself: open Claude Haiku 5.5 in the playground of the Bedrock console and say hello. If your account does not get this model, set the variable `LLM_PROVIDER` to `offline`. Then rules and templates answer, without any model.
3. **State, registry and roles.** Sign in with your own user and look at the plan before you agree:

   ```powershell
   cd infra/aws/bootstrap; tofu init; tofu apply
   ```

   If your account already trusts GitHub because of another project, import that provider first: `tofu import aws_iam_openid_connect_provider.github arn:aws:iam::<account>:oidc-provider/token.actions.githubusercontent.com`.
   For your own copy of this repository, set `repository` to what `gh api repos/OWNER/NAME/actions/oidc/customization/sub` shows after `repo:`. GitHub writes the numbers of the owner and the repository into its tokens, and AWS compares every letter.
4. **Secrets.** The commands ask for the addresses, so they do not stay in your history:

   ```powershell
   aws ssm put-parameter --region ap-southeast-1 --name /niryat/prod/database_url --type SecureString --value (Read-Host "Pooled address")
   ```

   ```powershell
   aws ssm put-parameter --region ap-southeast-1 --name /niryat/prod/migration_database_url --type SecureString --value (Read-Host "Direct address")
   ```

   ```powershell
   $b = New-Object byte[] 48; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); aws ssm put-parameter --region ap-southeast-1 --name /niryat/prod/jwt_secret --type SecureString --value ([Convert]::ToBase64String($b))
   ```

5. **GitHub.** Hand over the results of step 3, and the address for alarms:

   ```powershell
   (tofu output -json github_variables | ConvertFrom-Json).PSObject.Properties | ForEach-Object { gh variable set $_.Name --body $_.Value }
   ```

   ```powershell
   gh secret set ALARM_EMAIL
   ```

   Then create the environments `plan` and `production` (Settings, Environments), and allow both only for the branch `main` and for tags `v*`. In a public repository, or with a paid plan, also add a reviewer to `production`.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `bedrock` | `offline` needs no model access and costs nothing |
| `LLM_MODEL` | `global.anthropic.claude-haiku-5-5` | another profile of Claude 4.7 or newer on Bedrock. `global` may calculate in any region, `in` only in India (from Mumbai) |
| `SNAP_START` | `false` | `true` makes the first start fast, for about 7 dollars per month |

### Every release

```powershell
gh workflow run cloud-release.yml
```

This builds everything, tries it in the emulator and shows a plan in the summary of the run. It changes nothing in AWS except new images in the registry. Read the plan. Then:

```powershell
gh workflow run cloud-release.yml -f go=true
```

The second run changes the database (only additions, because the old version is still running), then the functions, then the web app. At the end it opens the app from outside. If that fails, it goes back to the version before by itself.

After the first release, AWS sends a mail to the address for alarms. Confirm it, or you will never hear an alarm.

### Go back, change a secret, remove everything

- **Go back** to an older version: `gh workflow run cloud-release.yml --ref v1.0.0 -f go=true`. The structure of the database stays the newer one, because changes only add things.
- **Change a secret**: put the new value into the Parameter Store with `--overwrite`, then start a release. Running functions keep the old value.
- **Remove everything**: `tofu destroy` in `infra/aws`, then delete the database at its provider, the images in the registry and the parameters. The bucket for the state protects itself; remove `prevent_destroy` in the bootstrap if you really want to delete it.

### When something breaks

| Alarm | Look here first |
|---|---|
| `api-errors` | log group `/aws/lambda/niryat-prod-api`, filter `{ $.level = "error" }` |
| `api-throttled` | `max_concurrency`, or the limit of the account (new accounts have 10): Service Quotas, Lambda, concurrent executions |
| `engine-errors` | log group `/aws/lambda/niryat-prod-engine` |
| `lost-work` | the messages in `niryat-prod-dead`. One with a `job_id` is a plan that the function could not work on, for example because the database was away. After the repair, "Start DLQ redrive" to the queue `niryat-prod-jobs` sends it again. The others come from the daily run. Delete them: the next night does the same work |
| `failed-plans` | log group `/aws/lambda/niryat-prod-tasks`. The event `job_failed` tells why. `job_given_up` means that the function itself was stopped, so look for "Task timed out" or for the memory before it. The user sees that the plan failed and can order it again |
| `failed-answers` | log group `/aws/lambda/niryat-prod-api`. The event `writer_failed` tells why Bedrock refused: access to the model, a permission, or a limit. With `answer_replaced`, a text of the model did not pass the checks |
| `model-cost` | the cost report in the back office, or the table `usage_events`. Until midnight UTC, templates answer |

## Databricks

[lakehouse/labs/README.md](../lakehouse/labs/README.md) leads you through the Free Edition step by step, from your own computer. For a team, GitHub releases it:

1. Create a service principal for staging and one for production in your workspace.
2. Let each one trust exactly one GitHub environment ([workload identity federation](https://docs.databricks.com/aws/en/dev-tools/auth/provider-github)). The subject has the numbers of the owner and the repository in it, for example `repo:JosephkPaul@50631217/niryatpath@1505533631:environment:staging`.
3. In GitHub, set `DATABRICKS_HOST` as a variable of the repository, and `DATABRICKS_CLIENT_ID` as a variable of each environment (`staging`, `production`).
4. `gh workflow run lakehouse-release.yml` releases to staging and runs the whole job once. With `-f production=true` it continues to production.

The job writes the gold tables as files. `gh workflow run marts-from-lakehouse.yml` opens a pull request with them. For that, allow "GitHub Actions to create and approve pull requests" (Settings, Actions, General).
GitHub does not start checks for a pull request of a workflow by itself: press "Approve workflows to run" in it.
