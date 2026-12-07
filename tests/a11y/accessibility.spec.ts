import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '../fixtures/testFixtures';

const WCAG_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];

function formatViolations(
  violations: Array<{ id: string; impact?: string | null; description: string; nodes: unknown[] }>
): string {
  return violations
    .map((v) => `[${v.impact ?? 'unknown'}] ${v.id}: ${v.description} (${v.nodes.length} node(s))`)
    .join('\n');
}

test.describe('WCAG 2.1 AA Accessibility Suite', () => {
  test('login view has zero critical or serious WCAG 2.1 AA violations @a11y @regression', async ({
    page,
    loginPage,
  }) => {
    await loginPage.gotoHome();
    await loginPage.expectLoginViewVisible();

    const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
    const blocking = results.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');
    expect(blocking, formatViolations(blocking)).toEqual([]);
  });

  test('catalog view, booking modal, and bookings view have zero critical or serious WCAG 2.1 AA violations @a11y @regression', async ({
    page,
    authenticatedPage: _authenticatedPage,
    catalogPage,
    bookingsPage,
  }) => {
    // 1. Catalog view
    await catalogPage.expectItemVisible(1);
    const catalogScan = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
    const catalogBlocking = catalogScan.violations.filter(
      (v) => v.impact === 'critical' || v.impact === 'serious'
    );
    expect(catalogBlocking, formatViolations(catalogBlocking)).toEqual([]);

    // 2. Booking checkout modal
    await catalogPage.openBookingModal(1);
    const modalScan = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
    const modalBlocking = modalScan.violations.filter(
      (v) => v.impact === 'critical' || v.impact === 'serious'
    );
    expect(modalBlocking, formatViolations(modalBlocking)).toEqual([]);
    await catalogPage.closeModal();

    // 3. My Bookings view
    await catalogPage.navigateToBookings();
    await expect(bookingsPage.bookingsView).toBeVisible();
    const bookingsScan = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
    const bookingsBlocking = bookingsScan.violations.filter(
      (v) => v.impact === 'critical' || v.impact === 'serious'
    );
    expect(bookingsBlocking, formatViolations(bookingsBlocking)).toEqual([]);
  });
});
