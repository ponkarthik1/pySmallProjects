"""
geocode.py
Resolves UK postcodes to lat/lng using the free postcodes.io API.
No API key required. Rate limit: generous for our volumes.
Handles terminated postcodes by using their last known coordinates.
"""

import time
import logging
import requests
from typing import Optional, Tuple, List, Dict

logger = logging.getLogger(__name__)

POSTCODES_IO_BULK = "https://api.postcodes.io/postcodes"
POSTCODES_IO_SINGLE = "https://api.postcodes.io/postcodes/{}"
BULK_LIMIT = 100   # postcodes.io max per bulk request


def normalise_postcode(postcode: str) -> str:
    """Uppercase and strip whitespace. postcodes.io tolerates missing space."""
    return postcode.strip().upper()


def geocode_single(postcode: str) -> Optional[Tuple[float, float]]:
    """
    Resolve one postcode. Returns (lat, lng) or None if not found.
    Falls back to terminated postcode coordinates if the postcode has been retired.
    """
    postcode = normalise_postcode(postcode)
    try:
        resp = requests.get(
            POSTCODES_IO_SINGLE.format(postcode),
            timeout=10
        )
        data = resp.json()
        if resp.status_code == 200:
            result = data["result"]
            return (result["latitude"], result["longitude"])
        elif resp.status_code == 404:
            # postcodes.io returns terminated coords even on 404
            terminated = data.get("terminated")
            if terminated and terminated.get("latitude") and terminated.get("longitude"):
                logger.warning(
                    f"Postcode {postcode} terminated "
                    f"({terminated.get('month_terminated')}/{terminated.get('year_terminated')}) "
                    f"— using last known coordinates"
                )
                return (terminated["latitude"], terminated["longitude"])
            logger.warning(f"Postcode not found: {postcode}")
            return None
        else:
            logger.warning(f"Postcode lookup failed for {postcode}: HTTP {resp.status_code}")
            return None
    except requests.RequestException as e:
        logger.error(f"Geocode error for {postcode}: {e}")
        return None


def geocode_bulk(postcodes: List[str]) -> Dict[str, Optional[Tuple[float, float]]]:
    """
    Resolve a list of postcodes in bulk (up to 100 per call).
    Returns dict: {postcode: (lat, lng)} or {postcode: None} if not found.
    Falls back to single lookup for any postcodes that return null in bulk
    (bulk endpoint does not return terminated coordinates).
    """
    results = {}
    normalised = [normalise_postcode(p) for p in postcodes]

    # Process in chunks of BULK_LIMIT
    for i in range(0, len(normalised), BULK_LIMIT):
        chunk = normalised[i:i + BULK_LIMIT]
        try:
            resp = requests.post(
                POSTCODES_IO_BULK,
                json={"postcodes": chunk},
                timeout=15
            )
            resp.raise_for_status()
            unresolved = []
            for item in resp.json()["result"]:
                pc = item["query"]
                if item["result"] is not None:
                    results[pc] = (
                        item["result"]["latitude"],
                        item["result"]["longitude"]
                    )
                else:
                    # Bulk endpoint returns null for terminated postcodes —
                    # fall back to single lookup which does return terminated coords
                    unresolved.append(pc)

            for pc in unresolved:
                logger.info(f"Retrying {pc} via single lookup (may be terminated postcode)")
                coords = geocode_single(pc)
                results[pc] = coords
                if coords is None:
                    logger.warning(f"Postcode not resolved: {pc}")

        except requests.RequestException as e:
            logger.error(f"Bulk geocode error: {e}")
            for pc in chunk:
                results.setdefault(pc, None)

        # Be polite to the free API
        if i + BULK_LIMIT < len(normalised):
            time.sleep(0.5)

    return results
