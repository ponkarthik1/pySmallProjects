"""
db.py
MySQL database layer.
Loads delegates and venues, geocodes any unresolved postcodes,
and writes match results back.
"""

import os
import logging
from datetime import time as dtime
from typing import List, Optional, Tuple

import mysql.connector
from dotenv import load_dotenv

from geocode import geocode_bulk
from matcher import Delegate, Venue, MatchCandidate

load_dotenv()
logger = logging.getLogger(__name__)


def get_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", 3306)),
        database=os.getenv("DB_NAME", "rideshare_test"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
    )


def load_venue(event_id: int) -> Optional[Venue]:
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT name, postcode, lat, lng FROM events WHERE id = %s",
        (event_id,)
    )
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        logger.error(f"Event {event_id} not found")
        return None

    if row["lat"] is None:
        logger.info(f"Geocoding venue postcode {row['postcode']}")
        from geocode import geocode_single
        coords = geocode_single(row["postcode"])
        if coords:
            row["lat"], row["lng"] = coords
            _update_event_coords(event_id, coords[0], coords[1])
        else:
            logger.error(f"Could not geocode venue postcode {row['postcode']}")
            return None

    return Venue(
        name=row["name"],
        postcode=row["postcode"],
        lat=float(row["lat"]),
        lng=float(row["lng"]),
    )


def _update_event_coords(event_id: int, lat: float, lng: float):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE events SET lat=%s, lng=%s WHERE id=%s",
        (lat, lng, event_id)
    )
    conn.commit()
    cur.close()
    conn.close()


def geocode_pending_delegates(event_id: int):
    """Resolve postcodes for any delegates not yet geocoded."""
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """
        SELECT id, postcode FROM rideshare_requests
        WHERE event_id = %s AND (lat IS NULL OR geocoded_at IS NULL)
        """,
        (event_id,)
    )
    rows = cur.fetchall()
    cur.close()

    if not rows:
        conn.close()
        return

    postcodes = [r["postcode"] for r in rows]
    logger.info(f"Geocoding {len(postcodes)} delegate postcode(s)…")
    results = geocode_bulk(postcodes)

    update_cur = conn.cursor()
    for row in rows:
        coords = results.get(row["postcode"].strip().upper())
        if coords:
            update_cur.execute(
                """
                UPDATE rideshare_requests
                SET lat=%s, lng=%s, geocoded_at=NOW()
                WHERE id=%s
                """,
                (coords[0], coords[1], row["id"])
            )
        else:
            logger.warning(f"Could not geocode delegate id={row['id']} postcode={row['postcode']}")
    conn.commit()
    update_cur.close()
    conn.close()


def load_delegates(event_id: int) -> List[Delegate]:
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """
        SELECT id, event_id, delegate_name, email, postcode,
               lat, lng, role, depart_from, depart_to,
               flexibility_km, seats_available, comments
        FROM rideshare_requests
        WHERE event_id = %s AND lat IS NOT NULL AND lng IS NOT NULL
        """,
        (event_id,)
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()

    delegates = []
    for r in rows:
        # MySQL returns TIME columns as timedelta — convert to time
        def td_to_time(val) -> dtime:
            if isinstance(val, dtime):
                return val
            total_seconds = int(val.total_seconds())
            hours, remainder = divmod(total_seconds, 3600)
            minutes = remainder // 60
            return dtime(hours % 24, minutes)

        delegates.append(Delegate(
            id=r["id"],
            event_id=r["event_id"],
            name=r["delegate_name"],
            email=r["email"],
            postcode=r["postcode"],
            lat=float(r["lat"]),
            lng=float(r["lng"]),
            role=r["role"],
            depart_from=td_to_time(r["depart_from"]),
            depart_to=td_to_time(r["depart_to"]),
            flexibility_km=float(r["flexibility_km"]),
            seats_available=r["seats_available"],
            comments=r["comments"],
        ))

    logger.info(f"Loaded {len(delegates)} geocoded delegate(s) for event {event_id}")
    return delegates


def save_matches(event_id: int, matches: List[MatchCandidate]):
    """Write proposed matches to rideshare_matches, replacing any previous run."""
    conn = get_connection()
    cur = conn.cursor()

    # Clear previous proposed matches for this event (keep accepted/rejected)
    cur.execute(
        "DELETE FROM rideshare_matches WHERE event_id=%s AND status='proposed'",
        (event_id,)
    )

    for m in matches:
        cur.execute(
            """
            INSERT INTO rideshare_matches
                (event_id, driver_id, passenger_id, detour_km, detour_pct,
                 time_overlap, score, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'proposed')
            """,
            (
                event_id,
                m.driver.id,
                m.passenger.id,
                m.detour_km,
                m.detour_pct,
                m.time_overlap_mins,
                m.score,
            )
        )

    conn.commit()
    cur.close()
    conn.close()
    logger.info(f"Saved {len(matches)} match(es) to database")
