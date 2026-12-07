import { test } from '../fixtures/testFixtures';

test.describe('UI Negative Flows & Network Mocking Resilience', () => {
  test('invalid credentials display accessible error alert @negative @e2e @regression', async ({
    loginPage,
  }) => {
    await loginPage.gotoHome();
    await loginPage.login('alice', 'WrongPassword999!');
    await loginPage.expectLoginError('Invalid username or password');
  });

  test('booking form validates passenger name and seat bounds before submit @negative @e2e @regression', async ({
    authenticatedPage: _authenticatedPage,
    catalogPage,
  }) => {
    await catalogPage.openBookingModal(1);
    await catalogPage.fillAndConfirmBooking('A', 1);
    await catalogPage.expectBookingError('Passenger name must be at least 2 characters.');

    await catalogPage.fillAndConfirmBooking('Alice Valid', 0);
    await catalogPage.expectBookingError('Seats must be a whole number between 1 and 10.');

    await catalogPage.closeModal();
  });

  test('expired or tampered localStorage token redirects cleanly to login view @negative @e2e @regression', async ({
    page,
    loginPage,
  }) => {
    await loginPage.gotoHome();
    await page.evaluate(() => {
      localStorage.setItem('sentinel_access_token', 'tampered.invalid.jwt');
      localStorage.setItem('sentinel_user', JSON.stringify({ username: 'alice', full_name: 'Alice Mercer' }));
    });
    await page.reload();
    await loginPage.expectLoginViewVisible();
  });

  test('UI handles mocked 500 server failure and network abort gracefully @negative @e2e @regression', async ({
    page,
    authenticatedPage: _authenticatedPage,
    catalogPage,
  }) => {
    // 1. Mock 500 Internal Server Error on POST /api/bookings
    await page.route('**/api/bookings', async (route) => {
      if (route.request().method() === 'POST') {
        await route.fulfill({
          status: 500,
          contentType: 'application/json',
          headers: { 'X-Request-ID': 'req-mocked-500' },
          body: JSON.stringify({ detail: 'Simulated upstream checkout outage' }),
        });
        return;
      }
      await route.continue();
    });

    await catalogPage.openBookingModal(1);
    await catalogPage.fillAndConfirmBooking('Resilience Tester', 1);
    await catalogPage.expectBookingError('Simulated upstream checkout outage');
    await catalogPage.closeModal();

    // 2. Mock network abort on GET /api/items
    await page.unroute('**/api/bookings');
    await page.route('**/api/items*', async (route) => {
      await route.abort('failed');
    });

    await catalogPage.search('Zurich');
    await catalogPage.expectCatalogError('Unable to load inventory');
  });
});
