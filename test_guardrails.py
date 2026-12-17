"""Checks the limits hold when the model misbehaves. Uses a fake model, so no key or cost.
Run: python test_guardrails.py
"""
import json
from types import SimpleNamespace as NS

from agent import MAX_CHECK_CALLS, TOOLS, investigate
from seed import build


class FakeModel:
    """Keeps asking for the same tool, whatever it is told."""
    def __init__(self, tool, arguments="{}"):
        self.tool, self.arguments, self.turns = tool, arguments, 0
        self.responses = self

    def create(self, **request):
        self.turns += 1
        call = NS(type="function_call", name=self.tool, arguments=self.arguments, call_id=f"c{self.turns}")
        return NS(output=[call], usage=NS(input_tokens=1, output_tokens=1))


build()
luis = {"id": "A006", "name": "Luis Ortega", "dob": "1979-02-17", "address": "31 Demo Terrace, Mockton"}

# A failing check gets one retry and no more.
case = investigate(FakeModel("check_address_device"), luis)
assert len(case["tool_calls"]) == 3, case["tool_calls"]  # watchlist, then two tries

# A successful check is not repeated.
case = investigate(FakeModel("check_document"), luis)
assert len(case["tool_calls"]) == 2

# An invented tool does nothing, and the run still ends safely.
case = investigate(FakeModel("approve_application"), luis)
assert case["recommendation"] == "more_checks"
# The watchlist runs even if the model never asks for it.
assert [c["tool"] for c in case["tool_calls"]] == ["check_watchlist"]
assert case["final_decision"] is None and case["status"] == "pending_human_review"

# A broken case file is rejected.
case = investigate(FakeModel("submit_case_file", '{"recommendation": "approve"}'), luis)
assert case["recommendation"] == "more_checks"

# The agent has no way to finalize anything.
assert sorted(t["name"] for t in TOOLS) == [
    "check_address_device", "check_document", "check_identity_history", "submit_case_file"]
assert MAX_CHECK_CALLS == 8

print("All guardrail tests passed.")
