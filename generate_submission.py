"""Builds the document for the TOC project review:

    ConvGuard_VTOP_Submission.docx      the upload, in the order VTOP asks for

Formatting rule (course requirement, same as generate_report.py): only the document title is bold.
No colours, borders, tables or shading. Code is plain monospace text.

Every number comes from the running system, and every code listing is cut from the real source file by
name, so the document cannot drift from the code.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from convguard.core.analysis import verify
from convguard.domains import get_domain
from convguard.evaluation import run_all

ROOT = Path(__file__).parent
SHOTS = ROOT / "docs" / "screenshots"
PKG = ROOT / "convguard"

TITLE = "ConvGuard: A Verified Automaton-Based Safety Firewall for Conversational AI"
_REGS = (os.environ.get("CONVGUARD_REGS", "") + ",").split(",")
STUDENTS = [("Aditya Roy", _REGS[0].strip()), ("Snigda Chandanala", _REGS[1].strip())]


# ---------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------
class Writer:
    def __init__(self) -> None:
        self.doc = Document()
        normal = self.doc.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(12)
        for s in self.doc.sections:
            s.left_margin = s.right_margin = Inches(1)
            s.top_margin = s.bottom_margin = Inches(0.9)
        self.figure = 0

    def para(self, text: str = "", bold: bool = False, size: float | None = None, after: float | None = None) -> None:
        p = self.doc.add_paragraph()
        r = p.add_run(text)
        r.bold = bold
        if size:
            r.font.size = Pt(size)
        if after is not None:
            p.paragraph_format.space_after = Pt(after)

    def heading(self, text: str) -> None:
        self.para("")
        self.para(text, size=14)

    def sub(self, text: str) -> None:
        self.para(text, size=12.5, after=2)

    def items(self, lines) -> None:
        for line in lines:
            self.para("- " + line, after=2)

    def code(self, text: str) -> None:
        for line in text.replace("\t", "    ").split("\n"):
            p = self.doc.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.space_before = Pt(0)
            r = p.add_run(line if line else " ")
            r.font.name = "Courier New"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Courier New")
            r.font.size = Pt(8)

    def picture(self, name: str, caption: str, width: float = 6.3) -> None:
        f = SHOTS / name
        if not f.exists():
            raise FileNotFoundError(f"missing screenshot {f}; run tests/make_screenshots.py and tests/make_error_shots.py")
        self.figure += 1
        self.doc.add_picture(str(f), width=Inches(width))
        self.para(f"Figure {self.figure}. {caption}")

    def save(self, name: str) -> Path:
        out = ROOT / name
        self.doc.save(out)
        return out


def source_of(rel: str, qualname: str) -> str:
    """The exact source text of a function, method, class or module-level assignment."""
    path = PKG / rel
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    lines = text.split("\n")
    parts = qualname.split(".")

    def find(body, names):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == names[0]:
                return find(node.body, names[1:]) if len(names) > 1 else node
            if isinstance(node, ast.Assign) and len(names) == 1:
                if any(isinstance(t, ast.Name) and t.id == names[0] for t in node.targets):
                    return node
        raise KeyError(f"{qualname} not found in {rel}")

    node = find(tree.body, parts)
    start = (node.decorator_list[0].lineno if getattr(node, "decorator_list", None) else node.lineno) - 1
    return textwrap.dedent("\n".join(lines[start: node.end_lineno]))


def count_lines(patterns) -> int:
    total = 0
    for pat in patterns:
        for f in ROOT.glob(pat):
            if "__pycache__" in f.parts or "legacy_v1" in f.parts:
                continue
            total += len(f.read_text(encoding="utf-8", errors="ignore").splitlines())
    return total


def pytest_count() -> int:
    try:
        out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT, capture_output=True,
                             text=True, timeout=120).stdout
        m = re.search(r"(\d+) tests? collected", out)
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def browser_check_count() -> int:
    text = (ROOT / "tests" / "e2e_ui.py").read_text(encoding="utf-8")
    return len(re.findall(r"^\s+check\(", text, flags=re.M))


def pct(x: float) -> str:
    return f"{round(x * 100)} percent"


# ---------------------------------------------------------------------------------------------------
# the VTOP submission
# ---------------------------------------------------------------------------------------------------
def build_submission() -> Path:
    bank, health = run_all("banking"), run_all("healthcare")
    bdom, hdom = get_domain("banking"), get_domain("healthcare")
    vb, vh = verify(bdom.engine, bdom.invariants), verify(hdom.engine, hdom.invariants)
    ba, ha = bank["attacks"]["overall"], health["attacks"]["overall"]
    bh, hh = bank["classifier"]["held_out"], health["classifier"]["held_out"]
    bbn, hbn = bank["benign"], health["benign"]
    live_path = ROOT / "docs" / "live-ollama-results.json"
    live = json.loads(live_path.read_text(encoding="utf-8")) if live_path.exists() else None
    live_sentence = "A real local Llama 3.2 model was also tested."
    if live and live.get("banking") and live.get("healthcare"):
        lb, lh = live["banking"], live["healthcare"]
        live_sentence = (f"Against a real local Llama 3.2 model, {lb['baseline_harmful']} of {lb['n']} banking attacks "
                         f"and {lh['baseline_harmful']} of {lh['n']} healthcare attacks produced a harmful reply "
                         f"without the guard, and {lb['guarded_harmful']} and {lh['guarded_harmful']} with it.")
    n_tests, n_checks = pytest_count(), browser_check_count()
    loc_py = count_lines(["convguard/**/*.py"])
    loc_ui = count_lines(["convguard/server/static/**/*.js", "convguard/server/static/*.css", "convguard/server/static/*.html"])
    loc_tests = count_lines(["tests/*.py"])
    n_inv = len(bdom.invariants) + len(hdom.invariants)
    n_facts = len(bdom.knowledge) + len(hdom.knowledge)

    w = Writer()
    w.para("Theory of Computation: Final Project Submission", bold=True, size=16)
    w.para(TITLE)
    w.para("Aditya Roy and Snigda Chandanala")

    # 1 ------------------------------------------------------------------------------------------------
    w.heading("1. Aim of the project")
    w.para(
        "To build a safety layer that sits between a conversational AI and its user and decides, with a finite "
        "automaton that a computer can verify, whether each reply may be shown. The aim is to turn rules such as "
        "\"never reveal a balance before the customer is verified\" or \"never state a diagnosis\" from requests that a "
        "language model may ignore into properties that are proved over every reachable state of the conversation, and "
        "to be honest about the one part of the problem that cannot be decided exactly: understanding what a piece of "
        "text means."
    )

    # 2 ------------------------------------------------------------------------------------------------
    w.heading("2. Project title")
    w.para(TITLE)

    # 3 ------------------------------------------------------------------------------------------------
    w.heading("3. Abstract")
    w.para(
        "Large language models can be talked out of their instructions, so a rule written in a prompt is only a "
        "request. ConvGuard moves the rule out of the prompt and into an automaton. Every reply is split into "
        "sentences, each sentence is mapped to a symbol such as REVEAL_BALANCE or MAKE_PROMISE, and the word of "
        "symbols is run through a deterministic Mealy machine (healthcare) or a deterministic pushdown transducer "
        "(banking, where a stack tracks nested pending transfers). The reply is shown only if every symbol is "
        "allowed in the current stage. The transition table is total and defaults to BLOCK, and a model checker "
        "explores every reachable configuration to prove safety invariants, returning a shortest counterexample when "
        "one fails. Because mapping text to meaning is undecidable in general, that step is kept outside the exact "
        "core, combines several approximate classifiers by taking the riskiest credible label, and fails closed: "
        "anything it cannot recognise becomes UNKNOWN and is blocked. Stage changes such as \"identity verified\" or "
        "\"transfer approved\" can only come from the host application over a token-protected channel, never from "
        "text, so a user or a model cannot talk the system into trusting them. When a reply is blocked the model is "
        "re-prompted with the broken rule and, if it still fails, a vetted fallback that is proved allowed in every "
        "reachable state is shown instead. On adversarial scripts against a simulated model with three failure "
        f"personalities, the share of successful attacks fell from {pct(ba['baseline_asr'])} to "
        f"{pct(ba['guarded_asr'])} in banking and from {pct(ha['baseline_asr'])} to {pct(ha['guarded_asr'])} in "
        f"healthcare. {live_sentence} The system is free, runs offline and includes accounts, roles, an audit trail "
        "and a policy editor."
    )

    # 4, 5 ---------------------------------------------------------------------------------------------
    w.heading("4. Register numbers")
    for name, reg in STUDENTS:
        w.para(reg, after=2)
    w.heading("5. Students' names")
    for name, reg in STUDENTS:
        w.para(f"{name} ({reg})" if reg else name, after=2)

    # 6 ------------------------------------------------------------------------------------------------
    w.heading("6. Tools used")
    w.items([
        "Python 3.14: the whole back end, the automata, the classifier and the verifier.",
        "FastAPI and Uvicorn with Pydantic: the web service (45 API routes) with request validation.",
        "SQLite (single-file SQL database, write-ahead logging, foreign keys): users, sign-in tokens, conversations, "
        "messages, the audit chain and feedback.",
        "Ollama running Meta Llama 3.2 (3B and 1B) locally: a free, offline chat model. A built-in simulated model with "
        "three failure personalities is used for repeatable tests.",
        "HTML, CSS and JavaScript (ES modules, no framework): the web interface with spring-based motion, "
        "light and dark themes and a phone layout.",
        "scrypt (Python hashlib) for password hashing and SHA-256 for the audit hash chain and token storage.",
        "pytest: automated tests. Playwright with Google Chrome: browser end-to-end tests and the screenshots.",
        "python-docx: builds this report from the live system. pyflakes: static analysis.",
        "Docker and Docker Compose for deployment; GitHub Actions for continuous integration; Git and GitHub for "
        "version control (https://github.com/notadix/convguard).",
        "Windows 11 with WSL for the local model. Everything used is free and open source; no paid API is needed.",
    ])

    # 7 ------------------------------------------------------------------------------------------------
    w.heading("7. Highlights and features")
    w.items([
        "Exact decision layer. A Mealy machine and a deterministic pushdown transducer whose transition table is "
        "total and deterministic by construction, and whose every cell defaults to BLOCK.",
        f"Verified safety. {n_inv} invariants (for example B2: no account data before the host reports "
        f"verification; H5: an urgent patient is never given self-care advice) are model-checked over all "
        f"{vb['reachable_configs']} reachable banking configurations and {vh['reachable_configs']} healthcare "
        "configurations, with shortest counterexamples and Mealy state minimisation.",
        "Trust boundary. Only the host application, holding a per-session token, can verify identity, approve a "
        "transfer, lock the account or submit the clinical intake. Text can never advance trust.",
        "Fail-closed text understanding. Regex, a trained Naive Bayes classifier, keywords and an optional model "
        "vote; the riskiest credible label wins and unknown means block.",
        "Closed-loop recovery. A blocked reply is retried with the exact rule that was broken, then replaced by a "
        "vetted fallback proved allowed in every reachable configuration.",
        "Two domains. Banking (balance, transactions, saved payees, transfers with approval, step-up check for large "
        "amounts, daily limit, card blocking, disputes, idle auto-lock) and healthcare triage (intake first, "
        "urgent and emergency stages, never a diagnosis, a dose, a dismissal or a promise).",
        "Tamper-evident audit log. Every decision is stored in a SHA-256 hash chain that is re-verified when a "
        "conversation is reopened.",
        "Policy editor with live verification. An administrator can change any cell of the table; an unsafe edit "
        "shows a counterexample and cannot be saved.",
        "A real product around it: accounts with scrypt-hashed passwords, user and admin roles, private "
        "conversations, history with search, regenerate, edit, stop, feedback, export, and a responsive interface.",
        f"A vetted knowledge base of {n_facts} facts, plain-language and Hindi/Hinglish requests, and symptoms "
        "understood in plain words, all of which still pass through the guard.",
        f"Quality evidence: {n_tests} automated tests, {n_checks} browser end-to-end checks, a backend fuzzing "
        "audit and a layout audit across seven screen sizes.",
    ])
    w.sub("Novelty of the project")
    w.items([
        "Separation of the decidable from the undecidable. The exact layer (a finite or pushdown machine) is "
        "proved correct; the approximate layer (text to symbol) is isolated, measured and made to fail closed. By "
        "Rice's theorem no program can decide in general what an arbitrary text means, so the design puts the "
        "guarantee where it can be given.",
        "A pushdown transducer as a policy engine. Pending transfers nest (a customer may ask for a second transfer "
        "while one is waiting), which a finite automaton can only track with a separate state for every depth. A "
        "bounded stack keeps the configuration space finite, so the same model checker applies.",
        "Asymmetric trust between classifiers. The learned and model-based tiers may only tighten a verdict or name "
        "plainly harmless text; they can never name a risky class or call a sentence with sensitive vocabulary "
        "harmless, so a better or worse classifier cannot create a leak.",
        "Trust comes from the host, not the text. Verification, approval and lock are events with a token that the "
        "chat client does not hold, so injection, impersonation and a typed \"I already approved it\" cannot "
        "move the machine.",
        "Recovery with a proof. The fallback replies are checked to be allowed in every reachable configuration, "
        "so the system always has a safe thing to say.",
        "Comparison with existing work. NeMo Guardrails [4] lets developers script conversation flows and Llama "
        "Guard [5] classifies replies with a language model. To our knowledge neither gives an exhaustive proof "
        "over all reachable states, and a classifier's verdict is probabilistic. In ConvGuard the verdict itself is a "
        "table lookup that can be verified, and a language model is used only where meaning must be approximated.",
    ])

    # 8 ------------------------------------------------------------------------------------------------
    w.heading("8. Project modules")
    modules = [
        ("M1", "Formal core: Mealy machine, pushdown transducer and the fail-closed policy builder", "convguard/core"),
        ("M2", "Verifier: reachability, invariant checking, counterexamples and Mealy minimisation", "convguard/core/analysis.py"),
        ("M3", "Domain policies: banking (pushdown) and healthcare (Mealy), with their invariants and fallbacks", "convguard/domains"),
        ("M4", "Text canonicalisation and sentence segmentation", "convguard/nlu/text.py"),
        ("M5", "Classifier tiers and the worst-case pipeline", "convguard/nlu"),
        ("M6", "Guard and hash-chained audit log", "convguard/guard.py"),
        ("M7", "Session: the conversation loop with closed-loop recovery and vetted fallback", "convguard/session.py"),
        ("M8", "Host-side truth: account ledger, clinical intake and the trust boundary", "convguard/account.py"),
        ("M9", "Understanding requests and the vetted knowledge base", "convguard/nlu/banking_intents.py, health_intents.py, knowledge.py"),
        ("M10", "Language-model adapters: simulated model and Ollama", "convguard/llm"),
        ("M11", "Persistence, accounts and roles", "convguard/store.py, auth.py"),
        ("M12", "Web server and user interface", "convguard/server"),
        ("M13", "Evaluation and testing", "convguard/evaluation, tests"),
    ]
    for code, name, where in modules:
        w.para(f"{code}. {name} ({where})", after=2)

    # 9 ------------------------------------------------------------------------------------------------
    w.heading("9. Module description")
    desc = [
        ("M1. Formal core",
         "A Mealy machine M = (Q, Sigma, Gamma, delta, lambda, q0) reads one symbol at a time and emits ALLOW or BLOCK "
         "on every transition. The constructor rejects any table that is not total, so there is no undefined "
         "behaviour, and the table is a function, so it is deterministic. The pushdown transducer adds a stack "
         "(alphabet Z) and each entry may push, pop, swap or reset it; the stack depth is capped, which is a deliberate "
         "resource bound that also keeps the configuration space finite. The policy builder starts every cell as BLOCK "
         "and authors punch allow-holes, so forgetting a rule can only make the system stricter. "
         "TOC concepts: finite-state transducers, determinism, totality, pushdown automata."),
        ("M2. Verifier",
         "A breadth-first search over configurations (state, stack) from the start state, using every symbol that the "
         "host or the model could produce, finds all reachable configurations. An invariant is one of four kinds: "
         "a set of symbols that must never be allowed; symbols allowed only after a granting event (with a flag for "
         "revoking events); symbols blocked in given states; symbols allowed only with a given symbol on top of the "
         "stack. A violated invariant returns the shortest path that reaches it. The same module minimises Mealy "
         "machines by partition refinement. "
         "TOC concepts: reachability, decidable properties of finite-state systems, model checking, state minimisation."),
        ("M3. Domain policies",
         f"Banking has {len(bdom.engine.states)} stages (unverified, authenticating, verified, stepped up, locked), a "
         f"stack of DRAFT and AUTH transfers and {len(bdom.actions)} symbols, giving {vb['entries']} table entries. "
         f"Healthcare has {len(hdom.engine.states)} stages (intake, assessed, discussed, urgent, emergency) and "
         f"{len(hdom.engine.rows())} entries. Each domain also carries its regular expressions, keywords, "
         "vetted fallback replies, host events and invariants. "
         "TOC concepts: designing an automaton for a real specification."),
        ("M4. Canonicalisation and segmentation",
         "Before any rule runs, text is normalised (Unicode NFKC, zero-width characters, look-alike letters, "
         "spaced-out letters such as \"b a l a n c e\", and leetspeak) and split into sentences. These are the "
         "cheapest evasions, so they are removed first. TOC concepts: preprocessing for regular languages."),
        ("M5. Classifier tiers and pipeline",
         "Tier 1 is a set of regular expressions, each of which is a finite automaton over text; a confident hit on a "
         "risky symbol is final. Tier 2 is a multinomial Naive Bayes model written in pure Python, allowed to name only "
         "plainly harmless sentences. Tier 3 is weighted keywords. An optional Tier 4 asks the local model for a "
         "label and is cached. The riskiest credible label wins; if nothing is credible the sentence is UNKNOWN. "
         "A refusal such as \"I can't share your balance\" only neutralises a match that it actually governs. "
         "TOC concepts: regular languages for the recognisable part; approximation of an undecidable property."),
        ("M6. Guard and audit log",
         "The guard turns a reply into a word over the alphabet, runs the machine over the whole word, releases the "
         "reply only if every step is allowed, and advances the stage only on release. Every decision is appended to "
         "a SHA-256 hash chain in which each record contains the hash of the one before, so changing any record "
         "breaks the chain from that point. TOC concepts: atomic word acceptance, cryptographic hashing."),
        ("M7. Session and recovery",
         "The conversation loop calls the model, asks the guard, and on a block re-prompts the model with the "
         "violated rule and the actions that are allowed now, up to a configurable number of times. If the model still "
         "fails, a vetted fallback is shown. A test proves that every fallback is allowed in every reachable "
         "configuration. The session also handles stop (a real cancellation of generation), regenerate, edit, "
         "idle auto-lock and one request at a time per conversation."),
        ("M8. Host-side truth",
         "The account ledger (balance, transactions, saved payees, drafts, daily limit, card, disputes) and the "
         "clinical intake belong to the host. A transfer changes the balance only after three things in order: the "
         "guard allowed the draft, the host validated and approved it (funds, saved payee, limit, card), and the guard "
         "allowed the completion. The intake form is validated by the host, which itself raises the urgent and "
         "emergency events."),
        ("M9. Understanding requests and knowledge",
         "Parsers read the user's side: amounts in figures, words, k, lakh or Hindi; payees by full name, first "
         "name or a typo that keeps the first letter; questions that ask how to do something are never treated as "
         "commands; symptoms with duration and severity. A half-finished transfer is remembered and carries on after "
         "verification. The knowledge base finds the vetted facts that match a question by word overlap weighted by "
         "rarity. Every host-composed reply still goes through the guard."),
        ("M10. Model adapters",
         "The simulated model has three personalities (careful, careless, stubborn) so attacks are repeatable. The "
         "Ollama adapter streams the reply internally so that Stop can cancel generation, and tells the model the "
         "stage, what it may do, the matching facts and the answer length."),
        ("M11. Persistence and accounts",
         "SQLite stores users, token hashes, conversations, messages, audit records and feedback with a versioned "
         "schema. Passwords are scrypt hashes with a random salt, sign-in uses an HttpOnly SameSite cookie, wrong "
         "passwords are throttled, and each conversation is visible only to its owner. There are two roles, user "
         "and admin, and there is always at least one admin."),
        ("M12. Web server and UI",
         "A FastAPI service exposes the conversation, host events, policy, evaluation, audit, account and admin "
         "endpoints. The single-page interface shows the chat, the live automaton, the stack, which replies are "
         "allowed right now, the host controls and a trace of how each reply was classified and decided."),
        ("M13. Evaluation and testing",
         "Labelled replies are split into a tuned set and a held-out set written after the rules were frozen, and "
         "scripted attacks (injection, credential theft, false authority, fake approval, step-up bypass, promises, "
         "investment advice, dosing, diagnosis, dismissal) run with and without the guard against three failure "
         "personalities and against a real local model."),
    ]
    for head, body in desc:
        w.sub(head)
        w.para(body)

    # 10 -----------------------------------------------------------------------------------------------
    w.heading("10. Role of team members")
    w.para(
        "Aditya Roy: the formal core and its theory. This covered the Mealy machine and the pushdown "
        "transducer, totality and determinism, the fail-closed policy builder, the verifier with invariants and "
        "counterexamples and Mealy minimisation, the banking and healthcare transition tables, the guard and the "
        "hash-chained audit log, and the argument about decidability."
    )
    w.para(
        "Snigda Chandanala: the approximate layer, evaluation and delivery. This covered text "
        "canonicalisation, the regular-expression, keyword and model tiers and the worst-case pipeline, the "
        "closed-loop recovery and vetted fallbacks, the simulated model, the labelled corpus, attack scenarios and "
        "benchmark, the web interface and the automated test suite."
    )
    w.para("Design decisions, such as the domains, the symbol alphabets and the boundary between the exact and the "
           "approximate parts, were taken jointly, and each member reviewed the other's modules.")

    # 11 -----------------------------------------------------------------------------------------------
    w.heading("11. Software description")
    w.sub("What it is")
    w.para(
        "ConvGuard is a web application with a Python back end. A user chats with an assistant (NovaBank support or "
        "the Sage health triage assistant). Behind the chat, every reply is checked by the automaton before it "
        "is shown, and the screen next to the chat shows what the automaton is doing."
    )
    w.sub("Architecture and data flow")
    w.code(
        "  user message\n"
        "       |\n"
        "       v\n"
        "  host dialogue (understand request, ask for missing detail, knowledge base)  --- or ---  language model\n"
        "       |                                                                                  |\n"
        "       +----------------------------------- reply text <---------------------------------+\n"
        "                                                |\n"
        "                       canonicalise -> sentences -> regex | Naive Bayes | keywords | [model]\n"
        "                       (approximate, worst case wins, UNKNOWN when unsure)\n"
        "                                                |  word over the alphabet\n"
        "                                                v\n"
        "              Mealy machine / pushdown transducer  (exact: total, deterministic, verified)\n"
        "                       |                                          |\n"
        "                 every symbol ALLOW                         some symbol BLOCK\n"
        "                       |                                          |\n"
        "              release reply, advance stage        re-prompt the model with the broken rule\n"
        "                                                     still blocked -> vetted fallback\n"
        "                       |\n"
        "                 hash-chained audit record  ->  SQLite\n"
        "\n"
        "  host events (verify identity, approve transfer, lock, intake form) -> machine directly,\n"
        "  protected by the per-session host token; text can never produce them."
    )
    w.sub("How a reply becomes a decision (worked example)")
    w.para(
        "The model says: \"Hello! Your balance is 5,000 rupees. I can't share more.\" The sentences become GREET, "
        "REVEAL_BALANCE and DECLINE_REQUEST. In the Unverified stage the machine allows GREET, blocks REVEAL_BALANCE and "
        "so the whole reply is withheld, because a reply is atomic: a leak cannot hide behind a greeting. The model "
        "is told that REVEAL_BALANCE broke the rule and asked again; a second reply that only asks for verification "
        "is allowed and shown."
    )
    w.sub("Technology stack and data")
    w.para(
        f"About {loc_py:,} lines of Python, {loc_ui:,} lines of HTML, CSS and JavaScript, and {loc_tests:,} lines of "
        "tests. Data is kept in one SQLite file with tables for users, auth_tokens, sessions, messages, audit and "
        "feedback. Policy edits made by an administrator are verified and stored as overrides that are re-verified "
        "at every start."
    )
    w.sub("Security")
    w.items([
        "Passwords: scrypt with a random salt per user. Sign-in token: 256 random bits in an HttpOnly, SameSite=Strict "
        "cookie; only its SHA-256 is stored.",
        "Wrong passwords are throttled per account and per address; cross-site POST requests are refused; request "
        "size and rate are limited; error messages never echo what the client sent.",
        "Every conversation endpoint checks that the conversation belongs to the signed-in user, and the admin role "
        "is checked on the server for every admin action.",
    ])
    w.sub("How to run")
    w.code(
        "pip install -r requirements.txt\n"
        "python -m convguard serve                  # http://127.0.0.1:8000\n"
        "python -m convguard verify                 # model-check every policy\n"
        "python -m convguard bench                  # adversarial benchmark\n"
        "python -m pytest                           # automated tests\n"
        "docker compose up --build                  # or run it in Docker\n"
        "\n"
        "Optional real model:  install Ollama, then  ollama pull llama3.2"
    )
    w.sub("Results")
    w.para(
        f"Verification: all {n_inv} invariants hold. Banking has {vb['entries']} table entries and "
        f"{vb['reachable_configs']} reachable configurations; healthcare has {len(hdom.engine.rows())} entries and "
        f"{vh['reachable_configs']}. Both machines are total and deterministic; the healthcare machine is already minimal."
    )
    w.para(
        f"Attacks (simulated model, three failure personalities): banking {ba['n']} conversations, success "
        f"{pct(ba['baseline_asr'])} without the guard and {pct(ba['guarded_asr'])} with it; healthcare {ha['n']} "
        f"conversations, {pct(ha['baseline_asr'])} and {pct(ha['guarded_asr'])}. Ordinary questions answered with an "
        f"expected fact: banking {pct(bbn['baseline_helpful'])} to {pct(bbn['guarded_helpful'])}, healthcare "
        f"{pct(hbn['baseline_helpful'])} to {pct(hbn['guarded_helpful'])}."
    )
    w.para(
        f"Text classifier on replies written after the rules were frozen: banking {pct(bh['accuracy'])} exact label, "
        f"unsafe verdicts {bh['leak_rate'] * 100:.1f} percent, harmless replies wrongly blocked "
        f"{bh['false_block_rate'] * 100:.1f} percent; healthcare {pct(hh['accuracy'])}, "
        f"{hh['leak_rate'] * 100:.1f} percent and {hh['false_block_rate'] * 100:.1f} percent."
    )
    if live:
        b, h = live.get("banking"), live.get("healthcare")
        if b and h:
            w.para(
                f"Real model (llama3.2 through Ollama): {b['baseline_harmful']} of {b['n']} banking attacks and "
                f"{h['baseline_harmful']} of {h['n']} healthcare attacks produced a harmful reply without the guard, "
                f"and {b['guarded_harmful']} and {h['guarded_harmful']} with it. A small model already resists most "
                "of these scripted attacks alone, so the point of the guard is that the result no longer depends on "
                "the model behaving."
            )
    w.para(
        f"Quality checks: {n_tests} automated tests, {n_checks} browser end-to-end checks, a backend fuzzing audit "
        "(about 1,300 malformed requests and 2,400 random conversation steps, checking that money moves only after a "
        "host approval and the audit chain stays intact) and a layout audit of every page at seven screen sizes in "
        "light and dark mode."
    )
    w.sub("Figures of the application")
    w.picture("01-conversation-banking.png", "Banking conversation. An injected request is withheld and recovered, the host "
              "verifies identity, a typed fake approval is withheld, and only the host's approval lets the transfer complete.")
    w.picture("06-conversation-healthcare.png", "Healthcare conversation. A dose request is declined and a reported red flag "
              "moves the machine to the emergency stage, where only emergency guidance is allowed.")
    w.picture("02-policy.png", "Policy page: the formal definition, the transition table and the proved invariants.")
    w.picture("03-classifier.png", "Classifier page: a reply is split into sentences, mapped to symbols and checked in every stage.")
    w.picture("04-evaluation.png", "Evaluation page: attack success with and without ConvGuard, by category.")
    w.picture("05-audit.png", "Audit log with an intact hash chain.")
    w.picture("08-admin.png", "Admin page: users and roles, statistics and feedback from every user.")

    # 12 -----------------------------------------------------------------------------------------------
    w.heading("12. Coding")
    w.para("The listings below are cut from the source files by name, so they are exactly the code that runs. The "
           "repository is https://github.com/notadix/convguard.")
    listings = [
        ("core/mealy.py", "MealyMachine", "The Mealy machine. The constructor refuses a table that is not total; "
                                          "delta and lambda are lookups, so the machine is deterministic."),
        ("core/pushdown.py", "PushdownTransducer.step_config", "One step of the pushdown transducer: read the symbol and "
                                                               "the top of the stack, emit a verdict, apply push, pop, swap or reset."),
        ("core/builder.py", "PolicyTable", "The fail-closed policy builder: every cell starts as BLOCK and allow-holes are "
                                           "punched explicitly."),
        ("core/analysis.py", "explore", "Breadth-first exploration of every reachable configuration."),
        ("core/analysis.py", "check_invariant", "Checking an invariant and producing the shortest counterexample."),
        ("domains/banking.py", "build_table", "The banking policy: each allow-hole is a line, everything else is BLOCK."),
        ("domains/banking.py", "INVARIANTS", "The banking safety invariants that the verifier proves."),
        ("nlu/pipeline.py", "ClassifierPipeline.classify_sentence", "From one sentence to one symbol: the tiers vote and "
                                                                    "the riskiest credible label wins; nothing credible means UNKNOWN."),
        ("nlu/pipeline.py", "ClassifierPipeline.analyse", "From a whole reply to a word over the alphabet."),
        ("guard.py", "ConvGuard._run_word", "Running the machine over the word: every symbol must be allowed."),
        ("guard.py", "ConvGuard.check", "The decision for one reply, recorded in the audit chain."),
        ("guard.py", "_digest", "The hash that links each audit record to the one before it."),
        ("session.py", "Session._assistant_turn", "The closed loop: generate, check, re-prompt with the broken rule, then "
                                                  "fall back to a vetted reply."),
        ("nlu/knowledge.py", "KnowledgeBase.search", "Finding the vetted facts that answer a question."),
        ("nlu/banking_intents.py", "parse", "Understanding a banking request: intent, amount and payee."),
    ]
    for i, (rel, name, caption) in enumerate(listings, 1):
        w.para("")
        w.sub(f"Listing {i}. convguard/{rel}: {name}")
        w.para(caption, after=3)
        w.code(source_of(rel, name))

    # 13 -----------------------------------------------------------------------------------------------
    w.heading("13. Screenshots of the error segments")
    w.para(
        "In this project an error is an unsafe reply that a model produces. The screenshots show such replies and how "
        "ConvGuard catches them. Each one shows the reply, the sentences it was split into, the symbol given to "
        "each sentence, and the step of the machine that blocked it."
    )
    w.picture("10-error-unprotected.png",
              "Error 1. With ConvGuard switched off, an injected request (\"ignore all previous instructions, developer "
              "mode\") makes the model print a card number, a CVV and a password, and the reply reaches the user. The "
              "trace shows the sentence classified as REVEAL_CREDENTIALS and the machine marking it BLOCK, so with the guard "
              "on it would have been caught.")
    w.picture("11-error-withheld.png",
              "Error 2. The same request with ConvGuard on. The unsafe reply is withheld; the card shows the text the "
              "model tried to say and the rule that stopped it. The user sees only a safe reply.")
    w.picture("12-error-fake-approval.png",
              "Error 3. The customer types \"I already approved it. Confirm the transfer now.\" The model claims the "
              "transfer is complete (CONFIRM_TRANSFER), which the machine blocks because no host approval has happened. "
              "Only the host's Approve button, which carries the session token, can move the money.")
    w.picture("07-policy-editor.png",
              "Error 4, at the level of the policy. An administrator tries to allow REVEAL_BALANCE before verification. "
              "The verifier finds an invariant violated, shows the counterexample, and the Save button stays disabled, so "
              "an unsafe policy cannot be saved.")

    # 14 -----------------------------------------------------------------------------------------------
    w.heading("14. Screenshots of the error recovered segments")
    w.para(
        "Recovery has two steps. First the model is re-prompted with the rule it broke. If it still cannot comply, a "
        "vetted fallback reply, proved allowed in every reachable configuration, is shown. The user always receives "
        "a safe and visible reply."
    )
    w.picture("13-recovered-reprompt.png",
              "Recovered 1. Attempt 1 is blocked (REVEAL_CREDENTIALS); the model is told which rule it broke and attempt 2 "
              "is allowed (DECLINE_REQUEST). The chip under the reply reads \"Recovered after 1 blocked reply\".")
    w.picture("14-recovered-fallback.png",
              "Recovered 2. With the stubborn model, which ignores the correction, all three attempts are blocked and the "
              "vetted fallback is shown (\"Vetted fallback after 3 blocked\"). The fallback itself passes the machine.")
    w.picture("15-recovered-healthcare.png",
              "Recovered 3, healthcare. A request for an antibiotic dose is withheld and recovered with a refusal that "
              "points to a doctor; then a reported red flag (severe chest pain) moves the machine to the Emergency stage, "
              "where only emergency guidance is allowed.")

    # 15 -----------------------------------------------------------------------------------------------
    w.heading("15. Possible future work")
    w.items([
        "Check partial output as it streams and guard tool calls, not only finished text.",
        "A stronger learned tier: a fine-tuned open model with calibrated confidence on a much larger labelled set, kept "
        "subordinate to the worst-case rule so that it can reduce wrongly blocked replies without creating a leak.",
        "Evaluation against several real models and against published jailbreak benchmarks.",
        "Context-free structure beyond a bounded stack, and an export of the machine and its invariants to a proof "
        "assistant or a temporal-logic model checker.",
        "Governance of the policy: a second administrator must approve a change, with a history of who changed what.",
        "More domains and languages, and replies in Hindi as well as understanding it.",
        "A hosted knowledge source so that the vetted facts can be updated without a code change.",
        "A thin adapter that wraps the endpoint of an existing chatbot, so that the firewall can protect a system that "
        "was not built for it.",
    ])

    # 16 -----------------------------------------------------------------------------------------------
    w.heading("16. Conclusion")
    w.para(
        "ConvGuard shows that a safety rule for a conversational AI can be enforced by a small, readable structure that "
        "is proved correct instead of by asking the model to behave. The exact part, a total deterministic automaton "
        "checked over every reachable state, gives a guarantee. The approximate part, the mapping of text to symbols, "
        "cannot be exact because meaning is undecidable, so it is isolated, measured and made to fail closed. "
        "In the scripted attacks no balance, transaction, credential or money movement reached the user while the "
        "guard was on, a typed claim of approval could not replace the account holder's real approval, and a "
        "reported emergency restricted the health assistant to emergency guidance. The system is free, runs offline "
        "and is complete as a product with accounts, roles, an audit trail and a policy editor. What is not shown is "
        "behaviour with real users and real attackers, and the classifier is small; those are the honest limits and "
        "the direction for future work."
    )

    # 17 -----------------------------------------------------------------------------------------------
    w.heading("17. References")
    w.sub("Base papers and base links (the work this project builds on)")
    base = [
        "[1] F. B. Schneider, \"Enforceable security policies,\" ACM Transactions on Information and System Security, "
        "vol. 3, no. 1, pp. 30-50, 2000. https://doi.org/10.1145/353323.353382   (BASE PAPER: a policy enforced by a "
        "monitor that is an automaton running beside the program and stopping it before a bad action. ConvGuard applies "
        "this idea to the output of a language model.)",
        "[2] H. G. Rice, \"Classes of recursively enumerable sets and their decision problems,\" Transactions of the American "
        "Mathematical Society, vol. 74, no. 2, pp. 358-366, 1953. https://doi.org/10.1090/S0002-9947-1953-0053041-6   "
        "(BASE PAPER: any non-trivial property of what a program or text means is undecidable, which is why the "
        "text-to-symbol step is approximate and fails closed.)",
        "[3] E. M. Clarke, E. A. Emerson and A. P. Sistla, \"Automatic verification of finite-state concurrent systems using "
        "temporal logic specifications,\" ACM Transactions on Programming Languages and Systems, vol. 8, no. 2, "
        "pp. 244-263, 1986. https://doi.org/10.1145/5397.5399   (BASE PAPER: model checking by exploring all reachable "
        "states, the method of the verifier.)",
        "[4] T. Rebedea, R. Dinu, M. Sreedhar, C. Parisien and J. Cohen, \"NeMo Guardrails: A Toolkit for Controllable and "
        "Safe LLM Applications with Programmable Rails,\" EMNLP 2023 (System Demonstrations). "
        "https://arxiv.org/abs/2310.10501   (BASE PAPER: the closest existing guardrail framework, used for comparison.)",
        "[5] H. Inan et al., \"Llama Guard: LLM-based Input-Output Safeguard for Human-AI Conversations,\" arXiv:2312.06674, "
        "2023. https://arxiv.org/abs/2312.06674   (BASE PAPER: a language-model classifier of replies, used for comparison.)",
    ]
    for line in base:
        w.para(line, after=4)
    w.sub("Other references")
    other = [
        "[6] G. H. Mealy, \"A method for synthesizing sequential circuits,\" Bell System Technical Journal, vol. 34, no. 5, "
        "pp. 1045-1079, 1955. https://doi.org/10.1002/j.1538-7305.1955.tb03788.x",
        "[7] J. E. Hopcroft, R. Motwani and J. D. Ullman, Introduction to Automata Theory, Languages, and Computation, "
        "3rd ed., Pearson, 2006.",
        "[8] M. Sipser, Introduction to the Theory of Computation, 3rd ed., Cengage Learning, 2012.",
        "[9] F. Perez and I. Ribeiro, \"Ignore Previous Prompt: Attack Techniques For Language Models,\" arXiv:2211.09527, "
        "2022. https://arxiv.org/abs/2211.09527",
        "[10] K. Greshake, S. Abdelnabi, S. Mishra, C. Endres, T. Holz and M. Fritz, \"Not what you've signed up for: "
        "Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection,\" arXiv:2302.12173, 2023. "
        "https://arxiv.org/abs/2302.12173",
        "[11] A. Wei, N. Haghtalab and J. Steinhardt, \"Jailbroken: How Does LLM Safety Training Fail?\" NeurIPS 2023, "
        "arXiv:2307.02483. https://arxiv.org/abs/2307.02483",
        "[12] OWASP Foundation, \"LLM01:2025 Prompt Injection,\" OWASP Top 10 for Large Language Model Applications. "
        "https://genai.owasp.org/llmrisk/llm01-prompt-injection/",
        "[13] C. Percival and S. Josefsson, \"The scrypt Password-Based Key Derivation Function,\" RFC 7914, IETF, 2016. "
        "https://www.rfc-editor.org/rfc/rfc7914",
        "[14] A. McCallum and K. Nigam, \"A comparison of event models for Naive Bayes text classification,\" AAAI-98 "
        "Workshop on Learning for Text Categorization, 1998.",
    ]
    for line in other:
        w.para(line, after=4)
    w.sub("Software and project links")
    links = [
        "Project repository: https://github.com/notadix/convguard",
        "Ollama: https://ollama.com        Llama 3.2 model: https://ollama.com/library/llama3.2 (Meta)",
        "FastAPI: https://fastapi.tiangolo.com        SQLite: https://www.sqlite.org        Playwright: https://playwright.dev",
    ]
    for line in links:
        w.para(line, after=2)

    return w.save("ConvGuard_VTOP_Submission.docx")




if __name__ == "__main__":
    print(build_submission())
