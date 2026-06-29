#!/usr/bin/env python3
"""
run_matcher.py
CLI entry point for the rideshare matching engine.

Usage:
    pipenv run python run_matcher.py --event-id 1
    pipenv run python run_matcher.py --event-id 1 --dry-run
    pipenv run python run_matcher.py --event-id 1 --max-detour-pct 20 --verbose
"""

import os
import sys
import logging
import argparse
from tabulate import tabulate
from dotenv import load_dotenv

load_dotenv()


def parse_args():
    parser = argparse.ArgumentParser(description="BookCPD Rideshare Matching Engine")
    parser.add_argument("--event-id",          type=int,   required=True,  help="Event ID to match")
    parser.add_argument("--dry-run",            action="store_true",        help="Print results only, do not save to DB")
    parser.add_argument("--max-detour-pct",     type=float, default=None,   help="Override MAX_DETOUR_PERCENT from .env")
    parser.add_argument("--max-detour-km",      type=float, default=None,   help="Override MAX_DETOUR_KM from .env")
    parser.add_argument("--departure-tolerance",type=int,   default=None,   help="Override DEPARTURE_WINDOW_TOLERANCE from .env")
    parser.add_argument("--min-score",          type=float, default=None,   help="Override MIN_MATCH_SCORE from .env")
    parser.add_argument("--verbose", "-v",      action="store_true",        help="Debug logging")
    return parser.parse_args()


def main():
    args = parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-8s %(message)s"
    )

    # Import after logging is configured
    from db import geocode_pending_delegates, load_venue, load_delegates, save_matches
    from matcher import MatchingEngine

    # Config: CLI args override .env values
    max_detour_pct      = args.max_detour_pct      or float(os.getenv("MAX_DETOUR_PERCENT",          25))
    max_detour_km       = args.max_detour_km       or float(os.getenv("MAX_DETOUR_KM",               15))
    departure_tolerance = args.departure_tolerance or int(  os.getenv("DEPARTURE_WINDOW_TOLERANCE",  30))
    min_score           = args.min_score           or float(os.getenv("MIN_MATCH_SCORE",             0.3))

    print(f"\n{'='*60}")
    print(f"  BookCPD Rideshare Matcher  —  Event ID: {args.event_id}")
    print(f"{'='*60}")
    print(f"  Thresholds:")
    print(f"    Max detour:          {max_detour_pct}% / {max_detour_km}km")
    print(f"    Departure tolerance: ±{departure_tolerance} mins")
    print(f"    Min score:           {min_score}")
    if args.dry_run:
        print(f"  Mode: DRY RUN (results will NOT be saved)")
    print(f"{'='*60}\n")

    # Step 1: Geocode any delegates without coordinates
    print("Step 1/4  Geocoding pending postcodes…")
    geocode_pending_delegates(args.event_id)

    # Step 2: Load venue
    print("Step 2/4  Loading venue…")
    venue = load_venue(args.event_id)
    if not venue:
        print("ERROR: Could not load or geocode venue. Aborting.")
        sys.exit(1)
    print(f"          Venue: {venue.name} ({venue.postcode})  lat={venue.lat} lng={venue.lng}")

    # Step 3: Load delegates
    print("Step 3/4  Loading delegates…")
    delegates = load_delegates(args.event_id)
    if not delegates:
        print("No geocoded delegates found for this event. Aborting.")
        sys.exit(0)

    drivers    = [d for d in delegates if d.role in ('driver', 'either') and d.seats_available]
    passengers = [d for d in delegates if d.role in ('passenger', 'either')]
    print(f"          {len(delegates)} delegate(s): {len(drivers)} driver(s), {len(passengers)} passenger(s)")

    # Step 4: Run matching
    print("Step 4/4  Running matching engine…\n")
    engine = MatchingEngine(
        max_detour_pct=max_detour_pct,
        max_detour_km=max_detour_km,
        departure_tolerance_mins=departure_tolerance,
        min_score=min_score,
    )
    matches = engine.match(delegates, venue)

    # Display results
    if not matches:
        print("No matches found with current thresholds.")
        print("Try increasing --max-detour-pct or --departure-tolerance.")
        sys.exit(0)

    table_rows = []
    for m in matches:
        table_rows.append([
            m.driver.name,
            m.driver.postcode,
            m.passenger.name,
            m.passenger.postcode,
            f"{m.detour_km:.1f} km",
            f"{m.detour_pct:.1f}%",
            f"{m.time_overlap_mins} min",
            f"{m.score:.3f}",
        ])

    print(tabulate(
        table_rows,
        headers=["Driver", "D-Postcode", "Passenger", "P-Postcode",
                 "Detour km", "Detour %", "Time overlap", "Score"],
        tablefmt="rounded_outline"
    ))
    print(f"\n  {len(matches)} match(es) proposed.\n")

    # Save
    if not args.dry_run:
        save_matches(args.event_id, matches)
        print("  Results saved to rideshare_matches table.\n")
    else:
        print("  Dry run — nothing saved.\n")


if __name__ == "__main__":
    main()
