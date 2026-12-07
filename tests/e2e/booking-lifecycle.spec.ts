import { expect, test } from '../fixtures/testFixtures';

test.describe('Booking Lifecycle E2E + DB Validation', () => {
  test('full booking and cancellation lifecycle updates UI, inventory, and SQLite audit logs @smoke @e2e @db @regression', async ({
    loginPage,
    catalogPage,
    bookingsPage,
    dbVerifier,
    bookingFactory,
  }) => {
    const targetItemId = 1; // FLT-BLR-FRA-101
    const seatsToBook = 2;
    const passengerName = 'Alice Mercer E2E';

    const beforeItem = dbVerifier.getItemById(targetItemId);
    expect(beforeItem).not.toBeNull();
    const initialSeats = beforeItem!.available_seats;

    await loginPage.gotoHome();
    await loginPage.expectLoginViewVisible();
    await loginPage.login('alice', 'SentinelPass123!');
    await loginPage.expectLoggedInAs('alice');

    await catalogPage.search('Frankfurt');
    await catalogPage.expectItemVisible(targetItemId);
    await catalogPage.expectItemAvailableSeats(targetItemId, initialSeats);

    await catalogPage.openBookingModal(targetItemId);
    await catalogPage.fillAndConfirmBooking(passengerName, seatsToBook);
    await catalogPage.expectToastContains('confirmed');

    // UI inventory decrement
    await catalogPage.expectItemAvailableSeats(targetItemId, initialSeats - seatsToBook);

    // SQLite DB side-effect verification
    const afterBookItem = dbVerifier.getItemById(targetItemId);
    expect(afterBookItem!.available_seats).toBe(initialSeats - seatsToBook);

    const dbBooking = dbVerifier.getLatestBookingForUser(1);
    expect(dbBooking).not.toBeNull();
    expect(dbBooking!.status).toBe('CONFIRMED');
    expect(dbBooking!.seats).toBe(seatsToBook);
    expect(dbBooking!.passenger_name).toBe(passengerName);
    bookingFactory.trackBooking(dbBooking!.id);

    const createAudits = dbVerifier.getAuditLogs('booking', dbBooking!.id);
    expect(createAudits.some((row) => row.action === 'BOOKING_CREATED')).toBe(true);

    // Cancel from My Bookings UI and verify inventory restoration + audit trail
    await catalogPage.navigateToBookings();
    await bookingsPage.expectBookingVisible(dbBooking!.id);
    await bookingsPage.expectBookingStatus(dbBooking!.id, 'CONFIRMED');
    await bookingsPage.cancelBooking(dbBooking!.id);
    await bookingsPage.expectToastContains('cancelled and seats restored');
    await bookingsPage.expectBookingStatus(dbBooking!.id, 'CANCELLED');

    const restoredItem = dbVerifier.getItemById(targetItemId);
    expect(restoredItem!.available_seats).toBe(initialSeats);

    const cancelAudits = dbVerifier.getAuditLogs('booking', dbBooking!.id);
    expect(cancelAudits.some((row) => row.action === 'BOOKING_CANCELLED')).toBe(true);

    const integrity = dbVerifier.checkIntegrity();
    expect(integrity.healthy, `DB anomalies: ${integrity.anomalies.join('; ')}`).toBe(true);
  });

  test('catalog search, category filter, and available-only toggle filter results accurately @e2e @regression', async ({
    authenticatedPage: _authenticatedPage,
    catalogPage,
  }) => {
    await catalogPage.filterByCategory('RAIL');
    await catalogPage.expectItemVisible(4); // RAIL-PAR-NCE-401
    await catalogPage.expectItemNotVisible(1); // FLIGHT

    await catalogPage.filterByCategory('ALL');
    await catalogPage.search('Sold-Out');
    await catalogPage.expectItemVisible(10);
    await catalogPage.expectBookButtonDisabled(10);

    await catalogPage.setAvailableOnly(true);
    await expect(catalogPage.emptyState).toBeVisible();
  });
});
