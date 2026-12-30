# The live version

Ten people upload PDFs with trade rules and laws, ask questions about them, and see the cited page beside the answer. The
duty, origin and landed cost tools are there too. Everything runs on free plans, and no provider gets a payment card.

| Part | Where | Sleeps? |
|---|---|---|
| Pages, sign-in, PDF chat (`edge/`, `web/`) | Cloudflare Worker, Workers AI | no |
| Accounts, passages, answers, PDFs | Neon: PostgreSQL and object storage, Singapore | wakes in under a second |
| Duties and assistant (Python, `services/api`) | Render | after 15 quiet minutes, then about 1.5 minutes to start |
| Origin and landed cost (Java, `services/rules-engine`) | Render | the same, about 1 minute |

Why it is built like this: [decision 18](adr/0018-live-on-free-plans.md).

## Limits

| What | Set to | Then |
|---|---|---|
| Questions with a written answer | 20 a day for each person, about 100 a day for all together | the app shows the passages without a written answer, until 05:30 Indian time |
| One PDF | 50 MB and 1,500 pages | the app refuses it |
| PDFs of one person | 40 files, 400 MB and 13,000 passages, which are about 4,000 pages | the app refuses new ones |
| New pages | 1,000 of the 10,000 units a day | reading goes on the next day |
| Text in the database | 0.9 of 1 GB | the app refuses new PDFs |
| Opened PDFs | 4 of 5 GB a month, about 1,300 times. Only the parts that are shown are loaded | the app shows the passage, but not the page |
| People | 12 | remove somebody first |
| Codes by email | 5 in a quarter of an hour and 20 a day for one address | wait |
| GitHub Actions | no limit in this public repository. 2,000 minutes a month for private ones, and a nightly backup takes 1 | backups wait until the next month |

The operator sees what is used and what is left on the page "Free services", see [step 6](#6-the-page-free-services).

## Once: accounts and keys

Do these steps yourself, because they need your passwords. If a page asks for a payment card, stop: nothing here needs one.
Enter every value with the command beside it. The command asks for the value, so it does not stay in your history. The account ID and
the addresses are no keys, but they are saved as secrets too: GitHub hides only secrets in its logs, and anybody can read the logs of
a public repository.

**The short way.** `live-setup.cmd` first signs you in to GitHub. Then it asks for the values one after the other, checks them,
makes our own keys and the role of the Worker, and saves everything at GitHub. Started again after an interruption,
it leaves out what is saved. For Render it copies each value for you. The steps below say what it does, and where the pages are:

```powershell
.\live-setup.cmd <account ID of Cloudflare>
```

### 1. Cloudflare

1. Create an account at [dash.cloudflare.com](https://dash.cloudflare.com/sign-up). Open "Workers & Pages" once and choose your
   name for `workers.dev`. The address of the app is then `https://niryatpath.<your name>.workers.dev`.
2. Create an API token with the template "Edit Cloudflare Workers", for this account only.
3. Create a second token on the page "Workers AI", "Use REST API", "Create a Workers AI API Token".

```powershell
gh secret set CLOUDFLARE_ACCOUNT_ID
```

```powershell
gh secret set LIVE_ADDRESS
```

```powershell
gh secret set CLOUDFLARE_API_TOKEN
```

```powershell
gh secret set CLOUDFLARE_AI_TOKEN
```

### 2. Our own keys

Four long random values. The first command shows one: run it four times, and keep the values in your password manager. The
third is `BACKUP_PASSWORD` for the [nightly backup](#back-up-and-bring-back), and the fourth is the password of the database role
in step 3.

```powershell
$b = New-Object byte[] 36; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b) -replace '[+/=]', 'x'
```

```powershell
gh secret set JWT_SECRET
```

```powershell
gh secret set EDGE_KEY
```

### 3. Neon

1. Create an account at [neon.com](https://neon.com), and a project with PostgreSQL 17 in "AWS Asia Pacific (Singapore)".
2. Open the SQL Editor and create the role of the Worker, with the fourth random value. This role sees only the rows of the
   person who is signed in:

   ```sql
   CREATE ROLE niryat_edge LOGIN PASSWORD '...';
   ```

3. "Connect" shows two addresses. The direct one, for the owner of the database, is `DATABASE_URL_DIRECT`. For
   `DATABASE_URL_EDGE`, take the pooled one (with `-pooler`), and put `niryat_edge` and its password in place of the owner.
4. Create the private bucket `niryatpath` under "Object storage". Create a credential with `storage:read` and `storage:write`
   under "Settings", "Credentials". It shows the endpoint, the key and the secret, the last one only once.

```powershell
gh secret set DATABASE_URL_DIRECT
```

```powershell
gh secret set DATABASE_URL_EDGE
```

```powershell
gh secret set STORAGE_ENDPOINT
```

```powershell
gh secret set STORAGE_KEY_ID
```

```powershell
gh secret set STORAGE_SECRET
```

### 4. An email address that sends the codes

Create a new Gmail address for the app. Do not use your own: whoever has this password can send in your name. Switch on
2-step verification, and create an [app password](https://myaccount.google.com/apppasswords).

```powershell
gh secret set MAIL_USER
```

```powershell
gh secret set MAIL_PASSWORD
```

### 5. Render

1. Create an account at [render.com](https://render.com) and connect this GitHub repository.
2. "New", "Blueprint" reads `render.yaml` and asks for the secrets. `ENGINE_EDGE_KEY` and `NIRYAT_EDGE_KEY` are both the value of
   `EDGE_KEY`. `NIRYAT_JWT_SECRET` is the value of `JWT_SECRET`, so that one sign-in is enough. `NIRYAT_DATABASE_URL` is the pooled
   address of the owner. `NIRYAT_CLOUDFLARE_AI_URL` is `https://api.cloudflare.com/client/v4/accounts/<account id>/ai/run`, and
   `NIRYAT_CLOUDFLARE_TOKEN` the second token of step 1.
3. Note the addresses of both services, and their deploy hooks ("Settings"), with a space between the two hooks.

```powershell
gh variable set API_URL
```

```powershell
gh variable set ENGINE_URL
```

```powershell
gh secret set RENDER_DEPLOY_HOOKS
```

### 6. The page "Free services"

Only the operator sees it, in the menu and under "Account". It works without any key: then it shows what the app counts itself.
Three more keys let it read the numbers of the services. **Each of them can only read**, and each can be left out. The command
opens the right pages of Cloudflare and GitHub with only this right chosen, asks for the keys one after the other, shows the number that it
could read, and saves them at GitHub. They work after the next release:

```powershell
.\live-setup.cmd <account ID of Cloudflare> usage
```

| Service | What the page reads | The only right of the key |
|---|---|---|
| Cloudflare | AI units and requests of today | "Account", "Account Analytics", "Read", for this account |
| GitHub | minutes and storage of the month | "Account permissions", "Plan", "Read-only", without a repository. It ends after a year |
| Neon | computing hours and traffic of the month | see below |

**Neon has no key that can only read.** Even a key for a single project may change its database. But a key can never do more than the
person who made it. So a second person, who may only look at the project, makes it:

1. In Neon, open "People" of your organization, "Invite member". Take the Gmail address of the app and the role "Collaborator".
2. Open a private window, sign in to Neon with that address, and accept the invitation.
3. In your own window, open the project, "Settings", "Project permissions", "Grant permission": this person, "Viewer".
4. In the private window, open the profile menu, "Settings", "API keys", and create one with the name `usage`.

If Neon does not offer "Viewer", leave this key out. The page then shows only the size of the database and the PDFs.

These numbers nobody can read from outside, so the page has a link and no guess:

- **Render**: 750 running hours, 5 GB of traffic and 500 minutes for builds a month. Its interface has no numbers for them, and keeps
  measurements for 7 days only. Render sends an email before a limit is reached.
- **Gmail**: about 500 emails a day. The app counts its own.
- **Databricks**: the daily limit of the free edition is not published, and the free account has no interface for it.

The limits stand in `FREE` in [services.ts](../edge/src/services.ts), checked on 29 December 2026. GitHub gives 12 dollars of computing time
a month, and a minute on Linux costs 0.006 dollars of it, so that is 2,000 minutes. Work in public repositories is free, so the page leaves
it out. One look at the page costs one request to each service, two to GitHub, and no AI units.

## Every release

```powershell
gh workflow run live-release.yml
```

It runs the tests, prepares the database, releases the Worker, opens the pages, tells Render to build the tools, and looks at everything
from outside. If the pages do not work, it goes back to the Worker before. Render needs some minutes more for its builds.

After the first release:

`.\live-setup.cmd <account ID of Cloudflare> after` does steps 1 and 2.

1. **You.** Create your own account in the SQL Editor of Neon. You invite the others on the page "People":

   ```sql
   INSERT INTO users (id, email, name, password_hash, locale, is_active, is_staff, created_at)
   VALUES (gen_random_uuid(), 'you@example.com', 'Your name', '!', 'en', true, true, now());
   ```

2. **The agreement, the EU laws and our guides** (`data/knowledge`). Load them from this computer, because the documents are only
   here. It costs about 240 of the 10,000 units of a day. Run it again when the texts or the guides change. It reads what `tradecore library build` made last:

   ```powershell
   $env:NIRYAT_DATABASE_URL = Read-Host "Direct address"
   $env:NIRYAT_CLOUDFLARE_AI_URL = "https://api.cloudflare.com/client/v4/accounts/$(Read-Host "Account ID of Cloudflare")/ai/run"
   $env:NIRYAT_CLOUDFLARE_TOKEN = Read-Host "Workers AI token"
   uv run --package niryat-api --extra postgres niryat load-official
   ```

3. **Look at it yourself.** Sign in, upload a PDF, ask, and open a cited page. Then open "Duty and origin tools" and wait until
   they are awake.
4. **Start the nightly backup**, see [below](#back-up-and-bring-back). Only then invite the first person.

## Read chats to improve the answers

The app tells each person once that we may read their chats, see [the privacy page](../web/src/files/privacy.tsx). It is on until they
switch it off. Only read this view, in the SQL Editor of Neon. It holds the chats after the notice that used no PDF of the person,
without names:

```sql
SELECT * FROM readable_chats ORDER BY conversation_id, created_at;
```

Never read `file_answers`, `files` or `file_passages` directly. When the privacy text changes in its meaning, change `PRIVACY_VERSION`
in `web/src/files/contract.ts`, and show people the notice again.

## Go back

If the pages do not work after a release, the workflow puts the Worker of the release before online again. A mistake that people see later
needs a person:

| What is wrong | How to go back |
| --- | --- |
| The pages, sign-in, files or answers | `npx wrangler rollback` in `edge/`. It asks which version. The pages belong to the Worker, so both go back together |
| Duty, origin or cost | At Render, open the service, "Events", and "Rollback" next to the last good deploy. The free plan keeps [the last two](https://render.com/docs/rollbacks) |
| Data were deleted or changed by mistake | "Restore" in the console of Neon, up to six hours back. After that, the nightly copy, see below |

The database never goes back with the programs. So a change of it only adds: a new column can be empty, and a column goes only one release after
the last program that reads it. Then the version before still works with the new database.

Then find the mistake, write a test that fails because of it, repair it, and release again. Going back is for the people who are waiting.

## Back up and bring back

A small private repository makes an encrypted copy every night, and GitHub keeps it for 14 days. It holds accounts, business details,
conversations and documents. It does not hold the PDFs and their text: people have to keep their originals, and the app says
so. Neon itself can go back six hours ("Restore" in its console).

Every Sunday the workflow also brings the copy into an empty database on GitHub's machine, with the same commands as below. A
failed run means that the way back is broken.

The copy is not made here, because anybody can download the files that a workflow of a public repository keeps. This creates the
private repository and brings [the workflow](../infra/live/nightly-backup.yml) there:

```powershell
gh repo create niryatpath-backup --private
```

```powershell
gh api -X PUT "repos/{owner}/niryatpath-backup/contents/.github/workflows/backup.yml" -f message="Back up every night" -f content=([Convert]::ToBase64String([IO.File]::ReadAllBytes("$PWD\infra\live\nightly-backup.yml")))
```

The next command needs Docker. It asks for the direct address of the database and for BACKUP_PASSWORD, makes a first copy on this laptop, and
saves both values in the private repository:

```powershell
.\live-backup.cmd nightly
```

**When GitHub's free minutes are used up**, the nightly copy stops until the next month. Then make one on a laptop:

```powershell
.\live-backup.cmd
```

It asks for the same two values, and writes the same encrypted copy into
`NiryatPath backups` at the top of the drive. Delete that folder when GitHub makes its copies again.

1. Create a new, empty database **in the same project at Neon** ("Databases", "New database"). The role of the Worker,
   `niryat_edge`, exists there already. Never use the database of the running app: this is for a new one. If the whole project is
   gone, create a new one with its bucket and credential, and run `CREATE ROLE niryat_edge LOGIN PASSWORD '...'` first.
2. Download the newest copy and bring it in. The first command asks for BACKUP_PASSWORD:

   ```powershell
   gh run download --repo <your name>/niryatpath-backup --name niryatpath-backup
   ```

   ```bash
   openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in niryatpath.backup -out niryatpath.dump
   docker run --rm -v "$PWD:/copy" -w /copy -e TO="<direct address of the new database>" postgres:17-alpine sh -c \
     'pg_restore -l niryatpath.dump | grep -v "DEFAULT ACL" > /tmp/list && pg_restore --no-owner --exit-on-error -L /tmp/list -d "$TO" niryatpath.dump'
   ```

   "DEFAULT ACL" are rights of Neon's own roles, which only Neon may set. The app does not need them.

3. The text of the PDFs is not in the copy. So tell the app that they have to be added again. The answers keep their quotes:

   ```sql
   UPDATE files SET status = 'reading', created_at = now() WHERE owner_id IS NOT NULL;
   ```

4. Set `DATABASE_URL_DIRECT` and `DATABASE_URL_EDGE` at GitHub and `NIRYAT_DATABASE_URL` at Render to the new database, and start
   a release. It fills the tables that the copy leaves out. Then run `load-official` again, see above.

People add the same PDFs once more: the list shows them as "Not complete". Delete `niryatpath.dump`, because it is not encrypted.

## When something breaks

| You see | Look here first |
|---|---|
| No code or invitation arrives | first the spam folder, then the Worker's log in Cloudflare, `code_not_sent` or `invitation_not_sent`. Gmail stops an app password when the password of the account changes |
| "The free answers for today are used up" | nothing is broken. It goes on at 05:30 Indian time |
| The tools never wake up | the log of the service in Render, and the 750 hours of the month in "Billing" |
| "Free services" says that a key is not accepted | it has run out or was deleted. Make a new one, see step 6 |
| Every page says that something went wrong | Neon: its 100 computing hours or 5 GB of traffic may be used up until the next month |
| `sorting_failed` in the log | the sorting model did not answer. Answers still come, with the order of the search. If it is in the log for every question, Cloudflare may have taken the model away: `node dev/check-models.ts` in `edge/` tells |

**Change a key**: set it again with `gh secret set`, change it in Render if it is there too, and start a release. A new
`JWT_SECRET` signs everybody out. `live-setup.cmd <account ID> new` changes all keys. The app stands still from then until Render has
the new values and a release has run. Then run `live-backup.cmd nightly` with the new password. Older backups still need the older one.

## On a laptop

```powershell
npm --prefix web ci; npm --prefix web run build:live; npm --prefix edge ci; npm --prefix edge run dev
```

Open http://localhost:8787 and sign in as `owner@example.com`. The code is printed in the window. This uses made-up answers.
The top of [edge/dev/start.ts](../edge/dev/start.ts) shows how to use open models, a real PostgreSQL and both tools.
[edge/dev/evaluate.ts](../edge/dev/evaluate.ts) measures the search with real trade documents.
"Measure the live search" (`gh workflow run live-evaluate.yml`) does it with the models and the texts of the live version. It takes
about 3,300 units of the day. With `-f answers=true` it lets the writer answer the 46 questions that were kept aside, and counts the right
answers. That takes about 3,000.

### All three parts

This builds and starts both programs, each with a tenth of a processor and 512 MB as at Render, and a PostgreSQL. Then a browser
tries everything:

```powershell
docker compose -f infra/live/compose.yaml up --build --detach --wait --wait-timeout 300
```

```powershell
$env:DATABASE_URL = "postgresql://postgres:local@127.0.0.1:55432/postgres"; $env:API_URL = "http://127.0.0.1:18000"; $env:ENGINE_URL = "http://127.0.0.1:18081"; npm --prefix web run e2e:live
```

`docker compose -f infra/live/compose.yaml down --volumes` stops it and deletes its data.
