"""Recompute the agent-in-the-loop search scores from the saved files in docs/agent-search-test/.

    .venv/bin/python scripts/score_agent_search.py
A request counts as right when the agent's answer equals the key (the tool the request was written for).
"""

import json
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "docs" / "agent-search-test"


def score(key_file: Path, batches: list[Path], answers: list[Path]) -> tuple[int, int]:
    key = json.loads(key_file.read_text())
    right = total = 0
    for batch, ans in zip(batches, answers):
        a = json.loads(ans.read_text())
        for item in json.loads(batch.read_text()):
            total += 1
            right += a.get(item["id"]) == key[item["id"]]
    return right, total


runs = []
r1 = D / "r1"
runs.append(("1", r1 / "answer_key.json", sorted(r1.glob("batch*.json")), sorted(r1.glob("answers*.json"))))
for r in range(2, 12):
    d = D / f"r{r}"
    key = d / f"r{r}_key.json"
    batches = sorted(d.glob(f"r{r}_batch*.json"))
    if r == 10:
        for tag, label in (("o", "10a Opus"), ("s", "10b Sonnet")):
            runs.append((label, key, batches, sorted(d.glob(f"r10{tag}_answers*.json"))))
    else:
        runs.append((str(r), key, batches, sorted(d.glob(f"r{r}_answers*.json"))))

for label, key, batches, answers in runs:
    assert len(batches) == len(answers) == 6, (label, len(batches), len(answers))
    right, total = score(key, batches, answers)
    print(f"round {label:>10}: {right}/{total} ({100 * right / total:.1f}%)")
