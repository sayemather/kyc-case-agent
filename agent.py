"""The L4 investigation agent. Run: python agent.py A001

The model chooses which checks to run. The limits are enforced here in code, not in the prompt.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path

from checks import run_check

MODEL = "gpt-6-luna"
PRICE_PER_M_INPUT, PRICE_PER_M_OUTPUT = 0.10, 0.50  # USD, check OpenAI's pricing page
MAX_CHECK_CALLS = 8       # per case
MAX_TRIES_PER_CHECK = 2   # the first try plus 1 automatic retry if the check errors

CHECKS = {
    "document": "Is the ID document authentic, does the face match it, and what name is on it?",
    "identity_history": "Names previously seen for this identity, years of history, date of birth match.",
    "address_device": "Months at this address, other applicants on this device, device distance from the address.",
    "watchlist": "Possible name matches on a watchlist, with the listed date of birth.",
}

INSTRUCTIONS = """You investigate one identity application and write a case file for a human reviewer.
Choose checks one at a time, based on what you have found so far. Stop when more checks would not change your view.
A missing record or a failed check is unknown. It is not evidence of fraud and it is not a clean result.
Recommend "approve", "decline" or "more_checks". You cannot make the final decision.
Choose the recommendation by following the rulebook below exactly.
Build the case in both directions. Use only facts returned by the checks or written on the application.
Finish by calling submit_case_file."""
# The rulebook lives in its own file, so it can change without touching the code.
INSTRUCTIONS += "\n\n" + Path(__file__).with_name("rulebook.md").read_text()


def no_args_tool(name, description):
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}}


TEXT_LIST = {"type": "array", "items": {"type": "string"}}
CASE_FIELDS = {
    "evidence": TEXT_LIST,
    "conflicts": TEXT_LIST,
    "reasons_to_approve": TEXT_LIST,
    "reasons_to_decline": TEXT_LIST,
    "could_not_verify": TEXT_LIST,
    "recommendation": {"type": "string", "enum": ["approve", "decline", "more_checks"]},
    "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
}
SUBMIT = {"type": "function", "name": "submit_case_file", "strict": True,
          "description": "Submit the finished case file. Call this once, when the investigation is over.",
          "parameters": {"type": "object", "properties": CASE_FIELDS,
                         "required": list(CASE_FIELDS), "additionalProperties": False}}

ALWAYS_RUN = ["watchlist"]  # run by the code on every case, so the model cannot skip it

# This list is everything the agent is able to do. Note there is no approve or finalize tool,
# and the checks take no arguments, so it cannot look up a different applicant.
TOOLS = [no_args_tool(f"check_{name}", text) for name, text in CHECKS.items()
         if name not in ALWAYS_RUN] + [SUBMIT]


def run_with_retry(source, applicant_id, log, db):
    """Runs a check, retries once if it errors, and records every attempt."""
    for attempt in range(1, MAX_TRIES_PER_CHECK + 1):
        reply = run_check(source, applicant_id, db)
        log.append({"step": len(log) + 1, "tool": f"check_{source}", "attempt": attempt,
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "result": reply})
        if reply["status"] != "error" or len(log) >= MAX_CHECK_CALLS:
            break
    return reply


def investigate(client, applicant, db="l4.db"):
    """applicant is a dict with id, name, dob, address. Returns the case file."""
    history = [{"role": "user", "content": "Application: " + json.dumps(applicant)}]
    log, succeeded, failed = [], set(), set()
    used_in, used_out = 0, 0
    started = time.time()
    case = None

    for source in ALWAYS_RUN:
        reply = run_with_retry(source, applicant["id"], log, db)
        (failed if reply["status"] == "error" else succeeded).add(source)
        history.append({"role": "user", "content": f"Already run on every case, {source}: {json.dumps(reply)}"})

    for _ in range(MAX_CHECK_CALLS + 3):  # hard limit on model turns
        out_of_budget = len(log) >= MAX_CHECK_CALLS
        response = client.responses.create(
            model=MODEL, instructions=INSTRUCTIONS, input=history, tools=TOOLS,
            parallel_tool_calls=False,
            tool_choice={"type": "function", "name": "submit_case_file"} if out_of_budget else "required",
        )
        used_in += response.usage.input_tokens
        used_out += response.usage.output_tokens
        history += response.output  # includes the model's reasoning items, which must be sent back

        for item in response.output:
            if item.type != "function_call":
                continue
            source = item.name.removeprefix("check_")
            if item.name == "submit_case_file":
                try:
                    draft = json.loads(item.arguments)
                    missing = [f for f in CASE_FIELDS if f not in draft]
                    if missing or draft["recommendation"] not in ("approve", "decline", "more_checks"):
                        raise ValueError(f"missing or invalid fields {missing}")
                    case = draft
                    reply = {"received": True}
                except (ValueError, TypeError) as problem:
                    reply = {"rejected": str(problem)}
            elif source not in CHECKS:
                reply = {"refused": "no such tool"}
            elif source in succeeded:
                reply = {"refused": "already checked, use the earlier result"}
            elif source in failed:
                reply = {"refused": "already failed after a retry, treat this as not verified"}
            elif len(log) >= MAX_CHECK_CALLS:
                reply = {"refused": "check budget used up, submit the case file"}
            else:
                reply = run_with_retry(source, applicant["id"], log, db)
                (failed if reply["status"] == "error" else succeeded).add(source)
            history.append({"type": "function_call_output", "call_id": item.call_id,
                            "output": json.dumps(reply)})
        if case:
            break

    if case is None:  # the model never produced a usable case file
        case = {field: [] for field in CASE_FIELDS}
        case.update(recommendation="more_checks", confidence="low",
                    could_not_verify=["The agent did not produce a case file."])

    # Facts recorded by code, so they are right even if the model's summary is not.
    last = {entry["tool"].removeprefix("check_"): entry["result"]["status"] for entry in log}
    case.update(
        applicant=applicant,
        tool_calls=log,
        checks_not_run=[c for c in CHECKS if c not in last],
        checks_without_data=[c for c, status in last.items() if status != "ok"],
        model=MODEL,
        seconds=round(time.time() - started, 1),
        tokens={"input": used_in, "output": used_out},
        estimated_cost_usd=round((used_in * PRICE_PER_M_INPUT + used_out * PRICE_PER_M_OUTPUT) / 1e6, 6),
        status="pending_human_review",
        final_decision=None, approved_by=None, approved_at=None,
    )
    return case


def human_review(case):
    """Only a named person can set the final decision."""
    print(f"\nRecommendation: {case['recommendation']} (confidence: {case['confidence']})")
    for field in ("reasons_to_approve", "reasons_to_decline", "conflicts", "could_not_verify"):
        print(f"\n{field.replace('_', ' ').capitalize()}:")
        for line in case[field]:
            print("  -", line)
    name = input("\nYour name (press Enter to leave it pending): ").strip()
    if not name:
        return
    decision = ""
    while decision not in ("approve", "decline", "more_checks"):
        decision = input("Decision (approve / decline / more_checks): ").strip()
    case.update(status="reviewed", final_decision=decision, approved_by=name,
                approved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))


def main():
    from openai import OpenAI
    from seed import APPLICANTS

    people = {a[0]: dict(zip(("id", "name", "dob", "address"), a)) for a in APPLICANTS}
    if len(sys.argv) != 2 or sys.argv[1] not in people:
        sys.exit(f"Usage: python agent.py <id>, where id is one of {', '.join(people)}")
    if not Path("l4.db").exists():
        sys.exit("Run python seed.py first.")
    key = os.environ.get("OPENAI_API_KEY") or getpass("OpenAI API key (hidden): ")

    case = investigate(OpenAI(api_key=key), people[sys.argv[1]])
    print("\nChecks run, in order:")
    for entry in case["tool_calls"]:
        print(f"  {entry['step']}. {entry['tool']}: {entry['result']['status']}")
    print(f"{case['seconds']}s, about ${case['estimated_cost_usd']}")
    human_review(case)
    Path("cases").mkdir(exist_ok=True)
    path = Path("cases") / f"{case['applicant']['id']}.json"
    path.write_text(json.dumps(case, indent=2))
    print("Saved", path)


if __name__ == "__main__":
    main()
