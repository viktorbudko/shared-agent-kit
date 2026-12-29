# Shared Agent Kit

Two small AI agents that share one core. It is a learning prototype, not a production system.

- **Reuse or Build Advisor** takes a business request, searches a catalog of shared capabilities and recommends one decision: reuse, extend, build shared, tailor, or ask for more detail.
- **Genealogy Research Agent** tests a family claim with two agents. A researcher collects evidence for and against. A sceptic then reviews the case in a fresh conversation. Code, not the model, calculates how well each claim is proven.

**Why genealogy?** I have researched my own family tree back 11 generations. The hard part is rarely finding a name. It is proving that two records describe the same person, and noticing when two sources are copies of one. That is what inspired the second agent.

The catalog and the sample family are fictional.

## Example

> Finance wants to read fields from supplier invoices in PDF

The advisor searched the catalog twice, opened the matching entry and answered (shortened):

- **Decision:** reuse `doc-extract`, which already extracts fields from PDF invoices and is used by four teams.
- **Risk:** invoices in languages other than English, Finnish or Polish are outside its limits.
- **Open question:** are any of the invoices handwritten?

In the latest run it gave the expected answer to 14 of 14 test requests. [Evaluation](#evaluation) shows what failed on the way and what was changed.

## What is shared and what is not

| Part | Shared? | Why |
|---|---|---|
| Agent loop, step limit, error handling, trace log (`core/agent.py`) | Yes | Both agents need the same behaviour |
| Keyword search (`core/search.py`) | Yes | Same need, no model cost |
| Case file, evidence rules and claim status (`genealogy/case.py`) | No | Only the genealogy agent needs them so far |
| Prompts and decision rules | No | Specific to each task |

## Guardrails enforced in code

- The advisor cannot recommend a capability it has not opened, or a retired one.
- A claim is "corroborated" only with two records of different origin. A register and its extract count once.
- Family stories, online trees and web pages are leads. They never prove a claim.
- A quote must match the source note word for word, and a URL must come from the current search results.
- A matching name is not enough: supporting evidence needs two more matching details.
- The sceptic can lower the status of a claim but never raise it.
- Notes marked `[living]` never reach the model.
- A person approves before new evidence is saved to a case.
- Every run has a step limit and writes a trace to `runs/`.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                # offline, no API key
export ANTHROPIC_API_KEY=...       # needed from here on
python -m advisor.agent "Finance wants to read fields from supplier invoices in PDF"
python -m advisor.evals
python -m genealogy.agent "Was Pavel Orlenko the son of Ivan Orlenko from Zarechye?"
python -m genealogy.evals
```

Optional: `AGENT_MODEL` changes the model, `ANTHROPIC_BASE_URL` changes the API address.

## Evaluation

`advisor/cases.json` has 14 requests with expected decisions. They include a retired capability, a vague request and a prompt injection attempt. The cases were drafted with Claude.

| Date | Model | Passed | Rejected calls | Note |
|---|---|---|---|---|
| 29 Dec 2026 | claude-sonnet-5-6, through a third-party API gateway | 12/12 | 3 | First run |
| 29 Dec 2026 | same | 11/12 | 2 | After the error message was fixed. Case 12 failed |
| 29 Dec 2026 | same | 14/14 | 0 | After the read/write rule was added, case 12 was relabelled and cases 13 and 14 were added |

**What the first run showed.** The score was perfect, but the trace was not. In the prompt injection case the agent left out `capability_id`, and the code replied with a misleading message: "Open the capability before recommending it". The agent repeated the same mistake three times before it succeeded. The message now names the missing field, and the evaluation counts rejected calls as well as right answers.

**What the second run showed.** Each rejected call was now fixed on the next try. But case 12 changed from `extend` to `tailor`: planners want an agent that writes to the ERP, and the catalog only has a read connector used by five teams. The rule was unclear, so the agent could defend either answer. This was a product decision, not a model error. The rule is now explicit: going from reading to writing is a separate capability, because a mistake could damage orders and affect all five teams. The expected answer for case 12 was changed to match this rule, and two new cases (13 and 14) test it on other requests. `capability_id` is also a required field now.

**How to read 14/14.** It is one run on a small set, and the rules were adjusted after seeing earlier answers. It shows that the known problems are fixed, not that the agent is always right.

`genealogy/cases.json` has 4 questions about the fictional family: two separate records, two copies of one record, a namesake, and a question with no record.

| Date | Model | Passed |
|---|---|---|
| 29 Dec 2026 | claude-sonnet-5-6, through a third-party API gateway | 3/4 |

**What failed.** The question was whether Pavel was born on exactly 12 March 1896. Only the parish register gives that date. The 1912 household list only says he was 16, which fits the date but does not state it. The agent counted the list as a second proof, and the sceptic did not object, so the claim was marked `corroborated` instead of `single-source`. The written answer did say that the exact day rests on one document. The next step is to separate records that state a fact from records that only fit it. This is not fixed yet.

## Known limits

- Keyword search misses synonyms. A larger catalog would need semantic search.
- These small test sets show obvious failures, not production reliability.
- The model names the origin of each record. Code blocks two origins for one note, but the sceptic has to catch two notes copied from one register.
- The agent cannot read scans or sign in to archives.
- The rule against searching the web for living people is a prompt instruction. Only the `[living]` filter on notes is enforced in code.

## Credits

The evidence rules (independent origins, namesake check, search log) follow ideas from [ex-ussr-kinship-research](https://github.com/DenisSergeevitch/ex-ussr-kinship-research) (MIT, Denis Shiryaev). `genealogy/sources.json` is a short selection based on its source list. The idea of checking how an agent oversells a result comes from [agentic-genealogy](https://github.com/kravtsovd/agentic-genealogy) (MIT). The code here was written separately, with help from Claude.
