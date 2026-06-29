"""
tests/test_matcher.py
Unit tests for the matching engine.
No database or network calls — all test data is inline.
Run: pipenv run pytest tests/ -v
"""

import pytest
from datetime import time
from matcher import (
    Delegate, Venue, MatchingEngine,
    haversine, time_overlap_minutes, point_to_segment_distance, score_pair
)


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def make_venue(lat=53.4621, lng=-2.2274):
    """Manchester Royal Infirmary (approx)"""
    return Venue(name="Test Venue", postcode="M13 9WL", lat=lat, lng=lng)


def make_driver(
    id=1, lat=53.4084, lng=-2.1574,   # Stockport SK1 approx
    depart_from=time(7, 30), depart_to=time(8, 0),
    flexibility_km=10.0, seats=3, role="driver"
):
    return Delegate(
        id=id, event_id=1, name=f"Driver {id}", email=f"d{id}@test.com",
        postcode="SK1 1AA", lat=lat, lng=lng,
        role=role, depart_from=depart_from, depart_to=depart_to,
        flexibility_km=flexibility_km, seats_available=seats, comments=None
    )


def make_passenger(
    id=2, lat=53.4106, lng=-2.1575,   # SK3 approx — close to driver, on the way
    depart_from=time(7, 30), depart_to=time(8, 30),
    flexibility_km=10.0, role="passenger"
):
    return Delegate(
        id=id, event_id=1, name=f"Passenger {id}", email=f"p{id}@test.com",
        postcode="SK3 9AA", lat=lat, lng=lng,
        role=role, depart_from=depart_from, depart_to=depart_to,
        flexibility_km=flexibility_km, seats_available=None, comments=None
    )


# ---------------------------------------------------------------------------
# Geometry tests
# ---------------------------------------------------------------------------

class TestHaversine:
    def test_same_point_is_zero(self):
        assert haversine(51.5, -0.1, 51.5, -0.1) == 0.0

    def test_manchester_to_london_approx(self):
        # Manchester to London is ~260km
        dist = haversine(53.48, -2.24, 51.51, -0.13)
        assert 250 < dist < 275

    def test_symmetric(self):
        d1 = haversine(53.48, -2.24, 51.51, -0.13)
        d2 = haversine(51.51, -0.13, 53.48, -2.24)
        assert abs(d1 - d2) < 0.001


class TestTimeOverlap:
    def test_full_overlap(self):
        assert time_overlap_minutes(
            time(7, 0), time(9, 0),
            time(7, 0), time(9, 0)
        ) == 120

    def test_no_overlap(self):
        assert time_overlap_minutes(
            time(7, 0), time(8, 0),
            time(9, 0), time(10, 0)
        ) == 0

    def test_partial_overlap(self):
        assert time_overlap_minutes(
            time(7, 0), time(8, 0),
            time(7, 30), time(9, 0)
        ) == 30

    def test_adjacent_windows_no_overlap(self):
        assert time_overlap_minutes(
            time(7, 0), time(8, 0),
            time(8, 0), time(9, 0)
        ) == 0


class TestPerpDistance:
    def test_point_on_line_is_near_zero(self):
        # Midpoint of A→B should be ~0 distance from line
        ax, ay = 0.0, 0.0
        bx, by = 2.0, 0.0
        dist = point_to_segment_distance(1.0, 0.0, ax, ay, bx, by)
        assert dist < 0.5  # should be near zero

    def test_point_off_line(self):
        # Point clearly off the line
        ax, ay = 51.0, -2.0
        bx, by = 53.0, -2.0
        # Passenger due east of the route
        dist = point_to_segment_distance(52.0, 0.0, ax, ay, bx, by)
        assert dist > 100  # roughly 150km east


# ---------------------------------------------------------------------------
# Scoring tests
# ---------------------------------------------------------------------------

class TestScorePair:
    def test_perfect_conditions(self):
        s = score_pair(
            detour_pct=0, detour_km=0,
            time_overlap_mins=60,
            perp_distance_km=0,
            max_detour_pct=25, max_detour_km=15,
            departure_tolerance_mins=30
        )
        assert s == 1.0

    def test_score_decreases_with_detour(self):
        s_low  = score_pair(5,  3, 60, 2, 25, 15, 30)
        s_high = score_pair(20, 12, 60, 2, 25, 15, 30)
        assert s_low > s_high

    def test_score_in_range(self):
        for detour in [0, 5, 10, 15, 20, 24]:
            s = score_pair(detour, detour * 0.5, 30, 3, 25, 15, 30)
            assert 0.0 <= s <= 1.0


# ---------------------------------------------------------------------------
# Engine integration tests
# ---------------------------------------------------------------------------

class TestMatchingEngine:

    def test_basic_match(self):
        engine = MatchingEngine()
        venue = make_venue()
        driver = make_driver(id=1)
        passenger = make_passenger(id=2)
        matches = engine.match([driver, passenger], venue)
        assert len(matches) == 1
        assert matches[0].driver.id == 1
        assert matches[0].passenger.id == 2

    def test_no_match_when_times_incompatible(self):
        engine = MatchingEngine(departure_tolerance_mins=0)
        venue = make_venue()
        driver    = make_driver(id=1,    depart_from=time(7, 0),  depart_to=time(7, 30))
        passenger = make_passenger(id=2, depart_from=time(10, 0), depart_to=time(11, 0))
        matches = engine.match([driver, passenger], venue)
        assert len(matches) == 0

    def test_no_match_when_detour_too_large(self):
        engine = MatchingEngine(max_detour_pct=5, max_detour_km=5)
        venue = make_venue(lat=53.4621, lng=-2.2274)   # Manchester
        driver = make_driver(id=1, lat=53.4084, lng=-2.1574)  # Stockport
        # Passenger in Leeds — completely wrong direction
        passenger = make_passenger(id=2, lat=53.8008, lng=-1.5491)
        matches = engine.match([driver, passenger], venue)
        assert len(matches) == 0

    def test_driver_capacity_respected(self):
        engine = MatchingEngine()
        venue = make_venue()
        driver = make_driver(id=1, seats=1)
        p1 = make_passenger(id=2)
        p2 = make_passenger(id=3)
        matches = engine.match([driver, p1, p2], venue)
        assert len(matches) == 1  # Only one passenger despite two candidates

    def test_delegate_not_matched_to_self(self):
        """role='either' delegates must not be paired with themselves."""
        engine = MatchingEngine()
        venue = make_venue()
        either = make_driver(id=1, role="either", seats=2)
        matches = engine.match([either], venue)
        assert len(matches) == 0

    def test_each_passenger_matched_once(self):
        """Same passenger should not appear in two matches."""
        engine = MatchingEngine()
        venue = make_venue()
        driver1 = make_driver(id=1, lat=53.40, lng=-2.15, seats=2)
        driver2 = make_driver(id=2, lat=53.41, lng=-2.16, seats=2)
        passenger = make_passenger(id=3)
        matches = engine.match([driver1, driver2, passenger], venue)
        passenger_ids = [m.passenger.id for m in matches]
        assert passenger_ids.count(3) <= 1

    def test_best_score_wins_assignment(self):
        """When two drivers compete for a passenger, only one gets the match."""
        engine = MatchingEngine()
        venue = make_venue(lat=53.4621, lng=-2.2274)
        driver1 = make_driver(id=1, lat=53.4084, lng=-2.1574, seats=1)
        driver2 = make_driver(id=2, lat=53.35,   lng=-2.05,   seats=1)
        passenger = make_passenger(id=3)
        matches = engine.match([driver1, driver2, passenger], venue)
        # Exactly one match regardless of which driver wins — passenger assigned once
        assert len(matches) == 1
        # The winning driver should have a higher score than the loser
        winner_id = matches[0].driver.id
        winning_score = matches[0].score
        # Verify no other match exists for same passenger with a better score
        all_candidates = [
            engine.evaluate_pair(d, passenger, venue)
            for d in [driver1, driver2]
        ]
        valid_candidates = [c for c in all_candidates if c is not None]
        assert max(c.score for c in valid_candidates) == winning_score

    def test_multiple_passengers_assigned_correctly(self):
        engine = MatchingEngine()
        venue = make_venue()
        driver = make_driver(id=1, seats=3)
        passengers = [make_passenger(id=i) for i in range(2, 5)]
        matches = engine.match([driver] + passengers, venue)
        assert len(matches) == 3
        matched_passenger_ids = {m.passenger.id for m in matches}
        assert len(matched_passenger_ids) == 3  # All unique
