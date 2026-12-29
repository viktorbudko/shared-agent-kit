"""The case file: claims, evidence and the search log.

The model proposes evidence. The status of a claim is calculated here, never chosen by the model.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core.agent import ToolError

# Only these kinds can prove something. The rest are leads that show where to look.
RECORDS = ["record_image", "official_extract", "transcription"]
LEADS = ["index", "family_story", "online_tree", "web_page"]
STANCES = ["supports", "contradicts"]


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


class Case:
    def __init__(self, notes_dir: Path):
        self.notes_dir = Path(notes_dir)
        self.claims: dict[str, str] = {}
        self.evidence: list[dict] = []
        self.searches: list[dict] = []
        self.reviews: dict[str, dict] = {}
        self.seen_urls: set[str] = set()

    # --- reading notes -------------------------------------------------------
    def note_lines(self):
        for path in sorted([*self.notes_dir.rglob("*.md"), *self.notes_dir.rglob("*.txt")]):
            name = path.relative_to(self.notes_dir).as_posix()
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                # Lines about living people never reach the model.
                if line.strip() and not line.startswith("#") and "[living]" not in line.lower():
                    yield f"{name}:{number}", line.strip()

    # --- writing to the case -------------------------------------------------
    def add_claim(self, text: str) -> dict:
        for claim_id, known in self.claims.items():
            if flat(known) == flat(text):
                return {"claim_id": claim_id, "note": "Already in the case."}
        claim_id = f"C{len(self.claims) + 1}"
        self.claims[claim_id] = text
        return {"claim_id": claim_id}

    def add_evidence(self, claim_id: str, stance: str, source: str, quote: str, kind: str,
                     origin: str, matched_details: list) -> dict:
        if claim_id not in self.claims:
            raise ToolError(f"Unknown claim {claim_id}. Create it with add_claim.")
        if stance not in STANCES or kind not in RECORDS + LEADS:
            raise ToolError(f"stance: {STANCES}; kind: {RECORDS + LEADS}")
        if not quote.strip() or not origin.strip():
            raise ToolError("quote and origin are required.")
        if source.startswith("http"):
            if source not in self.seen_urls:
                raise ToolError("This URL did not appear in the search results of this run.")
            kind = "web_page"  # the original was not inspected, so it stays a lead
        else:
            line = dict(self.note_lines()).get(source)
            if line is None:
                raise ToolError(f"No such note: {source}. Use the source returned by search_notes.")
            if flat(quote) not in flat(line):
                raise ToolError("The quote is not in that note. Copy the exact words.")
            for item in self.evidence:
                if item["source"] == source and flat(item["origin"]) != flat(origin):
                    raise ToolError(f"This note already has the origin '{item['origin']}'. Use it again.")
        if stance == "supports" and len({flat(d) for d in matched_details if d.strip()}) < 2:
            raise ToolError("A matching name is not enough. Give two more matching details "
                            "(place, date, age, parent, spouse), or do not use this as support.")
        self.evidence.append({"id": f"E{len(self.evidence) + 1}", "claim_id": claim_id, "stance": stance,
                              "source": source, "quote": quote, "kind": kind, "origin": origin,
                              "matched_details": matched_details})
        return {"evidence_id": self.evidence[-1]["id"], "claim_status": self.status(claim_id)}

    # --- judging -------------------------------------------------------------
    def status(self, claim_id: str) -> str:
        items = [e for e in self.evidence if e["claim_id"] == claim_id and e["kind"] in RECORDS]
        supports = {flat(e["origin"]) for e in items if e["stance"] == "supports"}
        if any(e["stance"] == "contradicts" for e in items):
            result = "disputed"
        elif len(supports) >= 2:
            result = "corroborated"
        elif supports:
            result = "single-source"
        else:
            result = "lead-only"
        # The sceptic can lower trust in a claim but can never raise it.
        if result == "corroborated" and self.reviews.get(claim_id, {}).get("verdict") == "challenge":
            result = "needs-review"
        return result

    def view(self) -> dict:
        return {"claims": [{"claim_id": c, "claim": text, "status": self.status(c),
                            "evidence": [e for e in self.evidence if e["claim_id"] == c]}
                           for c, text in self.claims.items()]}

    # --- memory --------------------------------------------------------------
    def save(self, path: Path):
        path.write_text(json.dumps({"claims": self.claims, "evidence": self.evidence,
                                    "searches": self.searches, "reviews": self.reviews},
                                   ensure_ascii=False, indent=2), encoding="utf-8")

    def load(self, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.claims, self.evidence = data["claims"], data["evidence"]
        self.searches, self.reviews = data["searches"], data["reviews"]
        self.seen_urls = {e["source"] for e in self.evidence if e["source"].startswith("http")}

    def report(self, question: str, result: dict) -> str:
        out = [f"# {question}", "", result["answer"], "", "## Claims"]
        for c in self.view()["claims"]:
            out += ["", f"### {c['claim_id']}. {c['claim']}", "", f"Status: **{c['status']}**", ""]
            out += [f"- {e['id']} {e['stance']}, {e['kind']}, origin: {e['origin']}. "
                    f"\"{e['quote']}\" ({e['source']})" for e in c["evidence"]] or ["- No evidence yet"]
            review = self.reviews.get(c["claim_id"])
            if review:
                out += ["", f"Sceptic: {review['verdict']}. {review['reason']}"]
        out += ["", "## Next steps", ""] + [f"- {step}" for step in result["next_steps"]]
        out += ["", "## Search log", ""] + [f"- {s['where']}: {s['query']} ({s['hits']})" for s in self.searches]
        return "\n".join(out) + "\n"
