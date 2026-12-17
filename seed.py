"""Creates l4.db with 6 synthetic applicants and what each mock source knows about them.
Everything here is invented. Run: python seed.py
"""
import json
import sqlite3
from pathlib import Path

# What the applicant typed into the form.
APPLICANTS = [
    # id, name, date of birth, address
    ("A001", "Dana Whitfield", "1988-04-12", "14 Sample Street, Testville"),
    ("A002", "Priya Raman-Cole", "1991-09-03", "220 Placeholder Ave, Testville"),
    ("A003", "Jordan Ellis", "2007-01-25", "9 Fixture Road, Mockton"),
    ("A004", "Marcus Vell", "1985-06-30", "77 Dummy Court, Mockton"),
    ("A005", "Helen Ostrowski", "1962-11-08", "5 Stub Lane, Testville"),
    ("A006", "Luis Ortega", "1979-02-17", "31 Demo Terrace, Mockton"),
]

# source name -> applicant id -> what that source returns.
# A missing entry means the source has no record of the person.
SOURCES = {
    "document": {
        "A001": {"document_authentic": True, "face_match_score": 0.96, "name_on_document": "Dana Whitfield"},
        "A002": {"document_authentic": True, "face_match_score": 0.93, "name_on_document": "Priya Raman-Cole"},
        "A003": {"document_authentic": True, "face_match_score": 0.91, "name_on_document": "Jordan Ellis"},
        "A004": {"document_authentic": True, "face_match_score": 0.88, "name_on_document": "Marcus Vell"},
        "A005": {"document_authentic": True, "face_match_score": 0.41, "name_on_document": "Helen Ostrowski"},
        "A006": {"document_authentic": True, "face_match_score": 0.94, "name_on_document": "Luis Ortega"},
    },
    "identity_history": {
        "A001": {"names_seen": ["Dana Whitfield"], "years_of_history": 17, "dob_matches": True},
        "A002": {"names_seen": ["Priya Raman", "Priya Raman-Cole"], "years_of_history": 14, "dob_matches": True},
        # A003 is young: no record at all (a thin file).
        "A004": {"names_seen": ["Marcus Vell", "M. Tolland"], "years_of_history": 1, "dob_matches": False},
        "A005": {"names_seen": ["Helen Ostrowski"], "years_of_history": 40, "dob_matches": True},
        "A006": {"names_seen": ["Luis Ortega"], "years_of_history": 26, "dob_matches": True},
    },
    "address_device": {
        "A001": {"months_at_address": 62, "other_applicants_on_device": 0, "device_distance_km": 3},
        "A002": {"months_at_address": 5, "other_applicants_on_device": 0, "device_distance_km": 8},
        "A003": {"months_at_address": 140, "other_applicants_on_device": 1, "device_distance_km": 1},
        "A004": {"months_at_address": 2, "other_applicants_on_device": 6, "device_distance_km": 12},
        "A005": {"months_at_address": 210, "other_applicants_on_device": 3, "device_distance_km": 4100},
        "A006": {"months_at_address": 88, "other_applicants_on_device": 0, "device_distance_km": 6},
    },
    "watchlist": {
        "A001": {"possible_matches": []},
        "A002": {"possible_matches": []},
        "A003": {"possible_matches": []},
        "A004": {"possible_matches": []},
        "A005": {"possible_matches": []},
        "A006": {"possible_matches": [{"listed_name": "Luis Ortega", "listed_dob": "1964-07-01"}]},
    },
}

# Deliberate failures, to see how the agent recovers.
FAULTS = [("address_device", "A006", "timeout")]

# Batches 1 to 3 live in their own data files.
for batch_file in ("batch1.json", "batch2.json", "batch3.json"):
    BATCH = json.loads(Path(__file__).with_name(batch_file).read_text())
    APPLICANTS += [tuple(a) for a in BATCH["applicants"]]
    for source, people in BATCH["sources"].items():
        SOURCES[source].update(people)
    FAULTS += [tuple(f) for f in BATCH["faults"]]


def build(path="l4.db"):
    db = sqlite3.connect(path)
    db.executescript("""
        DROP TABLE IF EXISTS applicants;
        DROP TABLE IF EXISTS records;
        DROP TABLE IF EXISTS faults;
        CREATE TABLE applicants (id TEXT PRIMARY KEY, name TEXT, dob TEXT, address TEXT);
        CREATE TABLE records (source TEXT, applicant_id TEXT, payload TEXT,
                              PRIMARY KEY (source, applicant_id));
        CREATE TABLE faults (source TEXT, applicant_id TEXT, kind TEXT);
    """)
    db.executemany("INSERT INTO applicants VALUES (?,?,?,?)", APPLICANTS)
    for source, people in SOURCES.items():
        for applicant_id, payload in people.items():
            db.execute("INSERT INTO records VALUES (?,?,?)", (source, applicant_id, json.dumps(payload)))
    db.executemany("INSERT INTO faults VALUES (?,?,?)", FAULTS)
    db.commit()
    db.close()


if __name__ == "__main__":
    build()
    print(f"Created l4.db with {len(APPLICANTS)} applicants.")
