# BookCPD Rideshare Matching Engine

Experimental Python matching engine for the BookCPD ride-sharing feature.
Entirely self-contained — no connection to the live BookCPD site.

## Algorithm

For each (driver, passenger) candidate pair:

1. **Geocode** postcodes via [postcodes.io](https://postcodes.io) (free, no API key)
2. **Direct distance** — driver home → venue (baseline)
3. **Detour distance** — driver home → passenger home → venue
4. **Detour %** — reject if > `MAX_DETOUR_PERCENT` (default 25%)
5. **Detour km** — reject if > `MAX_DETOUR_KM` (default 15km)
6. **Route check** — reject if passenger is > `flexibility_km` from driver's straight-line route
7. **Time overlap** — reject if departure windows don't overlap (with ±`DEPARTURE_WINDOW_TOLERANCE` minutes)
8. **Score (0–1)** — weighted: detour 40% + time overlap 40% + route proximity 20%
9. **Greedy assignment** — sort by score, assign best passenger per driver respecting seat count; each passenger matched at most once

## Setup

### 1. Create the test database

```bash
mysql -u root -p < schema.sql
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your MySQL credentials
```

### 3. Install dependencies

```bash
pipenv install
```

### 4. Seed test data

```bash
pipenv run python seed.py
```

This inserts a cardiology CPD day at Manchester Royal Infirmary with 13 delegates
(drivers, passengers, and 'either') drawn from across the North West and Yorkshire.

### 5. Run the matcher

```bash
# Dry run — prints results, does not save to DB
pipenv run python run_matcher.py --event-id 1 --dry-run

# Full run with verbose logging
pipenv run python run_matcher.py --event-id 1 --verbose

# Experiment with thresholds
pipenv run python run_matcher.py --event-id 1 --max-detour-pct 20 --departure-tolerance 15 --dry-run
```

### 6. Run tests

```bash
pipenv run pytest tests/ -v
```

## Tuning thresholds

All thresholds can be set in `.env` or overridden per-run via CLI flags:

| Parameter | Default | CLI flag | What it controls |
|-----------|---------|----------|-----------------|
| `MAX_DETOUR_PERCENT` | 25 | `--max-detour-pct` | Max % extra distance for driver |
| `MAX_DETOUR_KM` | 15 | `--max-detour-km` | Hard km cap on detour |
| `DEPARTURE_WINDOW_TOLERANCE` | 30 | `--departure-tolerance` | Minutes of slack on time windows |
| `MIN_MATCH_SCORE` | 0.3 | `--min-score` | Floor score to be proposed |

## Project structure

```
rideshare-matcher/
├── schema.sql          Database schema
├── seed.py             Insert realistic test data
├── geocode.py          postcodes.io API wrapper
├── matcher.py          Core matching algorithm (no I/O — pure logic)
├── db.py               MySQL read/write layer
├── run_matcher.py      CLI entry point
├── tests/
│   └── test_matcher.py Unit tests (no DB or network)
├── Pipfile
└── .env.example
```

## Porting to Laravel

When you're happy with the algorithm, the Laravel port is mechanical:

- `matcher.py` → `app/Services/RideshareMatchingService.php`
- `geocode.py` → `app/Services/PostcodesIoClient.php`
- `db.py` → Eloquent models (`RideshareRequest`, `RideshareMatch`)
- `run_matcher.py` → `app/Console/Commands/RideshareMatch.php` (Artisan command)

The scoring weights and threshold constants stay identical.
