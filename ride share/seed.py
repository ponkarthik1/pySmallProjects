#!/usr/bin/env python3
"""
seed.py
Populates the rideshare_test database with a realistic test scenario.

Scenario: A cardiology CPD day at Manchester Royal Infirmary.
Delegates are drawn from across the North West and Yorkshire.
Mix of drivers, passengers, and 'either' — varied departure windows
and flexibility radii to exercise all matching paths.
"""

import sys
import mysql.connector
from dotenv import load_dotenv
import os

load_dotenv()

DELEGATES = [
    # (name, email, postcode, role, depart_from, depart_to, flexibility_km, seats, comments)
    # -- Drivers --
    ("Dr Sarah Patel",      "sarah.patel@nhs.net",      "SK1 1AA",  "driver",    "07:30", "08:00", 10, 3, "Happy to pick up en route via A6"),
    ("Dr James Thornton",   "j.thornton@nhs.net",       "WA3 1AA",  "driver",    "07:45", "08:15", 15, 2, "Can collect from Warrington station"),
    ("Dr Priya Mehta",      "p.mehta@nhs.net",          "OL1 1AA",  "driver",    "08:00", "08:30", 10, 2, "Prefer motorway route"),
    ("Dr Robert Hughes",    "r.hughes@nhs.net",         "BD1 1AA",  "driver",    "06:30", "07:00",  5, 1, "Early start, limited flexibility"),
    ("Dr Fiona Mackenzie",  "f.mackenzie@nhs.net",      "SK8 1AA",  "driver",    "07:30", "08:00", 12, 3, "Can take a slight detour"),

    # -- Passengers --
    ("Dr Ahmed Hassan",     "a.hassan@nhs.net",         "SK3 9AA",  "passenger", "07:30", "08:30", 15, None, "Near Stockport town centre"),
    ("Dr Lisa Chan",        "l.chan@nhs.net",            "WA4 1AA",  "passenger", "07:45", "08:45", 10, None, "Can get to Warrington easily"),
    ("Dr Mark Wilson",      "m.wilson@nhs.net",         "OL2 5AA",  "passenger", "08:00", "09:00",  8, None, "Oldham area"),
    ("Dr Nina Sharma",      "n.sharma@nhs.net",         "SK5 7AA",  "passenger", "07:15", "08:15", 10, None, "Happy to walk to a pickup point"),
    ("Dr Tom Bradley",      "t.bradley@nhs.net",        "LS1 1AA",  "passenger", "06:00", "07:00",  5, None, "Leeds — early departure needed"),

    # -- Either --
    ("Dr Claire Foster",    "c.foster@nhs.net",         "SK6 2AA",  "either",    "07:30", "08:30", 12, 2, "Have car but happy as passenger too"),
    ("Dr Raj Patel",        "raj.patel@nhs.net",        "M34 1AA",  "either",    "07:45", "08:30", 10, 1, "Droylsden area, flexible"),
    ("Dr Helen Moore",      "h.moore@nhs.net",          "CW1 2AA",  "either",    "07:00", "07:45",  8, 2, "Crewe — heading north"),
]

# Event: Cardiology CPD Day, Manchester Royal Infirmary
EVENT = {
    "name":       "Cardiology CPD Day 2025",
    "venue_name": "Manchester Royal Infirmary",
    "postcode":   "M13 9WL",
    "event_date": "2025-09-15",
}


def seed():
    conn = mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", 3306)),
        database=os.getenv("DB_NAME", "rideshare_test"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
    )
    cur = conn.cursor()

    # Clear existing test data
    cur.execute("DELETE FROM rideshare_matches")
    cur.execute("DELETE FROM rideshare_requests")
    cur.execute("DELETE FROM events")
    conn.commit()

    # Insert event
    cur.execute(
        """
        INSERT INTO events (name, venue_name, postcode, event_date)
        VALUES (%s, %s, %s, %s)
        """,
        (EVENT["name"], EVENT["venue_name"], EVENT["postcode"], EVENT["event_date"])
    )
    event_id = cur.lastrowid
    conn.commit()
    print(f"Inserted event id={event_id}: {EVENT['name']}")

    # Insert delegates
    for (name, email, postcode, role, d_from, d_to, flex_km, seats, comments) in DELEGATES:
        cur.execute(
            """
            INSERT INTO rideshare_requests
                (event_id, delegate_name, email, postcode, role,
                 depart_from, depart_to, flexibility_km, seats_available, comments)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (event_id, name, email, postcode, role, d_from, d_to, flex_km, seats, comments)
        )

    conn.commit()
    cur.close()
    conn.close()
    print(f"Inserted {len(DELEGATES)} delegates.")
    print(f"\nNow run:")
    print(f"  pipenv run python run_matcher.py --event-id {event_id} --dry-run --verbose")


if __name__ == "__main__":
    seed()
