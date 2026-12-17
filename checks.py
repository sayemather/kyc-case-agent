"""The four mock checks. These are the only things the agent will be allowed to call.

Every check returns the same shape:
    {"check": name, "status": "ok" | "not_found" | "error", "data": {...} or None, "note": text}
"not_found" (no record) and "error" (the check broke) mean different things.
"""
import json
import sqlite3

# The fields each source must return, and their types. Anything else is bad data.
SCHEMAS = {
    "document": {"document_authentic": bool, "face_match_score": float, "name_on_document": str},
    "identity_history": {"names_seen": list, "years_of_history": int, "dob_matches": bool},
    "address_device": {"months_at_address": int, "other_applicants_on_device": int, "device_distance_km": int},
    "watchlist": {"possible_matches": list},
}

# Plausibility limits (lowest, highest) for numbers.
RANGES = {
    "face_match_score": (0.0, 1.0),
    "years_of_history": (0, 100),
    "months_at_address": (0, 1200),
    "other_applicants_on_device": (0, 10_000),
    "device_distance_km": (0, 20_100),
}


def validate(source, data):
    """Returns a description of the first problem, or None if the data is fine."""
    schema = SCHEMAS[source]
    if "note" in data and type(data["note"]) is not str:  # an optional free-text remark
        return "note should be text"
    if set(data) - {"note"} != set(schema):
        return f"unexpected fields: {sorted(data)}"
    for field, kind in schema.items():
        value = data[field]
        # type() rather than isinstance(), so True is not accepted as a number
        if type(value) is not kind:
            return f"{field} should be {kind.__name__}, got {value!r}"
        if field in RANGES:
            low, high = RANGES[field]
            if not low <= value <= high:
                return f"{field}={value} is outside {low} to {high}"
    return None


def run_check(source, applicant_id, path="l4.db"):
    def result(status, data=None, note=""):
        return {"check": source, "status": status, "data": data, "note": note}

    if source not in SCHEMAS:
        return result("error", note="unknown check")

    db = sqlite3.connect(path)
    try:
        fault = db.execute("SELECT kind FROM faults WHERE source=? AND applicant_id=?",
                           (source, applicant_id)).fetchone()
        if fault:
            return result("error", note=f"source failed: {fault[0]}")
        row = db.execute("SELECT payload FROM records WHERE source=? AND applicant_id=?",
                         (source, applicant_id)).fetchone()
    finally:
        db.close()

    if row is None:
        return result("not_found", note="source has no record of this applicant")
    data = json.loads(row[0])
    problem = validate(source, data)
    if problem:
        return result("error", note=f"bad data: {problem}")
    return result("ok", data=data)
