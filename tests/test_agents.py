"""Offline tests: a scripted fake model checks the loop and the guardrails. No API key needed."""
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from advisor.agent import CATALOG, DECISIONS, advise, build_tools as advisor_tools
from core.agent import ToolError, run_agent
from genealogy.agent import HERE, reading_tools, research, sceptic_tools
from genealogy.case import Case
from genealogy.names import variants


class FakeClient:
    def __init__(self, *turns):
        self.turns, self.sent, self.messages = list(turns), [], self

    def create(self, **kwargs):
        self.sent.append(json.loads(json.dumps(kwargs["messages"], default=str)))
        stop, blocks = self.turns.pop(0)
        return NS(stop_reason=stop, content=blocks, usage=NS(input_tokens=1, output_tokens=1))


def call(name, **data):
    return "tool_use", [NS(type="tool_use", id="t1", name=name, input=data)]


def tool(tools, name):
    return next(t for t in tools if t.name == name).run


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


GOOD = dict(decision="reuse", capability_id="doc-extract", reason="fits", risks=[], open_questions=[])


def test_happy_path():
    client = FakeClient(call("search_catalog", query="PDF invoices"),
                        call("get_capability", capability_id="doc-extract"),
                        call("submit_recommendation", **GOOD))
    result = advise(client, "read invoices", verbose=False)
    assert result.output["decision"] == "reuse" and result.steps == 3


def test_rejected_submission_goes_back_to_the_model():
    client = FakeClient(call("search_catalog", query="invoices"), call("submit_recommendation", **GOOD),
                        call("get_capability", capability_id="doc-extract"),
                        call("submit_recommendation", **GOOD))
    advise(client, "read invoices", verbose=False)
    assert client.sent[2][-1]["content"][0]["is_error"] is True


def test_missing_id_gets_a_clear_message():
    tools = advisor_tools()
    tool(tools, "search_catalog")(query="invoices")
    tool(tools, "get_capability")(capability_id="doc-extract")
    with pytest.raises(ToolError, match="capability_id is missing"):
        tool(tools, "submit_recommendation")(**{**GOOD, "capability_id": ""})


def test_retired_capability_is_blocked():
    tools = advisor_tools()
    tool(tools, "search_catalog")(query="translation")
    tool(tools, "get_capability")(capability_id="translate-v1")
    with pytest.raises(ToolError, match="retired"):
        tool(tools, "submit_recommendation")(**{**GOOD, "capability_id": "translate-v1"})


def test_pause_and_prose_do_not_break_the_loop():
    text = [NS(type="text", text="thinking")]
    client = FakeClient(("pause_turn", text), ("end_turn", text),
                        call("submit_recommendation", decision="ask", reason="vague", risks=[],
                             open_questions=["Which process?"]))
    assert advise(client, "use AI", verbose=False).output["decision"] == "ask"


def test_step_limit():
    client = FakeClient(*[call("search_catalog", query="x")] * 3)
    with pytest.raises(RuntimeError, match="3 steps"):
        run_agent(client, "m", "s", "t", advisor_tools(), max_steps=3, verbose=False)


def test_cases_are_consistent_with_catalog():
    ids = {c["id"] for c in CATALOG if c["status"] == "active"} | {""}
    cases = json.loads((HERE.parent / "advisor" / "cases.json").read_text(encoding="utf-8"))
    assert all(c["capability"] in ids and set(c["decision"]) <= set(DECISIONS) for c in cases)


NOTES = HERE / "sample_notes"
REGISTER = dict(source="family.md:3", quote="born Pavel, son of Ivan Orlenko", kind="record_image",
                origin="Zarechye parish register", matched_details=["Zarechye", "mother Marfa"])
EXTRACT = {**REGISTER, "source": "family.md:4", "quote": "parents Ivan and Marfa", "kind": "official_extract"}
HOUSEHOLD = {**REGISTER, "source": "family.md:6", "quote": "head Ivan Orlenko, wife Marfa, son Pavel",
             "origin": "Household list 1912"}


@pytest.fixture
def case():
    c = Case(NOTES)
    c.add_claim("Pavel was the son of Ivan")
    return c


def add(case, item, stance="supports", **changes):
    return case.add_evidence(claim_id="C1", stance=stance, **{**item, **changes})


def test_living_people_are_hidden(case):
    hits = tool(reading_tools(case, "x"), "search_notes")(query="Maria Orlenko")
    assert hits and not any("Maria" in h["text"] for h in hits)


def test_two_copies_are_one_origin(case):
    add(case, REGISTER)
    assert add(case, EXTRACT)["claim_status"] == "single-source"
    assert add(case, HOUSEHOLD)["claim_status"] == "corroborated"


def test_family_story_stays_a_lead(case):
    add(case, REGISTER, source="family.md:2", quote="born about 1894", kind="family_story", origin="granddaughter")
    assert case.status("C1") == "lead-only"


def test_record_against_makes_claim_disputed(case):
    add(case, REGISTER), add(case, HOUSEHOLD)
    add(case, REGISTER, stance="contradicts", source="family.md:7", quote="son of Stepan", origin="Tax roll",
        matched_details=[])
    assert case.status("C1") == "disputed"


@pytest.mark.parametrize("changes, message", [
    ({"quote": "son of Stepan"}, "not in that note"),
    ({"source": "family.md:99"}, "No such note"),
    ({"source": "https://example.org/x"}, "did not appear"),
    ({"matched_details": ["Zarechye"]}, "name is not enough"),
    ({"source": "family.md:8", "quote": "Maria"}, "No such note"),
])
def test_bad_evidence_is_rejected(case, changes, message):
    with pytest.raises(ToolError, match=message):
        add(case, REGISTER, **changes)


def test_one_note_cannot_have_two_origins(case):
    add(case, REGISTER)
    with pytest.raises(ToolError, match="already has the origin"):
        add(case, REGISTER, origin="Another book")


def test_web_page_is_only_a_lead(case):
    case.seen_urls.add("https://example.org/x")
    add(case, REGISTER, source="https://example.org/x")
    assert case.status("C1") == "lead-only"


def test_sceptic_must_review_everything(case):
    with pytest.raises(ToolError, match="exactly these claims"):
        tool(sceptic_tools(case), "submit_review")(reviews=[])


def test_full_run_sceptic_lowers_status_and_case_persists(tmp_path):
    client = FakeClient(
        call("add_claim", text="Pavel was the son of Ivan"),
        call("add_evidence", claim_id="C1", stance="supports", **REGISTER),
        call("add_evidence", claim_id="C1", stance="supports", **HOUSEHOLD),
        call("submit_findings", main_claim_id="C1", answer="Yes", next_steps=["Check 1897"]),
        call("read_case"),
        call("submit_review", reviews=[{"claim_id": "C1", "verdict": "challenge", "reason": "Check the age"}]))
    case = Case(NOTES)
    done = research(client, "Was Pavel the son of Ivan?", case, verbose=False)
    assert done.status == "needs-review" and "Check the age" in done.report
    assert len(client.sent[4]) == 1  # the sceptic starts with a clean conversation
    case.save(tmp_path / "case.json")
    again = Case(NOTES)
    again.load(tmp_path / "case.json")
    assert again.view() == case.view()


def test_name_variants():
    found = variants("Будько")
    assert {"Будько", "Будко", "Бутько", "Budko"} <= set(found)
