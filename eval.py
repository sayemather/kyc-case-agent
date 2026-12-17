"""Runs the agent on every labeled case and scores it. Run: python eval.py
Run: python eval.py --baseline   to score the fixed-rules version instead (free, no key).
Run: python eval.py --repeat 3   to run the agent 3 times and show which cases change between runs.
Each run is saved in results/, and compared with the run before it of the same kind.
"""
import csv
import json
import os
import sys
from functools import partial
from datetime import datetime
from getpass import getpass
from pathlib import Path

import agent
import baseline
from seed import APPLICANTS, build


def score(rows):
    fraud = [r for r in rows if r["is_fraud"] == "yes"]
    good = [r for r in rows if r["is_fraud"] == "no"]
    return [
        f"Matched your labels:           {sum(r['got'] == r['expected'] for r in rows)} of {len(rows)}",
        f"Fraud approved (bad):          {sum(r['got'] == 'approve' for r in fraud)} of {len(fraud)}",
        f"Honest declined (bad):         {sum(r['got'] == 'decline' for r in good)} of {len(good)}",
        f"Friction (honest not approved): {sum(r['got'] != 'approve' for r in good)} of {len(good)}",
    ]


def by_batch(rows):
    lines = []
    for prefix, name in (("A", "first six"), ("B", "batch 1"), ("C", "batch 2"), ("D", "batch 3")):
        part = [r for r in rows if r["id"].startswith(prefix)]
        if part:
            lines.append(f"  {name:10} {sum(r['got'] == r['expected'] for r in part)} of {len(part)}")
    return lines


def load():
    build()
    people = {a[0]: dict(zip(("id", "name", "dob", "address"), a)) for a in APPLICANTS}
    with open("labels.csv") as f:
        labels = list(csv.DictReader(f))
    return people, labels


def run_all(investigate, people, labels):
    rows = []
    for label in labels:
        case_id = label["applicant_id"]
        case = investigate(people[case_id])
        rows.append({"id": case_id, "is_fraud": label["is_fraud"], "expected": label["expected_action"],
                     "got": case["recommendation"], "case": case})
        mark = "ok" if case["recommendation"] == label["expected_action"] else "MISS"
        print(f"{case_id}  expected {label['expected_action']:12} got {case['recommendation']:12} {mark}")
    return rows


def save(rows, kind):
    folder = Path("results")
    folder.mkdir(exist_ok=True)
    path = folder / f"{kind}_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
    path.write_text(json.dumps(rows, indent=2))
    return path


def main(investigate, kind):
    people, labels = load()
    folder = Path("results")
    folder.mkdir(exist_ok=True)
    earlier = sorted(folder.glob(f"{kind}_*.json"))
    previous = {r["id"]: r for r in json.loads(earlier[-1].read_text())} if earlier else {}

    rows = run_all(investigate, people, labels)
    path = save(rows, kind)
    print()
    print("\n".join(score(rows)))
    print("By batch:")
    print("\n".join(by_batch(rows)))
    print(f"Cost: about ${sum(r['case']['estimated_cost_usd'] for r in rows):.4f}")
    worse = [r["id"] for r in rows
             if r["id"] in previous and previous[r["id"]]["got"] == r["expected"] != r["got"]]
    if previous:
        print("Got worse since the last run:", ", ".join(worse) or "none")
    print("Saved", path)


def repeat(investigate, times):
    people, labels = load()
    all_runs = []
    for n in range(1, times + 1):
        print(f"--- Run {n} of {times} ---")
        rows = run_all(investigate, people, labels)
        print("Saved", save(rows, "run"))
        all_runs.append(rows)

    print()
    print(f"=== {times} runs compared ===")
    for n, rows in enumerate(all_runs, 1):
        print(f"Run {n}: " + " | ".join(line.split(":")[0].strip() + " " + line.split(":")[1].strip()
                                        for line in score(rows)))
    changed = []
    for i, label in enumerate(labels):
        answers = [rows[i]["got"] for rows in all_runs]
        if len(set(answers)) > 1:
            changed.append((label["applicant_id"], label["expected_action"], answers))
    print()
    print(f"Same answer in every run: {len(labels) - len(changed)} of {len(labels)} cases")
    for case_id, expected, answers in changed:
        print(f"  {case_id}  expected {expected:12} runs: {', '.join(answers)}")
    always_right = sum(all(rows[i]["got"] == l["expected_action"] for rows in all_runs)
                       for i, l in enumerate(labels))
    print(f"Matched your label in every run: {always_right} of {len(labels)}")
    fraud_ids = [i for i, l in enumerate(labels) if l["is_fraud"] == "yes"]
    ever = [labels[i]["applicant_id"] for i in fraud_ids
            if any(rows[i]["got"] == "approve" for rows in all_runs)]
    print(f"Fraud cases approved in at least one run: {len(ever)} of {len(fraud_ids)}"
          + (f" ({', '.join(ever)})" if ever else ""))
    cost = sum(r["case"]["estimated_cost_usd"] for rows in all_runs for r in rows)
    print(f"Total cost: about ${cost:.4f}")


if __name__ == "__main__":
    if not Path("labels.csv").exists():
        sys.exit("labels.csv is missing.")
    if "--baseline" in sys.argv:
        main(baseline.investigate, "baseline")
    else:
        from openai import OpenAI
        key = os.environ.get("OPENAI_API_KEY") or getpass("OpenAI API key (hidden): ")
        investigate = partial(agent.investigate, OpenAI(api_key=key))
        if "--repeat" in sys.argv:
            repeat(investigate, int(sys.argv[sys.argv.index("--repeat") + 1]))
        else:
            main(investigate, "run")
