"""Run every case and compare with the expected decision. Usage: python -m advisor.evals"""
from __future__ import annotations

import json
from pathlib import Path

from advisor.agent import MODEL, advise


def check(case: dict, output: dict) -> dict:
    return {"decision": output["decision"] in case["decision"],
            "capability": output["capability_id"] == case["capability"]}


def main():
    import anthropic
    client = anthropic.Anthropic()
    cases = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
    passed = total_rejected = 0
    for case in cases:
        try:
            result = advise(client, case["request"], verbose=False)
            output = result.output
            # A right answer after many rejected calls is still a problem worth seeing.
            rejected = sum(entry["kind"] == "error" for entry in result.trace)
            checks = check(case, output)
            ok, got = all(checks.values()), f"{output['decision']} {output['capability_id']}"
        except RuntimeError as exc:
            ok, got, rejected = False, str(exc), 0
        passed += ok
        total_rejected += rejected
        want = f"{'/'.join(case['decision'])} {case['capability']}"
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']:<20} expected: {want:<24} got: {got:<24} rejected calls: {rejected}")
    print(f"\n{MODEL}: {passed}/{len(cases)} passed, {total_rejected} rejected calls")


if __name__ == "__main__":
    main()
