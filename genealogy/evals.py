"""Check the agent on the fictional family. Usage: python -m genealogy.evals"""
from __future__ import annotations

import json

from genealogy.agent import HERE, MODEL, research
from genealogy.case import Case


def main():
    import anthropic
    client = anthropic.Anthropic()
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    passed = 0
    for item in cases:
        try:
            got = research(client, item["question"], Case(HERE / "sample_notes"), verbose=False).status
        except RuntimeError as exc:
            got = str(exc)
        ok = got in item["status"]
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {item['id']:<16} expected: {'/'.join(item['status']):<22} got: {got}")
    print(f"\n{MODEL}: {passed}/{len(cases)} passed")


if __name__ == "__main__":
    main()
