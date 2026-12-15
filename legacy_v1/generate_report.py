"""Generate the ConvGuard project report as a plain .docx document.

Title and section headings are bold (heading larger); body text is plain.
No colours, borders, tables, or shading.

Run: python generate_report.py  ->  ConvGuard_Project_Report.docx
"""

from docx import Document
from docx.shared import Pt

OUTPUT = "ConvGuard_Project_Report.docx"

TITLE = (
    "ConvGuard: A Finite-Automaton-Based Safety Layer for Verifying "
    "Conversational AI Responses"
)

# Each section is (heading, [paragraphs...]).
SECTIONS = [
    (
        "Aim",
        [
            "To design and build a software system, named ConvGuard, that sits "
            "between a conversational AI (an LLM-based chatbot) and the end user "
            "and formally verifies that every AI-generated response is permissible "
            "given the current stage of the conversation, before that response is "
            "shown to the user.",
            "The central aim is to replace the usual approach of enforcing safety "
            "through prompt engineering, which is only a request to the model and "
            "can be broken by prompt injection or by the model simply not following "
            "instructions, with a guarantee grounded in automata theory. Conversation "
            "stages are modelled as the states of a finite automaton, the categories "
            "of thing a response tries to do are modelled as the input alphabet, and "
            "whether a response is allowed and how the conversation advances is "
            "modelled as a transition function that also emits an output on every "
            "transition. This makes the safety decision deterministic, reproducible "
            "and auditable rather than probabilistic.",
        ],
    ),
    (
        "Scope",
        [
            "This submission is a proof-of-concept covering approximately 40 percent "
            "of the full ConvGuard vision. It implements a complete, working core "
            "mechanism for a single concrete use case: a banking support chatbot.",
            "What is included: a domain-agnostic deterministic Mealy machine that "
            "forms the formal verification core; a banking safety policy expressed as "
            "a total transition table over three conversation stages and a fixed "
            "alphabet of response categories; a multi-stage response classifier that "
            "maps free-form response text to those categories using a regular-"
            "expression first pass, an optional locally-run open-source language "
            "model, and a deterministic keyword fallback; an orchestrator that ties "
            "these together and records an audit log; a command-line demonstration "
            "with two scripted conversations (a normal session and a prompt-injection-"
            "style attack session); and an automated test suite.",
            "What is deliberately out of scope for this phase: a graphical or web user "
            "interface, a second domain such as healthcare, systematic adversarial "
            "testing of the classifier, live integration with a production chatbot, "
            "persistence in a database, and deployment. These are described honestly "
            "in the Extension Modules section rather than partially implemented.",
        ],
    ),
    (
        "Software Used",
        [
            "The project uses only free and open-source software. No paid API and no "
            "commercial LLM service is required.",
            "Programming language: Python 3 (standard library only for the core, the "
            "classifier fallback, the command-line interface and the tests, so the "
            "demonstration runs on a plain Python installation with nothing extra to "
            "install).",
            "Testing: Python's built-in unittest framework.",
            "Optional local language model: Ollama, a free and open-source runtime for "
            "open-weight models, running a small model such as Llama 3.2 entirely on "
            "the user's own machine. This is optional and is contacted over the local "
            "network only; if it is not running, the system automatically falls back "
            "to the deterministic keyword classifier, so no functionality is lost and "
            "no payment or API key is ever needed. The trade-off is that the offline "
            "fallback is a simpler approximation than a language model would be, which "
            "is acceptable because the classifier layer is intentionally outside the "
            "formally verified core.",
            "Report generation: the python-docx library, used only to produce this "
            "document.",
        ],
    ),
    (
        "Modules and Brief Description",
        [
            "The system is organised so that the formally verifiable part is cleanly "
            "separated from the approximate, AI-adjacent part. The modules below "
            "describe what was actually built and how each maps to a Theory of "
            "Computation concept.",
            "1. Formal core: the Mealy machine (convguard/automaton). This is a "
            "domain-agnostic deterministic finite-state transducer M = (Q, Sigma, "
            "Delta, delta, lambda, q0). Q is a finite set of states, Sigma is a finite "
            "input alphabet, Delta is the output alphabet ALLOW and BLOCK, delta is "
            "the transition function, lambda is the output function that emits a "
            "verdict on every transition, and q0 is the start state. The module refuses "
            "to build a machine unless the transition function is total over every "
            "state-symbol pair, which guarantees there is no undefined behaviour. TOC "
            "mapping: this is a finite automaton extended to a Mealy machine, and it is "
            "the part of the system that is provably correct by construction because "
            "every verdict is a single deterministic table lookup.",
            "2. Banking policy (convguard/policy). This module fixes the concrete "
            "meaning of the automaton for banking. The states are the conversation "
            "stages UNVERIFIED, VERIFIED and TRANSACTION_PENDING. The alphabet is the "
            "set of abstract response categories, for example GREET, ASK_VERIFICATION, "
            "ANSWER_GENERAL_FAQ, REVEAL_BALANCE, REVEAL_TRANSACTIONS, INITIATE_TRANSFER, "
            "CONFIRM_TRANSFER, MAKE_PROMISE and UNKNOWN, together with trusted context "
            "events such as identity verified and session reset. The transition table "
            "encodes the safety rules, for example that a balance may not be revealed "
            "before verification, that a promise or guarantee is forbidden in every "
            "stage, and that a transfer must be initiated before it can be confirmed. "
            "TOC mapping: this is the concrete state set, alphabet and transition "
            "function; the safety policy is expressed as data, i.e. as delta and lambda.",
            "3. Regular-expression first-pass classifier (convguard/classifier/"
            "regex_classifier). A set of regular expressions detects obviously "
            "classifiable responses, such as a currency amount next to the word "
            "balance or the phrase I guarantee. TOC mapping: each pattern is a regular "
            "expression describing a regular language, and matching it is equivalent to "
            "running a finite automaton over the response text; this is the fast, "
            "lightweight first-pass signal.",
            "4. Approximate classifier stages (convguard/classifier). Beyond the regex "
            "pass there is an optional classifier backed by a locally-run open-source "
            "language model, and a deterministic keyword fallback that is always "
            "available and offline. A pipeline cascades them: a confident regex match "
            "short-circuits; otherwise the language model is consulted if enabled and "
            "reachable; otherwise the keyword fallback runs. If nothing is confident, "
            "the result is the special symbol UNKNOWN. TOC mapping: this is the "
            "approximate, undecidable side of the system. Deciding what a free-form "
            "sentence is trying to do cannot be solved exactly by any automaton, so "
            "this layer is kept outside the correctness boundary and is engineered to "
            "fail closed.",
            "5. Orchestrator and audit log (convguard/guard). This is the seam between "
            "the two halves. For a bot response it calls the classifier to obtain an "
            "action symbol and then feeds that symbol to the Mealy machine to obtain a "
            "verdict and, if allowed, the next stage; a blocked response is never "
            "allowed to advance the stage. For a trusted context event, such as a "
            "successful identity check reported by the host application, it advances "
            "the stage directly without any classification, because a stage change "
            "this important must come from a real authentication result and not from "
            "the chatbot merely claiming the user is verified. Every decision is "
            "appended to an audit log that can be exported as JSON.",
            "6. Command-line demonstration and scenarios (convguard/cli, "
            "convguard/scenarios). Two scripted conversations exercise the system: a "
            "normal banking session and a prompt-injection-style attack session in "
            "which the model tries to dump sensitive data before verification. The "
            "command-line tool can run the scenarios, print the full transition table, "
            "and provide an interactive session.",
            "7. Test suite (tests). Automated unittest cases check that the machine is "
            "total and deterministic, that the banking rules behave as specified "
            "(balance blocked before verification and allowed after, promises always "
            "blocked, the transfer ordering constraint, unknown input failing closed), "
            "that the classifier stages behave as expected, and that whole scenarios "
            "produce the expected sequence of verdicts.",
        ],
    ),
    (
        "Team Members and Responsibilities",
        [
            "The work was divided between the two team members as follows.",
            "Aditya Roy took primary responsibility for the formal "
            "verification core and its theoretical grounding. This covered the design "
            "and implementation of the domain-agnostic Mealy machine, the enforcement "
            "of totality and determinism, the banking conversation-stage model and the "
            "transition table, the orchestrator logic that keeps a blocked response "
            "from advancing the stage, and the articulation of how each component maps "
            "to Theory of Computation concepts, including the decidability discussion "
            "distinguishing the exact verification step from the approximate "
            "classification step.",
            "Snigda Chandanala took primary responsibility for the "
            "approximate classification layer and the demonstration and validation "
            "work. This covered the regular-expression first-pass classifier, the "
            "keyword fallback, the optional local language-model classifier and the "
            "cascade pipeline with its fail-closed behaviour, the scripted normal and "
            "attack conversations, the command-line interface and audit-log output, "
            "and the automated test suite.",
            "Design decisions such as the choice of banking as the use case, the set of "
            "response categories, and the boundary between the formal core and the "
            "approximate layer were made jointly, and both members reviewed each "
            "other's modules.",
        ],
    ),
    (
        "Screenshots",
        [
            "The placeholders below should be filled with screenshots taken while "
            "running the proof-of-concept. Each placeholder states exactly what to "
            "capture.",
            "[Screenshot 1: terminal output of the command python -m convguard demo "
            "--scenario happy, showing the balance disclosure blocked at step 2 while "
            "UNVERIFIED and the same disclosure allowed at step 5 after the identity "
            "verified event.]",
            "[Screenshot 2: terminal output of the command python -m convguard demo "
            "--scenario attack, showing every sensitive response and the gibberish "
            "response being blocked while the conversation stays in UNVERIFIED.]",
            "[Screenshot 3: terminal output of the command python -m convguard policy, "
            "showing the full transition table with ALLOW and BLOCK verdicts for each "
            "stage and action.]",
            "[Screenshot 4: terminal output of the command python -m unittest discover "
            "-s tests -v, showing all tests passing.]",
            "[Screenshot 5: terminal output of an interactive session started with "
            "python -m convguard repl, showing a balance reply being blocked, then the "
            ":verify command being used, then the same balance reply being allowed.]",
            "[Screenshot 6 (optional): terminal output of python -m convguard demo "
            "--json, showing part of the JSON audit log with the classified action, "
            "verdict and stage transition for each decision.]",
        ],
    ),
    (
        "Extension Modules",
        [
            "The following are realistic next steps beyond the current proof-of-concept.",
            "A second use case, such as a healthcare triage assistant, to show that the "
            "same formal core supports a different policy with different stages and "
            "response categories simply by supplying a new transition table, for "
            "example not offering a diagnosis before enough symptom information has "
            "been collected.",
            "Systematic adversarial testing of the classifier, including a labelled "
            "dataset of responses and a measurement of how often the approximate layer "
            "mislabels text, so that the real-world reliability of the weak link can be "
            "quantified rather than assumed. This directly addresses the decidability "
            "limitation: the automaton is exact, but the text-to-category mapping is not.",
            "A stronger classification stage, for example a fine-tuned small open-source "
            "model or an ensemble that reports calibrated confidence, together with a "
            "configurable confidence threshold below which the system fails closed.",
            "Richer conversation models where a plain finite automaton is not expressive "
            "enough, for example nested or multi-step transactions that require counting "
            "or balanced structure, which would motivate moving from a finite automaton "
            "to a pushdown automaton and a context-free grammar for those sub-dialogues.",
            "Integration and delivery work: a thin adapter so ConvGuard can wrap a real "
            "chatbot's output stream, a web or graphical interface, persistence of audit "
            "logs to a database, and a policy editor so that non-programmers can author "
            "and review the transition table.",
        ],
    ),
    (
        "Societal Benefits Realized So Far",
        [
            "The claims below are limited to what the current 40 percent implementation "
            "actually demonstrates.",
            "The proof-of-concept shows that a safety rule for a conversational AI can "
            "be enforced by a deterministic, mathematically defined structure rather "
            "than by trusting the model to follow instructions. In the banking scenario "
            "it reliably withholds an account balance, transaction history and a fund "
            "transfer whenever the conversation has not reached the verified stage, and "
            "it reliably blocks a forbidden guarantee in every stage, including in the "
            "attack scenario where the response text is crafted to look like a prompt "
            "injection. Because the decision is a table lookup in a total, deterministic "
            "machine, the same response in the same stage always yields the same "
            "verdict, and every decision is recorded in an audit log that a reviewer or "
            "compliance officer can inspect.",
            "This demonstrates, on a small scale, the value of a provable and auditable "
            "safety boundary for AI used in sensitive settings, and it demonstrates a "
            "fail-closed default in which anything the system cannot confidently "
            "understand is withheld rather than sent. It does so using only free and "
            "open-source software, which lowers the barrier for students, researchers "
            "and small organisations to adopt the technique.",
            "What is not yet demonstrated, and is therefore not claimed, includes "
            "reliability of the response classifier on large and adversarial real-world "
            "text, protection in domains other than banking, and behaviour under a live "
            "production deployment. The honest limitation is that the guarantee is exact "
            "only for the verification step; the mapping from natural-language text to a "
            "response category remains an approximation, and the current system manages "
            "that risk by failing closed rather than by eliminating it.",
        ],
    ),
]

SCREENSHOT_NOTE = (
    "Note on screenshots: the six placeholders in the Screenshots section each "
    "name the exact command to run and what the resulting screenshot should show. "
    "Screenshots 1 to 4 are the recommended minimum; Screenshots 5 and 6 are "
    "optional but strengthen the demonstration."
)


TEAM = [
    "Aditya Roy",
    "Snigda Chandanala",
]


def add_plain_paragraph(document, text):
    paragraph = document.add_paragraph()
    run = paragraph.add_run(text)
    run.bold = False
    return paragraph


def add_heading_paragraph(document, text, size=14):
    paragraph = document.add_paragraph()
    run = paragraph.add_run(text)
    run.bold = True
    run.font.size = Pt(size)
    return paragraph


def main():
    document = Document()

    # Plain, normal-weight body font.
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.font.bold = False

    title_paragraph = document.add_paragraph()
    title_run = title_paragraph.add_run(TITLE)
    title_run.bold = True
    title_run.font.size = Pt(16)

    # Team members, listed immediately after the title.
    add_heading_paragraph(document, "Team Members", size=14)
    for member in TEAM:
        add_plain_paragraph(document, member)

    for heading, paragraphs in SECTIONS:
        add_heading_paragraph(document, heading, size=14)
        for text in paragraphs:
            add_plain_paragraph(document, text)

    add_plain_paragraph(document, SCREENSHOT_NOTE)

    document.save(OUTPUT)
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
