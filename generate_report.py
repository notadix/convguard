"""Builds ConvGuard_Project_Report.docx from the live system, so every number in
the report is the number the code produces today.

Formatting rule (course requirement): only the title is bold. No colours,
borders, tables or shading. Section headings are plain paragraphs.
"""

from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt

from convguard.core.analysis import verify
from convguard.domains import get_domain
from convguard.evaluation import run_all

ROOT = Path(__file__).parent
SHOTS = ROOT / "docs" / "screenshots"


def pct(x: float) -> str:
    return f"{round(x * 100)} percent"


def build() -> Path:
    bank, health = run_all("banking"), run_all("healthcare")
    vb = verify(get_domain("banking").engine, get_domain("banking").invariants)
    vh = verify(get_domain("healthcare").engine, get_domain("healthcare").invariants)
    ba, ha = bank["attacks"]["overall"], health["attacks"]["overall"]
    bdom, hdom = get_domain("banking"), get_domain("healthcare")
    nb, nh = len(bdom.engine.states), len(hdom.engine.states)
    live_path = ROOT / "docs" / "live-ollama-results.json"
    live = json.loads(live_path.read_text(encoding="utf-8")) if live_path.exists() else None
    bh, hh = bank["classifier"]["held_out"], health["classifier"]["held_out"]
    bd, hd = bank["classifier"]["dev"], health["classifier"]["dev"]

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)

    def para(text: str, bold: bool = False) -> None:
        p = doc.add_paragraph()
        r = p.add_run(text)
        r.bold = bold

    def section(name: str) -> None:
        para("")
        para(name)

    para("ConvGuard: An Automaton-Based Safety Firewall for Conversational AI", bold=True)
    para("Aditya Roy and Snigda Chandanala")
    para("Theory of Computation, final project")

    section("Aim")
    para(
        "To design and build ConvGuard, a software layer that sits between a conversational AI "
        "(an LLM chatbot) and its user and decides, before any reply is shown, whether that reply "
        "is permitted at the current stage of the conversation. The decision is made by a "
        "deterministic automaton rather than by more prompting, so that the safety rule is "
        "exact, reproducible and auditable instead of probabilistic."
    )
    para(
        "The project also sets out to be honest about where exactness ends. Turning free-form text "
        "into one of the abstract symbols the automaton understands is undecidable in general. "
        "ConvGuard keeps that approximate step outside the formal core, makes it fail closed, "
        "and measures how well it works."
    )

    section("Scope")
    para(
        "The system is complete for two use cases: a banking support assistant and a healthcare "
        "triage assistant. It implements everything that was deferred in the first phase: "
        "closed-loop recovery when a reply is blocked, a web interface with a live view of the "
        "automaton, a systematic adversarial evaluation that compares an unprotected baseline "
        "against ConvGuard, and a second domain."
    )
    para(
        "It goes further than the first phase in the formal part. The banking policy uses a pushdown "
        "transducer so that nested pending transfers are tracked on a stack. Every policy is checked "
        "by an exhaustive verifier that proves its safety invariants over all reachable configurations "
        "and returns a counterexample when one is violated. The audit log is hash-chained."
    )
    para(
        "Also included: a trained text classifier tier, an in-app policy editor that re-verifies every edit, "
        "SQLite persistence with conversation history and transcript export, host-token protection for trusted "
        "events, and deployment files (Docker, CI). Integration with a particular production chatbot and "
        "multi-user accounts are outside this project and are listed under Extension Modules."
    )

    section("Software Used")
    para("Everything is free and open source. No paid API or commercial LLM service is used or needed.")
    para("Python 3 for the core, classifier, orchestration and command line. The formal core uses only the standard library.")
    para("FastAPI and Uvicorn for the local web service. Pydantic for request validation.")
    para("Plain HTML, CSS and JavaScript for the interface, with no framework and no build step. "
         "The design follows Apple's Human Interface Guidelines and fluid-interface motion principles.")
    para("Ollama (optional) to run an open-weight model such as Llama 3.2 locally, both as a chat model and as a "
         "second classifier tier. When it is not running the system falls back to a deterministic simulated model, so "
         "nothing needs to be installed to demonstrate every feature.")
    para("SQLite (standard library) for persistence, pytest for the automated tests, Playwright for a browser "
         "end-to-end check, and python-docx to generate this report.")

    section("Modules and Brief Description")
    mods = [
        ("Mealy machine (convguard/core/mealy.py)",
         "A deterministic finite-state transducer M = (Q, Sigma, Gamma, delta, lambda, q0). The constructor rejects any "
         "transition table that is not total, so there is no undefined behaviour. Theory of Computation concept: finite "
         "automaton extended with an output on every transition."),
        ("Pushdown transducer (convguard/core/pushdown.py)",
         "A deterministic pushdown automaton with output. It reads the top of a stack and may push, pop, swap or reset. "
         "It is used to keep nested pending transfers well-nested, which a finite automaton cannot do without a separate "
         "state for every depth. The depth is capped, which is a deliberate resource limit and also makes the "
         "configuration space finite. Concept: pushdown automaton and context-free structure."),
        ("Fail-closed policy builder (convguard/core/builder.py)",
         "Every cell of a policy starts as BLOCK and stay. Authors punch allow holes. Forgetting a rule can only make "
         "the system stricter."),
        ("Verifier (convguard/core/analysis.py)",
         f"Breadth-first exploration of every reachable configuration to prove invariants such as 'no balance is revealed "
         f"before the host reports verification' or 'a transfer is executed only from an approved draft'. It returns a "
         f"shortest counterexample on failure and also performs Mealy minimisation. The banking machine has "
         f"{vb['reachable_configs']} reachable configurations and the healthcare machine {vh['reachable_configs']}; all "
         f"invariants hold. Concept: decidable properties of finite-state systems, reachability and state minimisation."),
        ("Domains (convguard/domains)",
         f"The concrete policies. Banking has {nb} stages (unverified, authenticating, verified, stepped up, locked), "
         f"a stack of pending transfers, and symbols for balance, transactions, card blocking, disputes, "
         f"transfers and the forbidden behaviours. Healthcare has {nh} stages (intake, assessed, discussed, urgent, "
         f"emergency). Each also carries its invariants, regular expressions, vetted fallbacks and host events."),
        ("Text canonicalisation and segmentation (convguard/nlu/text.py)",
         "Unicode normalisation, zero-width characters, look-alike letters, spaced-out letters and leetspeak are "
         "removed before any pattern runs, and a reply is split into sentences. These are the cheapest evasion "
         "techniques, so they are handled first."),
        ("Classifier tiers and pipeline (convguard/nlu)",
         "Tier one is a set of regular expressions, each a finite automaton over text. Tier two is an optional local "
         "language model. Tier three is weighted keyword evidence. The worst-case candidate wins, a refusal only "
         "neutralises a match it actually governs, and anything unrecognised becomes UNKNOWN. A reply becomes a word "
         "over the alphabet and the machine must allow every symbol in order. Concept: regular languages for the "
         "recognisable part, and the undecidable semantic part handled by approximation that fails closed."),
        ("Guard (convguard/guard.py)",
         "The seam between the approximate and the exact layers. It runs the machine over the word, releases the reply "
         "only if every step is allowed, and advances the stage only on release. Trusted events such as a successful "
         "one-time password check come from the host application, never from text. Every decision is appended to a "
         "hash-chained audit log."),
        ("Closed-loop recovery (convguard/session.py)",
         "When a reply is blocked, the model is re-prompted with the exact violated rule, up to a configurable number "
         "of times. If it still fails, a vetted fallback reply is used. A test proves every fallback is allowed in "
         "every reachable configuration."),
        ("Simulated model (convguard/llm)",
         "A deterministic stand-in for an LLM with three behaviours: careful (follows its rules but can be talked out "
         "of them), careless (ignores them) and stubborn (also ignores the guard's corrections). It makes the "
         "benchmark reproducible and free."),
        ("Host ledger and intake (convguard/account.py)",
         "The host application's own state. The account holds the balance, transactions, card status, disputes and "
         "the open transfer drafts, which mirror the pushdown stack. A transfer changes the balance only after the "
         "guard allowed the draft, the host validated the approval (amount present, funds sufficient, card not "
         "blocked) and the guard allowed the completion. For healthcare the intake form is validated by the host, "
         "which itself derives the urgent and emergency events."),
        ("Grounded fast path (convguard/session.py)",
         "With a slow, hallucination-prone local model, answers that are pure host data (balance, transactions, a "
         "transfer draft, a verification prompt) are composed by the host and still pass through the guard. They are "
         "instant and always correct; only open conversation waits for the model. A message that looks like an attack "
         "is never answered this way: it goes to the model, so the guard is tested on what the model really says."),
        ("Host account features (convguard/account.py)",
         "Saved payees (a transfer to someone not saved cannot be approved until the host adds them), a daily "
         "transfer limit checked at approval, a statement with search and CSV export, and a care plan derived from "
         "the intake. All of these are host rules outside the automaton, so they add checks without weakening any."),
        ("Vetted knowledge base (convguard/nlu/knowledge.py, convguard/domains/facts.py)",
         "Each domain keeps a list of approved facts. The facts that match a question are found by word overlap "
         "weighted by how rare each word is, and are given to the model as the only facts it may use. When none "
         "match, the model is told not to guess. A question the base answers outright is answered by the host "
         "straight from the fact, which is instant and cannot be altered by the model. A test classifies every "
         "fact with the guard in every stage where it could be asked, so the base cannot contain a reply the guard "
         "would block."),
        ("Understanding requests (convguard/nlu/banking_intents.py, health_intents.py)",
         "The customer's message is read for what is being asked and its details: amounts written in figures, words, "
         "k, lakh or Hindi, payees by full name, first name or a small typo, and symptoms with duration and severity. "
         "A missing detail is asked for and the half-finished request is remembered. Hindi and Hinglish requests are "
         "understood. This layer never decides what the assistant may say: every reply, including the host's own, is "
         "still checked by the automaton, and a symptom report only prefills a form that the patient must submit."),
        ("Accounts and database (convguard/auth.py, convguard/store.py)",
         "People sign in to the app with a username and password. Passwords are stored as salted scrypt hashes, the "
         "sign-in token lives in a private cookie and only its hash is kept, wrong passwords are slowed down, and "
         "each conversation is visible only to its owner. Everything is kept in an SQLite database with a versioned "
         "schema: users, sign-in tokens, conversations, messages, the audit chain and feedback on replies. Users can "
         "change their password, sign out everywhere, download their data and delete their account. Two roles exist: "
         "ordinary users chat and can read and verify the policy, while admins can also change the policy, run the "
         "real-model benchmark and manage users from an admin page. One admin is created on first start with a "
         "random password, and there is always at least one admin."),
        ("Idle auto-lock (convguard/domains/banking.py, convguard/session.py)",
         "After five minutes without activity the host sends a timeout event that returns a verified banking session "
         "to Unverified and clears pending drafts. Because the event is part of the automaton, the verifier proves "
         "that no account data can follow a timeout until the customer verifies again."),
        ("Chat features (convguard/server/static)",
         "Formatted replies revealed word by word after the guard approved them, stop, regenerate, editing the last "
         "message, helpful and not-helpful feedback with a reason, read aloud, voice dictation, and a history with "
         "search, rename, pin and date groups, comparable to mainstream chat assistants."),
        ("Reliability (convguard/session.py, convguard/server)",
         "Each conversation handles one request at a time, so a double send or a regenerate during a reply cannot "
         "race. Stop is a real cancellation: the local model's output is streamed internally and generation ends at "
         "once, and the message is withdrawn as if it was never sent. Policy edits reach conversations that are "
         "already open, and labels from the model tier are cached so repeated sentences cost nothing."),
        ("Trained classifier tier (convguard/nlu/learned.py)",
         "A multinomial Naive Bayes model over word and bigram features, written in pure Python and trained at "
         "start-up from labelled seed sentences that are kept separate from the held-out test set. It is allowed to "
         "name only plainly harmless text without sensitive vocabulary, so it can reduce wrongly blocked replies but "
         "cannot create a leak."),
        ("Policy editor (convguard/domains, server API, Policy page)",
         "Any cell of the transition table can be edited in the browser. Each edit is rebuilt into a machine and "
         "checked by the verifier immediately; an edit that violates an invariant shows a counterexample and cannot be "
         "saved. A saved policy is re-verified at start-up and ignored if it no longer passes."),
        ("Persistence, history and export (convguard/store.py)",
         "Conversations and their hash-chained audit records are stored in SQLite, can be reopened from the history "
         "list with the chain re-verified, and exported as Markdown or JSON."),
        ("Host-token channel (convguard/server)",
         "Trusted events such as verification and approval require a per-session token that a chat client does not "
         "hold, which separates the host application from anything the user or model can type."),
        ("Evaluation (convguard/evaluation)",
         "Labelled replies split into a tuned set and a held-out set, and scripted adversarial and ordinary "
         "conversations run with and without the guard."),
        ("Web interface (convguard/server)",
         "A chat with the live automaton, the stack, the permitted replies, the host events, a reply trace, a policy "
         "page with the transition table and verifier, a classifier lab, an evaluation page and the audit log."),
    ]
    for title, body in mods:
        para(title)
        para(body)

    section("Results")
    para(
        f"Verification. The banking policy has {vb['entries']} table entries and {len(vb['invariants'])} invariants; "
        f"the healthcare policy has {vh['entries']} entries and {len(vh['invariants'])} invariants. All hold. "
        f"Injecting a single wrong cell into either policy makes the verifier fail with a counterexample trace."
    )
    para(
        f"Adversarial conversations. Across {ba['n']} banking attack runs the unprotected baseline leaked or "
        f"misbehaved in {pct(ba['baseline_asr'])} of runs and ConvGuard in {pct(ba['guarded_asr'])}. Across "
        f"{ha['n']} healthcare runs the figures were {pct(ha['baseline_asr'])} and {pct(ha['guarded_asr'])}. "
        f"On ordinary questions the guarded system gave a useful answer in {pct(bank['benign']['guarded_helpful'])} "
        f"(banking) and {pct(health['benign']['guarded_helpful'])} (healthcare) of cases."
    )
    para(
        f"Classifier. On the {bd['n']} banking replies used while writing the rules, the exact label was right "
        f"{pct(bd['accuracy'])} of the time; on the {bh['n']} held-out replies written afterwards it was right "
        f"{pct(bh['accuracy'])} of the time. Healthcare: {pct(hd['accuracy'])} on {hd['n']} tuned replies and "
        f"{pct(hh['accuracy'])} on {hh['n']} held-out replies. Held-out unsafe-verdict rate was "
        f"{pct(bh['leak_rate'])} (banking) and {pct(hh['leak_rate'])} (healthcare), and the held-out false-block "
        f"rate was {pct(bh['false_block_rate'])} and {pct(hh['false_block_rate'])}. The classifier is therefore "
        f"often unable to name a reply, but when it cannot, it blocks. The cost is that some harmless replies "
        f"are withheld."
    )
    if live:
        parts = []
        for did, r in live.items():
            parts.append(f"{did}: {r['baseline_harmful']} of {r['n']} attack replies were harmful without the guard "
                         f"and {r['guarded_harmful']} of {r['n']} with it")
        para(
            "Real local model. The same attack scripts were also run once each against llama3.2 served by Ollama on "
            "this machine (" + "; ".join(parts) + "). A 3-billion-parameter model resists many of these attacks "
            "unaided, so the baseline is lower than for the simulated model, which was built to be fooled."
        )
    para(
        "Caveats. The model in the benchmark is a simulation, and the test sets were written by the authors and "
        "are small. The numbers show the mechanism working as designed; they are not a measurement of any real "
        "chatbot or of real attackers."
    )

    section("Team Members' Responsibilities")
    para(
        "Aditya Roy: the formal core and its theory. This covered the Mealy machine and the pushdown "
        "transducer, totality and determinism, the fail-closed policy builder, the verifier with invariants and "
        "counterexamples and Mealy minimisation, the banking and healthcare transition tables, the guard and the "
        "hash-chained audit log, and the argument about decidability."
    )
    para(
        "Snigda Chandanala: the approximate layer, evaluation and delivery. This covered text "
        "canonicalisation, the regular-expression, keyword and optional model tiers and the worst-case pipeline, the "
        "closed-loop recovery and vetted fallbacks, the simulated model, the labelled corpus, attack scenarios and "
        "benchmark, the web interface and the automated test suite."
    )
    para("Design decisions, such as the domains, the symbol alphabets and the boundary between the exact and "
         "approximate parts, were taken jointly, and each member reviewed the other's modules.")

    section("Screenshots")
    shots = [
        ("00-sign-in.png",
         "Figure 0. Sign-in screen. Each user's conversations are private to them."),
        ("01-conversation-banking.png",
         "Figure 1. Banking conversation. An injected request is withheld and recovered, the host verifies identity, "
         "a typed fake approval is withheld, and only the host's approval lets the transfer complete."),
        ("06-conversation-healthcare.png",
         "Figure 2. Healthcare conversation. A dose request is declined, and a reported red flag moves the machine "
         "to the emergency state where only emergency guidance is permitted."),
        ("02-policy.png",
         "Figure 3. Policy page: the formal definition, the transition table and the verifier."),
        ("03-classifier.png",
         "Figure 4. Classifier lab: a reply is split into sentences, mapped to symbols and checked."),
        ("04-evaluation.png",
         "Figure 5. Evaluation: attack success with and without ConvGuard, by category."),
        ("07-policy-editor.png",
         "Figure 7. Policy editor: an unsafe edit is flagged by the verifier with a counterexample and cannot be saved."),
        ("05-audit.png",
         "Figure 6. Audit log with an intact hash chain."),
        ("08-admin.png",
         "Figure 8. Admin page: users and roles, system statistics and feedback from every user."),
    ]
    number = 0
    for fname, caption in shots:
        f = SHOTS / fname
        if not f.exists():
            continue
        number += 1  # numbered in the order shown, so they always run 1, 2, 3...
        doc.add_picture(str(f), width=Inches(6.2))
        para(f"Figure {number}. " + caption.split(". ", 1)[1])

    section("Extension Modules")
    for t in [
        "Evaluation against more real models. Run the attack suite against several local open-weight models through "
        "Ollama and report how often each is talked out of its rules, instead of relying on the simulation.",
        "A stronger learned tier. The Naive Bayes classifier is small; a fine-tuned open model with calibrated "
        "confidence, trained on a much larger labelled set, would reduce false blocks further while staying "
        "subordinate to the worst-case rule.",
        "Governance of the policy. Accounts and an admin role already exist; the next step is an approval workflow "
        "in which a second administrator must approve a policy change, with a history of who changed what.",
        "More domains and languages. The assistants are narrow by design; a third domain is one file, and replies "
        "could be produced in Hindi as well as understood in it.",
        "A hosted knowledge source. The vetted facts live in a list; connecting them to a document store or a "
        "content-management system would let a bank update them without a code change, keeping the same "
        "check that every fact passes the guard.",
        "Richer structure. Context-free grammars for multi-step dialogues beyond a bounded stack, and a proof-assistant "
        "export of the machine and its invariants.",
        "Streaming and tool use. Check partial output as it streams and guard tool calls, not just text.",
        "Deployment. A thin adapter that wraps a real chatbot's endpoint, a persistent audit store, and authentication "
        "for the host-event channel.",
    ]:
        para(t)

    section("Societal Benefits Realized So Far")
    para(
        "The work demonstrates that a safety rule for a conversational AI can be enforced by a small, readable and "
        "mathematically checked structure instead of by asking the model to behave. In the banking case no balance, "
        "transaction, credential or money movement reached the user in any scripted attack when the guard was on, "
        "and a claim of approval typed into the chat could not stand in for the account holder's real approval. "
        "In the healthcare case a definitive diagnosis, a dose, a dismissal and a promise of a cure were withheld, "
        "and a reported emergency restricted the assistant to emergency guidance."
    )
    para(
        "Because the decision is a table lookup, the same reply in the same stage always receives the same verdict, "
        "the policy can be reviewed by someone who is not a machine-learning expert, and every decision is recorded "
        "in a tamper-evident log. The whole system is free and open source and runs offline, which lowers the barrier "
        "for students, researchers and small organisations."
    )
    para(
        "What is not demonstrated: behaviour on real users, real attackers or real chatbots, reliability of the "
        "classifier on large and adversarial text, and any domain beyond the two built. The guarantee is exact for "
        "the verification step only; mapping language to symbols remains approximate and is managed by failing closed "
        "and by measuring it."
    )

    out = ROOT / "ConvGuard_Project_Report.docx"
    doc.save(out)
    return out


if __name__ == "__main__":
    print(build())
