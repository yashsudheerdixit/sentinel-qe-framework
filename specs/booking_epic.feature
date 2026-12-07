Feature: Travel Inventory Search, Seat Reservation & Atomic Cancellation
  As an authenticated traveler using Sentinel Travel
  I want to search available routes and packages, reserve seats, and cancel bookings
  So that seat inventory and audit trails remain accurate across UI, API, and SQLite persistence.

  Background:
    Given the Sentinel Booking platform is running with seeded inventory and users
    And every HTTP response includes a unique X-Request-ID correlation header

  @smoke @e2e @db
  Scenario: Authenticated traveler books available seats and cancels reservation
    Given I am signed in as "alice" with a valid JWT session
    When I search the catalog for "Frankfurt"
    And I create a reservation for 2 seats on "FLT-BLR-FRA-101"
    Then the booking is confirmed with status "CONFIRMED"
    And the available seats for "FLT-BLR-FRA-101" decrement atomically by 2 in UI and SQLite
    And an audit_logs entry "BOOKING_CREATED" is recorded with the request ID
    When I cancel the reservation from My Bookings
    Then the booking status becomes "CANCELLED"
    And the available seats for "FLT-BLR-FRA-101" are restored in SQLite
    And an audit_logs entry "BOOKING_CANCELLED" is recorded

  @negative @api
  Scenario: Out-of-stock reservation is rejected without corrupting inventory
    Given I am authenticated via POST /api/auth/login
    When I submit a booking for sold-out package "PKG-LON-ROM-802"
    Then the API responds with HTTP 409 Conflict
    And no booking row is inserted into SQLite

  @negative @auth
  Scenario: Protected booking endpoints reject missing, expired, or tampered JWT tokens
    When a client calls GET /api/bookings or POST /api/bookings without a valid Bearer JWT
    Then the API responds with HTTP 401 Unauthorized

  @negative @validation
  Scenario: Invalid booking payloads are rejected with 422 Unprocessable Entity
    Given I am authenticated via POST /api/auth/login
    When I submit a booking with 0 seats or a 1-character passenger name
    Then the API responds with HTTP 422 Unprocessable Entity

  @resilience @chaos
  Scenario: Controlled fault injection is caught by automated checks and diagnosed via X-Request-ID
    Given CHAOS_MODE is set to "db_inventory_leak" or "checkout_500"
    When a booking lifecycle test executes against the SUT
    Then the automated verification catches the regression
    And the Agentic Triage Engine correlates the X-Request-ID, logs/app.jsonl, and SQLite state into an RCA ticket
