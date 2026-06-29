-- rideshare_test database schema
-- Run: mysql -u root -p < schema.sql

CREATE DATABASE IF NOT EXISTS rideshare_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE rideshare_test;

-- Events table (one row per medical event being matched)
CREATE TABLE IF NOT EXISTS events (
    id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name        VARCHAR(255) NOT NULL,
    venue_name  VARCHAR(255) NOT NULL,
    postcode    VARCHAR(10)  NOT NULL,
    lat         DECIMAL(9,6) DEFAULT NULL,
    lng         DECIMAL(9,6) DEFAULT NULL,
    event_date  DATE         NOT NULL,
    created_at  TIMESTAMP    DEFAULT CURRENT_TIMESTAMP
);

-- Delegates who opted into rideshare for a given event
CREATE TABLE IF NOT EXISTS rideshare_requests (
    id                  INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    event_id            INT UNSIGNED NOT NULL,
    delegate_name       VARCHAR(255) NOT NULL,
    email               VARCHAR(255) NOT NULL,
    postcode            VARCHAR(10)  NOT NULL,
    lat                 DECIMAL(9,6) DEFAULT NULL,   -- populated by geocoder
    lng                 DECIMAL(9,6) DEFAULT NULL,
    role                ENUM('driver','passenger','either') NOT NULL DEFAULT 'either',
    depart_from         TIME         NOT NULL,        -- earliest departure
    depart_to           TIME         NOT NULL,        -- latest departure
    flexibility_km      TINYINT UNSIGNED NOT NULL DEFAULT 10,  -- how far to deviate for pickup
    seats_available     TINYINT UNSIGNED DEFAULT NULL,          -- drivers only
    comments            TEXT         DEFAULT NULL,
    geocoded_at         TIMESTAMP    DEFAULT NULL,
    created_at          TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (event_id) REFERENCES events(id)
);

-- Proposed matches output by the engine
CREATE TABLE IF NOT EXISTS rideshare_matches (
    id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    event_id        INT UNSIGNED NOT NULL,
    driver_id       INT UNSIGNED NOT NULL,
    passenger_id    INT UNSIGNED NOT NULL,
    detour_km       DECIMAL(6,2) NOT NULL,   -- extra km for driver
    detour_pct      DECIMAL(5,2) NOT NULL,   -- extra % of direct journey
    time_overlap    TINYINT UNSIGNED NOT NULL, -- overlap in minutes
    score           DECIMAL(4,3)  NOT NULL,  -- composite 0-1
    status          ENUM('proposed','accepted','rejected') DEFAULT 'proposed',
    run_at          TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (event_id)    REFERENCES events(id),
    FOREIGN KEY (driver_id)   REFERENCES rideshare_requests(id),
    FOREIGN KEY (passenger_id) REFERENCES rideshare_requests(id)
);
