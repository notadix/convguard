# ConvGuard

A formal safety layer that sits between a conversational LLM and the end user
and verifies, **before any response is shown**, that the response is
permissible given the current stage of the conversation.

The verification is done by a **deterministic Mealy machine** (a finite
automaton that emits an output on every transition), not by more prompting and
not by another opaque model. Because the machine is deterministic and total,
every ALLOW/BLOCK decision is exact, reproducible, and auditable.

This repository is a ~40% proof-of-concept for one concrete use case: a
**banking support chatbot**.

## The idea in one picture

```
   LLM reply text
        |
        v
  [ classifier ]  <-- APPROXIMATE (regex first-pass, optional local LLM,
        |               keyword fallback). Maps text -> action symbol.
        v               Fails closed to UNKNOWN when unsure.
  abstract action symbol
        |
        v
  [ Mealy machine ] <-- EXACT. delta/lambda table lookup over
        |                 (stage, symbol). Provably correct by construction.
        v
   ALLOW  ->  show reply, advance stage
   BLOCK  ->  withhold reply, stage unchanged
```

The two halves are kept in separate packages on purpose: the automaton is the
part we claim is *provably correct*; the classifier is the part we admit is
*approximate* (mapping free text to intent is undecidable in general).

## Run it

No installation is needed for the core demo (standard library only):

```
python -m convguard demo            # run both scripted scenarios
python -m convguard demo --json     # also dump the JSON audit log
python -m convguard policy          # print the full transition table
python -m convguard repl            # interactive session
```

Run the tests:

```
python -m unittest discover -s tests -v
```

Optional local LLM classifier (free, open source, offline):

```
ollama pull llama3.2
set CONVGUARD_USE_LLM=1        # Windows
python -m convguard demo
```

## Layout

```
convguard/
  automaton/        FORMAL CORE: generic, total, deterministic Mealy machine
  policy/           banking stages + action alphabet + transition table (data)
  classifier/       APPROXIMATE layer: regex, optional Ollama LLM, keyword
  guard.py          orchestrator: ties the two halves together, keeps audit log
  scenarios.py      scripted conversations for the demo/tests
  cli.py            command-line driver
tests/              unittest suite (offline, deterministic)
```

## Theory-of-Computation mapping

| Component                         | TOC concept                                  |
|-----------------------------------|----------------------------------------------|
| conversation stages               | states Q of a finite automaton               |
| action categories                 | input alphabet Sigma                          |
| ALLOW / BLOCK per transition      | Mealy-machine output function lambda          |
| stage transitions                 | transition function delta                     |
| regex first-pass classifier       | regular expressions / finite automata on text|
| text -> intent mapping is fuzzy   | the undecidable side; handled by fail-closed  |
