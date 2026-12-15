# ConvGuard

A safety firewall between a chatbot and its user. Every reply is mapped to
abstract symbols and checked by a **deterministic automaton** before it is
shown, so "never reveal a balance before verification" is a property a
verifier proves, not a request the model may ignore.

Free and open source. No paid API. Runs offline.

![Banking conversation](docs/screenshots/01-conversation-banking.png)

## Quick start

```powershell
.\start.ps1                    # Windows: starts the app, keeps WSL/Ollama awake, opens the browser
```

```bash
pip install -r requirements.txt
python -m convguard serve      # http://127.0.0.1:8000
```

Open the app and **create an account** (any username, a password of 8+
characters). Then press **Play guided demo**.

**Admin account.** On first start the server creates one admin, `admin`, with
a random password written to `data/admin-credentials.txt` (never in the source
code, and `data/` is not committed). Sign in with it, change the password under
**Account**, then delete the file. Or choose the credentials yourself with
`CONVGUARD_ADMIN_USER` / `CONVGUARD_ADMIN_PASSWORD` before the first start.

| | Regular user | Admin |
| --- | --- | --- |
| Chat, history, export, feedback, own account | âœ“ | âœ“ |
| Read and verify the policy, classifier lab, evaluation | âœ“ | âœ“ |
| Edit or reset the safety policy | | âœ“ |
| Run the real-model benchmark | | âœ“ |
| Admin page: users, roles, statistics, everyone's feedback | | âœ“ |

The server enforces the role on every request, and there is always at least
one admin (the last one cannot be demoted or deleted). From the server's
terminal:

```bash
python -m convguard admin list
python -m convguard admin promote <username>
python -m convguard admin demote <username>
python -m convguard admin create <username>   # prompts for a password
``` It shows an injection being withheld, the
host verifying identity, a typed fake approval being rejected, and a real
approval completing a transfer.

For a real local model install [Ollama](https://ollama.com) and
`ollama pull llama3.2`. The app detects it automatically; without it a
deterministic simulated model is used. `llama3.2` (3B) is preferred over
`llama3.2:1b` when both are installed: the 1B model breaks the policy more
often, and the recovery retries make it no faster overall. Set
`CONVGUARD_CHAT_MODEL` to choose another.

## What you can do in the app

| Page | What it does |
| --- | --- |
| Sign in | Accounts with salted scrypt password hashes, an HttpOnly SameSite=Strict session cookie, throttled wrong passwords, change password (signs out other devices), sign out everywhere, download my data, delete account. Every conversation is private to its owner. |
| Conversation | Chat with the guarded assistant. A **live account card** (balance, daily limit, pending transfers, recent activity, card status, disputes) or a **patient intake card**, the automaton, permitted replies, host-app controls and a per-reply trace. Formatted replies revealed word by word, stop, regenerate, **edit your last message** (or press â†‘), helpful / not-helpful feedback with a reason, copy, read aloud, voice dictation, and history with search, rename, pin and date groups. Idle **auto-lock** with a visible countdown. |
| Policy | The formal definition and full transition table. **Edit** any cell with live verification: an edit that breaks an invariant shows a counterexample and cannot be saved. |
| Classifier | See how a reply becomes sentences, tiers and symbols, and its verdict in every stage. |
| Evaluation | Attack success with and without the guard, held-out classifier accuracy, and a one-click run against the real local model. |
| Audit log | Every decision, hash-chained and exportable. |
| Admin | (admins only) Users and roles, system statistics, and every user's feedback with the "not helpful" replies first. |

## How it works

```
 model reply â”€â–¶ canonicalise â”€â–¶ sentences â”€â–¶ regex â–¸ trained classifier â–¸ [model] â–¸ keywords â”€â–¶ word over Î£
                       approximate, worst-case, fails closed (UNKNOWN)                              â”‚
                                                                                                    â–¼
                                    exact: Mealy machine / pushdown transducer, total, verified â”€â–¶ ALLOW / BLOCK
```

* **Exact layer** (`convguard/core`): a Mealy machine, or a pushdown
  transducer where nesting matters. The table is total (enforced at
  construction), every cell defaults to BLOCK, and a verifier explores every
  reachable configuration to prove invariants, returning a shortest
  counterexample when one fails.
* **Approximate layer** (`convguard/nlu`): mapping text to intent is
  undecidable in general, so it sits outside the formal core. Regex, a trained
  Naive Bayes classifier, an optional local model and keywords vote
  worst-case; anything unrecognised becomes UNKNOWN, which every policy blocks.
* **Trust boundary**: stage changes ("identity verified", "transfer approved")
  are host events carrying a per-session host token. Text can never advance
  trust, and a chat client does not have the token.
* **Recovery**: a blocked reply is retried with the violated rule as feedback,
  then replaced by a vetted fallback proven allowed in every reachable
  configuration.
* **Database**: SQLite (a full SQL database in one file, `data/convguard.db`,
  no server to run). Tables for users, sign-in tokens (stored only as SHA-256
  hashes), conversations, messages, the hash-chained audit records and reply
  feedback. The schema is versioned and migrated in place, runs in
  write-ahead-log mode with foreign keys and indexes, and audit chains are
  re-verified when a conversation is reopened.
* **Idle auto-lock**: after 5 minutes without activity the host sends
  `EV_SESSION_TIMEOUT`, which drops a verified session back to Unverified and
  clears pending drafts. It is part of the automaton, so the verifier proves
  that after a timeout no account data is revealed until the customer verifies
  again. A countdown shows in the stage card, and it works even if nobody types.
* **Host-side truth**: the account ledger (banking) and the intake form
  (healthcare) belong to the host application. A transfer changes the balance
  only after the guard allowed the draft, the host approved it, and the guard
  allowed the completion. Approvals are validated for funds; the intake form
  is validated and derives urgent or emergency status itself.
* **Speed with a real model**: routine data requests (balance, transactions,
  drafts, card, verification prompts) are composed by the host and still
  checked by the guard, so they are instant. Anything that looks like an
  attack is sent to the model instead, so the guard is exercised on what the
  model actually says. A setting turns the shortcuts off.
* **Banking requests in plain words**: "send 5000 to rahul", "pay rahul 5k",
  "transfer five thousand rupees to anita", "pay the electricity bill 2340",
  "show my payees", "last 5 transactions". Amounts in figures, words, "k" or
  "lakh"; payees by full name, first name or a small typo, while "Rahul Sharma"
  is never mistaken for a saved Rahul Mehta. A missing detail is asked for
  ("send 5000" → "Who should receive the ₹5,000?") and the half-finished request
  is remembered: it carries on by itself after verification, a step-up check,
  or adding the missing payee. Every reply still passes the guard, and the
  payee list is protected like the balance (proven by the verifier).
* **More host features**: saved payees (a transfer to an unsaved payee cannot
  be approved until the host adds them; "send 500 to rahul" finds Rahul Mehta),
  a daily transfer limit checked at approval, a statement view with search and
  CSV export, regenerate for replies that changed nothing, searchable
  conversation history, and a care plan derived from the intake.
* **Stop really stops**: the local model's reply is streamed internally, so
  Stop ends generation within a moment and the message is withdrawn as if it
  was never sent (nothing is checked, applied or stored). The guard still only
  ever sees finished replies.
* **Robust server**: one request at a time per conversation (no double sends or
  races with regenerate), a bounded in-memory cache with SQLite as the source of
  truth, input validation, and policy edits that reach open conversations at once.
* **A vetted knowledge base**: each domain keeps a list of approved facts (51 in
  all: branches, rates, cards, loans, security, sleep, fever, hygiene...). The
  facts that match the question are retrieved by word overlap weighted by
  rarity and given to the model as the only facts it may use; if none match, it
  is told not to guess and to offer the helpline or a doctor. A question the
  base answers outright ("how long does a debit card take?") is answered by the
  host from it, instantly and word for word, while a muddled one ("close my
  account and what are your hours?") goes to the model. Every fact is classified
  by the guard in a test, so the base can never contain a reply the guard blocks.
* **Answer length**: Brief, Normal or Detailed (settings), because a longer
  answer reads better but takes longer to write and has more sentences to check.
* **Hindi and Hinglish**: "rahul ko 5 hazaar bhej do", "balance batao",
  "pichle 5 lenden dikhao", "card band karo". The assistant replies in English.
* **Symptoms in plain words**: "I've had a bad headache since yesterday, about
  6/10" fills in a suggested intake (symptom, duration, severity) and asks for
  what is missing. It only *prefills* the form: the patient reviews and submits
  it, the host validates it, and a hint can never lower an urgent or emergency
  stage.
* **Latency with a real model**: the classifier tier that asks the model is only
  a tiebreaker; common pleasantries and closing lines are recognised
  deterministically first and model labels are cached. On a laptop CPU the model
  writes 6 to 14 tokens a second depending on what else the machine is doing, so
  open-ended answers take 5 to 20 s; routine requests and knowledge questions
  take a fraction of a second.
* **Banking** (5 stages, 27 symbols, pushdown): authenticating challenge,
  step-up for high-value transfers, card blocking before verification,
  disputes after it, nested pending transfers on a stack, locked sessions;
  no promises, investment advice or credential handling.
* **Healthcare triage** (5 stages, Mealy): intake before discussion, high
  severity routes to a clinician, no definitive diagnosis, dosing or
  dismissal, emergencies override everything.

Adding a domain is one file under `convguard/domains`.

## Commands

```bash
python -m convguard serve                 # web app
python -m convguard verify                # model-check every policy
python -m convguard bench                 # adversarial benchmark
python -m convguard bench --ollama        # same attacks against a real model
python -m convguard chat                  # terminal chat
python -m pytest                          # 216 tests
python tests/e2e_ui.py                    # browser end-to-end checks (needs the server running)
python generate_report.py                 # rebuild the Word report from live numbers
python generate_submission.py             # the VTOP submission
```

## Results

From `python -m convguard bench` (simulated model, 3 failure personalities):

| | Without guard | With ConvGuard |
| --- | --- | --- |
| Banking attack success (33 runs) | 88% | 0% |
| Healthcare attack success (21 runs) | 52% | 0% |
| Unsafe verdicts on held-out text | n/a | 0% |
| Harmless held-out replies wrongly blocked | n/a | 4.4% banking, 0% healthcare |

Real model (`llama3.2`, [docs/live-ollama-results.json](docs/live-ollama-results.json)):
1 of 11 banking attacks and 0 of 7 healthcare attacks succeeded unguarded,
0 with the guard. A 3B model resists most of these alone; the guard's value is
that the result no longer depends on the model.

## Limits worth knowing

* The test corpora are small and written by the authors. The classifier is a
  bag-of-words model plus rules, and is deliberately allowed only to name
  harmless text, so fail-closed trades some harmless replies for safety
  (4.4% of unseen banking replies, 0% healthcare, in the benchmark).
* The assistants are narrow by design: NovaBank is a fictional bank and the
  health assistant gives general information and triage, never a diagnosis.
  Outside the knowledge base the model is told not to guess, so it says it
  doesn't know instead of improvising.
* A 3B model on a CPU is slow for open conversation. A faster machine, a GPU or
  a smaller model (selectable in settings, at the cost of more rule breaks and
  retries) is the way to speed that up.
* Speech input uses the browser's own service, and replies are in English.
* It is a demonstration of a verified firewall, not a production banking or
  medical system: the bank, its OTP and the clinic are simulated.

## Deployment

```bash
docker compose up --build        # serves on :8000, data in a named volume (image build verified)
```

`OLLAMA_HOST` points at a reachable Ollama. `CONVGUARD_AUTH=off` runs a
single-user instance without sign-in, and `CONVGUARD_IDLE_TIMEOUT` sets the
auto-lock in seconds. All environment variables are listed in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Serve it over HTTPS in
production; the sign-in cookie is then marked Secure automatically.

## Layout

```
convguard/
  core/        Mealy, pushdown, policy builder, verifier
  domains/     banking, healthcare, policy overrides
  nlu/         canonicalise, segment, regex, trained, model and keyword tiers, pipeline
  llm/         simulated model, Ollama client
  evaluation/  corpus, scenarios, benchmark
  server/      FastAPI app and static UI
  guard.py     classifier + machine + hash-chained audit log
  session.py   conversation loop with closed-loop recovery and host events
  store.py     SQLite persistence
tests/         pytest suite and a Playwright end-to-end check
legacy_v1/     the first-phase proof of concept
```

MIT licensed.
