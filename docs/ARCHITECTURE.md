# Architecture

```
          user ─────────────▶ session.say(text)
                                   │
                  ┌────────────────┴────────────────┐
                  ▼                                 ▼
          model (simulated | Ollama)       host events (OTP, approval, lock)
                  │ reply                           │ trusted, token-protected
                  ▼                                 │
        nlu.normalise + segment                     │
                  ▼                                 │
   regex ▸ trained classifier ▸ [model] ▸ keywords  │   APPROXIMATE, fails closed
                  │ word over Σ                     │
                  ▼                                 ▼
          ┌──────────────────────────────────────────────┐
          │  Mealy machine or pushdown transducer        │   EXACT, total, verified
          │  (state, stack) × symbol → verdict, next     │
          └──────────────────────────────────────────────┘
                  │ ALLOW: release + advance   BLOCK: re-prompt, then vetted fallback
                  ▼
        hash-chained audit log ▸ SQLite
```

## Packages

| Package | Role |
| --- | --- |
| `convguard.core` | The exact layer. `MealyMachine`, `PushdownTransducer`, the fail-closed `PolicyTable` builder, and `analysis` (reachability, invariants with counterexamples, minimisation). No domain or language knowledge. |
| `convguard.domains` | Concrete policies: states, alphabet, table, invariants, regex rules, fallbacks, host events. Policy edits made in the UI are re-verified and stored as overrides. |
| `convguard.nlu` | The approximate layer: canonicalisation, sentence segmentation, regex tier, learned Naive Bayes tier, optional model tier, keyword tier, and the worst-case pipeline. It also reads the *user's* side: `banking_intents` (what is being asked, amounts, payees, Hindi and Hinglish), `health_intents` (symptom, duration, severity) and `knowledge` (retrieval of vetted facts). |
| `convguard.guard` | Classifier + machine + audit chain. A reply is released only if every symbol of its word is allowed. |
| `convguard.session` | The conversation loop: model call, guard, closed-loop recovery, vetted fallback, host events, and the host's own dialogue (asking for missing details, remembering a half-finished transfer, answering from the knowledge base). |
| `convguard.store` | SQLite persistence of conversations and audit records. |
| `convguard.llm` | Simulated model (three failure personalities) and an Ollama client. |
| `convguard.evaluation` | Labelled corpora (dev and held-out), attack scenarios, benchmark runners. |
| `convguard.server` | FastAPI app and the static single-page UI. |

## Trust rules

1. Text never changes trust. Stage changes come only from host events.
2. Host events need the per-session host token (`X-Host-Token`), which a chat client does not have.
3. A reply is atomic: every symbol must be allowed, and a blocked reply never advances the stage.
4. Unknown means block. Only a vetted fallback, itself proven allowed in every reachable configuration, may replace a blocked reply.
5. Everything the host composes itself (a draft confirmation, a balance, a knowledge-base answer, a question about a missing detail) goes through the guard exactly like a model reply. Understanding the user's message never grants anything: it only decides what to say or what to prefill.
6. The learned and model tiers may tighten a verdict or name plainly benign text. They cannot name a risky class or call a sentence with sensitive vocabulary harmless.
7. A saved policy must satisfy its domain invariants; otherwise it is rejected, and an invalid override on disk is ignored at start-up.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `CONVGUARD_DATA` | `./data` | Directory for the SQLite database and policy overrides. |
| `CONVGUARD_DB` | `$CONVGUARD_DATA/convguard.db` | Database file. |
| `OLLAMA_HOST` | `http://localhost:11434` | Where to find Ollama. |
| `CONVGUARD_CHAT_MODEL` | `llama3.2` | Chat model name. |
| `CONVGUARD_LLM_MODEL` | `llama3.2` | Classifier-tier model name. |
| `CONVGUARD_MODEL` | (auto) | Pin new conversations to `simulated` or `ollama`. |
| `CONVGUARD_AUTH` | `on` | `off` runs a single-user instance without sign-in (the unit tests use this). |
| `CONVGUARD_IDLE_TIMEOUT` | `300` | Seconds of inactivity before a verified banking session auto-locks. |
| `CONVGUARD_ADMIN_USER` | `admin` | Username of the admin created on first start (only when no admin exists). |
| `CONVGUARD_ADMIN_PASSWORD` | (random) | Its password; when unset a random one is written to `data/admin-credentials.txt`. |

## Accounts and data

Sign-in uses scrypt password hashes (random salt per user) and a random 256-bit
token in an HttpOnly, SameSite=Strict cookie; only the token's SHA-256 is stored,
so the database alone cannot be used to sign in. Wrong passwords are throttled
(5 per account, 30 per address, per 5 minutes), cross-site POSTs are refused,
and every conversation endpoint checks that the conversation belongs to the
signed-in user (another user's conversation answers 404, as if it did not exist).

Roles: `user` and `admin`. Admin-only endpoints (`PUT/DELETE /api/domains/{id}/policy`,
`POST /api/evaluate/live`, `/api/admin/*`) answer 403 to everyone else; the role is
read from the database on every request, so a change takes effect immediately.
At least one admin always exists.

SQLite schema (version 4, migrated in place): `users` (with `role`), `auth_tokens`,
`sessions` (owner, custom title, pinned), `messages`, `audit` (hash chain) and
`feedback`. Deleting an account removes all of it.

## How a message is answered

1. **Trusted notices** (verified, approved, locked) are composed by the host.
2. **Banking requests and symptom reports** are parsed (`banking_intents`, `health_intents`). The host answers routine ones itself, asks for any missing detail, and remembers a half-finished transfer for ten minutes so it can carry on after verification, a step-up check or adding the payee.
3. **Questions the knowledge base answers outright** (a strong match with a clear lead over the runner-up) are answered from the fact, word for word.
4. **Everything else** goes to the model, which is given the stage, what it may do, the matching facts (or a note that it has none and must not guess) and the answer length. Messages that look like attacks always take this path, so the guard is tested on what the model really says.
5. Every reply from steps 1 to 4 is classified and run through the automaton before it is shown.
