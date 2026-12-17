"""Prints what every check says about every applicant. Run: python try_checks.py"""
from checks import SCHEMAS, run_check, validate
from seed import APPLICANTS

for applicant_id, name, *_ in APPLICANTS:
    print(f"\n{applicant_id} {name}")
    for source in SCHEMAS:
        r = run_check(source, applicant_id)
        print(f"  {source:17} {r['status']:10} {r['data'] or r['note']}")

# Bad data must be rejected, not passed on to the model.
bad = {"document_authentic": True, "face_match_score": 7.5, "name_on_document": "x"}
assert validate("document", bad), "out-of-range score was accepted"
assert run_check("address_device", "A006")["status"] == "error"
assert run_check("identity_history", "A003")["status"] == "not_found"
print("\nAll assertions passed.")
