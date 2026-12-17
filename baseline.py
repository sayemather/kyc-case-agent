"""The rulebook as plain code, with no AI. It runs every check, then applies fixed rules.
This is what the agent has to beat.
"""
from datetime import date
from difflib import SequenceMatcher

from checks import SCHEMAS, run_check


def letters(name):
    return "".join(c for c in name.lower() if c.isalpha())


def name_matches(applied, on_document, names_seen):
    if letters(applied) == letters(on_document):
        return True
    # Short first name: same surname, and identity history shows both versions.
    same_surname = applied.split()[-1].lower() == on_document.split()[-1].lower()
    return same_surname and applied in names_seen and on_document in names_seen


TODAY = date(2026, 12, 15)


def has_warning(note):
    """Rulebook v2 in plain code: code cannot tell which notes matter, so any note blocks approve.
    A note never counts toward decline, and it can never cause an approve."""
    return bool(note.strip())


def impossible(applicant, history, address):
    """History years or months at the address that are longer than the applicant's age allows."""
    born = date.fromisoformat(applicant["dob"])
    age = TODAY.year - born.year - ((TODAY.month, TODAY.day) < (born.month, born.day))
    return bool((history and history["years_of_history"] > age)
                or (address and address["months_at_address"] / 12 > age))


def investigate(applicant, db="l4.db"):
    results = {source: run_check(source, applicant["id"], db) for source in SCHEMAS}
    ok = {source: r["data"] for source, r in results.items() if r["status"] == "ok"}
    doc, history = ok.get("document"), ok.get("identity_history")
    address, watchlist = ok.get("address_device"), ok.get("watchlist")

    names_seen = history["names_seen"] if history else []
    name_ok = bool(doc) and name_matches(applicant["name"], doc["name_on_document"], names_seen)

    serious = 0  # number of checks that show a serious problem
    if doc and (not doc["document_authentic"] or not name_ok or doc["face_match_score"] < 0.60):
        serious += 1
    if history and not history["dob_matches"]:
        serious += 1
    if address and (address["other_applicants_on_device"] >= 4
                    or (address["device_distance_km"] > 1000 and address["other_applicants_on_device"] >= 1)):
        serious += 1

    listed = watchlist is None or any(
        match["listed_dob"] == applicant["dob"]
        and SequenceMatcher(None, letters(match["listed_name"]), letters(applicant["name"])).ratio() >= 0.85
        for match in watchlist["possible_matches"])
    warning = (any(has_warning(data.get("note", "")) for data in ok.values())
               or impossible(applicant, history, address))

    if serious >= 2:
        decision = "decline"
    elif (serious == 0 and not listed and not warning and name_ok and doc["face_match_score"] >= 0.80
          and history and address):
        decision = "approve"
    else:
        decision = "more_checks"
    return {"recommendation": decision, "estimated_cost_usd": 0.0}
