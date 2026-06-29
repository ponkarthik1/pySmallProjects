"""
matcher.py
Core rideshare matching engine.

Algorithm (all deterministic, no AI required):

  For each event:
  1. Load all rideshare_requests with valid geocoordinates
  2. Split into driver pool and passenger pool
     - role='driver'    → driver pool only
     - role='passenger' → passenger pool only
     - role='either'    → both pools
  3. For every (driver, passenger) candidate pair:
     a. Calculate direct journey:  driver_home → venue
     b. Calculate detour journey:  driver_home → passenger_home → venue
     c. detour_km  = detour_journey - direct_journey
     d. detour_pct = detour_km / direct_journey * 100
     e. Reject if detour_pct > MAX_DETOUR_PERCENT
     f. Reject if detour_km  > MAX_DETOUR_KM
     g. Reject if passenger_home > passenger.flexibility_km from driver's route
     h. Calculate departure window overlap in minutes
     i. Reject if no overlap
     j. Score the pair (0-1)
  4. Greedy assignment:
     - Sort all valid pairs by score descending
     - Assign best passenger to each driver, respecting seat count
     - Each delegate (any role) may appear in at most one match
       (prevents role='either' delegates being assigned as both driver and passenger)
  5. Write results to rideshare_matches table
"""

import math
import logging
from datetime import datetime, time as dtime
from typing import List, Dict, Optional, Tuple, NamedTuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Delegate:
    id: int
    event_id: int
    name: str
    email: str
    postcode: str
    lat: float
    lng: float
    role: str           # 'driver' | 'passenger' | 'either'
    depart_from: dtime  # earliest departure
    depart_to: dtime    # latest departure
    flexibility_km: float
    seats_available: Optional[int]  # None for passengers
    comments: Optional[str]


@dataclass
class Venue:
    name: str
    postcode: str
    lat: float
    lng: float


class MatchCandidate(NamedTuple):
    driver: Delegate
    passenger: Delegate
    detour_km: float
    detour_pct: float
    time_overlap_mins: int
    score: float


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

EARTH_RADIUS_KM = 6371.0


def haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """
    Straight-line distance between two lat/lng points in kilometres.
    Fast and accurate enough for UK distances (< 0.3% error vs road distance).
    """
    rlat1, rlng1, rlat2, rlng2 = map(math.radians, [lat1, lng1, lat2, lng2])
    dlat = rlat2 - rlat1
    dlng = rlng2 - rlng1
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def point_to_segment_distance(
    px: float, py: float,   # passenger lat/lng
    ax: float, ay: float,   # driver home lat/lng
    bx: float, by: float,   # venue lat/lng
) -> float:
    """
    Perpendicular distance (km) from passenger's location to the
    straight line between driver's home and venue.

    Used to check whether a passenger is broadly 'on the route'
    without calling a routing API.

    Uses planar approximation — fine for UK distances under ~200km.
    """
    # Convert to approximate km offsets (1 degree lat ≈ 111km, lng varies)
    scale_lat = 111.0
    scale_lng = 111.0 * math.cos(math.radians((ax + bx) / 2))

    ax_k, ay_k = 0.0, 0.0
    bx_k = (bx - ax) * scale_lat
    by_k = (by - ay) * scale_lng
    px_k = (px - ax) * scale_lat
    py_k = (py - ay) * scale_lng

    # Length squared of segment A→B
    ab_len_sq = bx_k ** 2 + by_k ** 2
    if ab_len_sq < 1e-10:
        # Driver and venue are essentially the same point
        return haversine(px, py, ax, ay)

    # Project P onto line AB, clamp to segment [0,1]
    t = max(0.0, min(1.0, (px_k * bx_k + py_k * by_k) / ab_len_sq))
    closest_x = t * bx_k
    closest_y = t * by_k
    dx = px_k - closest_x
    dy = py_k - closest_y
    return math.sqrt(dx ** 2 + dy ** 2)


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def time_overlap_minutes(
    a_from: dtime, a_to: dtime,
    b_from: dtime, b_to: dtime
) -> int:
    """
    How many minutes do two departure windows overlap?
    Returns 0 if no overlap.
    """
    def to_mins(t: dtime) -> int:
        return t.hour * 60 + t.minute

    a0, a1 = to_mins(a_from), to_mins(a_to)
    b0, b1 = to_mins(b_from), to_mins(b_to)
    overlap = max(0, min(a1, b1) - max(a0, b0))
    return overlap


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def score_pair(
    detour_pct: float,
    detour_km: float,
    time_overlap_mins: int,
    perp_distance_km: float,
    max_detour_pct: float,
    max_detour_km: float,
    departure_tolerance_mins: int,
) -> float:
    """
    Composite score in range [0, 1]. Higher is better.

    Components:
      - detour_score  (40%): how little extra distance the driver travels
      - time_score    (40%): how well departure windows align
      - route_score   (20%): how 'on the way' the passenger is

    All components normalised to [0, 1] before weighting.
    """
    # Detour score: 1.0 = zero detour, 0.0 = at the limit
    detour_score = max(0.0, 1.0 - (detour_pct / max_detour_pct))

    # Time score: overlap as fraction of the tolerance window
    max_possible_overlap = departure_tolerance_mins * 2  # both windows at full width
    time_score = min(1.0, time_overlap_mins / max(1, max_possible_overlap))

    # Route score: passenger within driver's flexibility radius of the route
    # Use flexibility_km as the normalisation ceiling
    route_score = max(0.0, 1.0 - (perp_distance_km / max(1.0, max_detour_km)))

    return round(
        0.40 * detour_score +
        0.40 * time_score +
        0.20 * route_score,
        3
    )


# ---------------------------------------------------------------------------
# Main matching logic
# ---------------------------------------------------------------------------

class MatchingEngine:

    def __init__(
        self,
        max_detour_pct: float = 25.0,
        max_detour_km: float = 15.0,
        departure_tolerance_mins: int = 30,
        min_score: float = 0.3,
    ):
        self.max_detour_pct = max_detour_pct
        self.max_detour_km = max_detour_km
        self.departure_tolerance_mins = departure_tolerance_mins
        self.min_score = min_score

    def _expand_roles(self, delegates: List[Delegate]) -> Tuple[List[Delegate], List[Delegate]]:
        """
        Split delegates into driver and passenger pools.
        role='either' appears in both pools.
        """
        drivers    = [d for d in delegates if d.role in ('driver', 'either') and d.seats_available]
        passengers = [d for d in delegates if d.role in ('passenger', 'either')]
        return drivers, passengers

    def evaluate_pair(
        self, driver: Delegate, passenger: Delegate, venue: Venue
    ) -> Optional[MatchCandidate]:
        """
        Evaluate a single driver/passenger pair against all filters.
        Returns a MatchCandidate if valid, None if rejected.
        """
        # A delegate cannot match with themselves (role='either' case)
        if driver.id == passenger.id:
            return None

        # --- Distance calculations ---
        direct_km = haversine(driver.lat, driver.lng, venue.lat, venue.lng)

        # Driver picks up passenger then goes to venue
        to_passenger_km = haversine(driver.lat, driver.lng, passenger.lat, passenger.lng)
        passenger_to_venue_km = haversine(passenger.lat, passenger.lng, venue.lat, venue.lng)
        detour_journey_km = to_passenger_km + passenger_to_venue_km

        detour_km = detour_journey_km - direct_km
        if direct_km < 0.1:
            # Driver essentially lives at venue — degenerate case
            logger.debug(f"Driver {driver.id} lives at venue, skipping")
            return None

        detour_pct = (detour_km / direct_km) * 100

        # --- Hard filters ---
        if detour_pct > self.max_detour_pct:
            logger.debug(
                f"REJECT {driver.name} → {passenger.name}: "
                f"detour {detour_pct:.1f}% > {self.max_detour_pct}%"
            )
            return None

        if detour_km > self.max_detour_km:
            logger.debug(
                f"REJECT {driver.name} → {passenger.name}: "
                f"detour {detour_km:.1f}km > {self.max_detour_km}km"
            )
            return None

        # --- Passenger flexibility check ---
        # How far is the passenger from the driver's direct route?
        perp_km = point_to_segment_distance(
            passenger.lat, passenger.lng,
            driver.lat, driver.lng,
            venue.lat, venue.lng
        )
        if perp_km > passenger.flexibility_km:
            logger.debug(
                f"REJECT {driver.name} → {passenger.name}: "
                f"passenger {perp_km:.1f}km off route, flexibility {passenger.flexibility_km}km"
            )
            return None

        # --- Time window ---
        # Expand each window by tolerance to allow near-misses
        from datetime import timedelta
        def expand_window(t_from: dtime, t_to: dtime, mins: int):
            base_from = datetime(2000, 1, 1, t_from.hour, t_from.minute)
            base_to   = datetime(2000, 1, 1, t_to.hour,   t_to.minute)
            expanded_from = (base_from - timedelta(minutes=mins)).time()
            expanded_to   = (base_to   + timedelta(minutes=mins)).time()
            return expanded_from, expanded_to

        d_from, d_to = expand_window(
            driver.depart_from, driver.depart_to, self.departure_tolerance_mins
        )
        p_from, p_to = expand_window(
            passenger.depart_from, passenger.depart_to, self.departure_tolerance_mins
        )
        overlap = time_overlap_minutes(d_from, d_to, p_from, p_to)

        if overlap == 0:
            logger.debug(
                f"REJECT {driver.name} → {passenger.name}: no time window overlap"
            )
            return None

        # --- Score ---
        s = score_pair(
            detour_pct=detour_pct,
            detour_km=detour_km,
            time_overlap_mins=overlap,
            perp_distance_km=perp_km,
            max_detour_pct=self.max_detour_pct,
            max_detour_km=self.max_detour_km,
            departure_tolerance_mins=self.departure_tolerance_mins,
        )

        if s < self.min_score:
            logger.debug(
                f"REJECT {driver.name} → {passenger.name}: score {s} below minimum"
            )
            return None

        return MatchCandidate(
            driver=driver,
            passenger=passenger,
            detour_km=round(detour_km, 2),
            detour_pct=round(detour_pct, 2),
            time_overlap_mins=overlap,
            score=s,
        )

    def match(self, delegates: List[Delegate], venue: Venue) -> List[MatchCandidate]:
        """
        Run the full matching algorithm for one event.
        Returns a list of MatchCandidates sorted by score descending,
        with each delegate appearing in at most one match regardless of role.
        """
        drivers, passengers = self._expand_roles(delegates)
        logger.info(
            f"Matching pool: {len(drivers)} driver(s), {len(passengers)} passenger(s) "
            f"for venue '{venue.name}'"
        )

        # --- Step 1: evaluate all pairs ---
        candidates: List[MatchCandidate] = []
        for driver in drivers:
            for passenger in passengers:
                result = self.evaluate_pair(driver, passenger, venue)
                if result:
                    candidates.append(result)

        logger.info(f"Valid candidate pairs before assignment: {len(candidates)}")

        # --- Step 2: greedy assignment ---
        # Sort best score first
        candidates.sort(key=lambda c: c.score, reverse=True)

        # Track ALL assigned delegate IDs regardless of role.
        # This is the key fix for role='either' delegates:
        # if Claire is matched as a driver (Claire→Nina), she cannot also
        # appear as a passenger in another match (Helen→Claire).
        # The highest-scoring match involving Claire wins; all others are skipped.
        assigned_delegates: set = set()
        remaining_seats: Dict[int, int] = {
            d.id: d.seats_available for d in drivers if d.seats_available
        }
        final_matches: List[MatchCandidate] = []

        for candidate in candidates:
            driver_id    = candidate.driver.id
            passenger_id = candidate.passenger.id

            if passenger_id in assigned_delegates:
                logger.debug(
                    f"SKIP {candidate.driver.name} → {candidate.passenger.name}: "
                    f"passenger already assigned in another match"
                )
                continue

            if driver_id in assigned_delegates:
                logger.debug(
                    f"SKIP {candidate.driver.name} → {candidate.passenger.name}: "
                    f"driver already assigned in another role"
                )
                continue

            if remaining_seats.get(driver_id, 0) < 1:
                logger.debug(
                    f"SKIP {candidate.driver.name} → {candidate.passenger.name}: "
                    f"driver has no remaining seats"
                )
                continue

            final_matches.append(candidate)
            assigned_delegates.add(passenger_id)
            remaining_seats[driver_id] -= 1

            # If driver's seats are now exhausted, lock them out too
            if remaining_seats[driver_id] < 1:
                assigned_delegates.add(driver_id)

        logger.info(f"Final matches after greedy assignment: {len(final_matches)}")

        unmatched_passengers = [
            p for p in passengers if p.id not in assigned_delegates
        ]
        if unmatched_passengers:
            logger.info(
                f"Unmatched passengers ({len(unmatched_passengers)}): "
                + ", ".join(p.name for p in unmatched_passengers)
            )

        return final_matches
