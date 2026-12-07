import { expect, Locator, Page } from '@playwright/test';
import { BasePage } from './BasePage';

export class BookingsPage extends BasePage {
  readonly bookingsView: Locator;
  readonly bookingsList: Locator;
  readonly bookingsError: Locator;
  readonly refreshButton: Locator;
  readonly emptyState: Locator;

  constructor(page: Page) {
    super(page);
    this.bookingsView = page.getByTestId('bookings-view');
    this.bookingsList = page.getByTestId('bookings-list');
    this.bookingsError = page.getByTestId('bookings-error');
    this.refreshButton = page.getByTestId('refresh-bookings-btn');
    this.emptyState = page.getByTestId('bookings-empty');
  }

  bookingRow(bookingId: number): Locator {
    return this.page.getByTestId(`booking-row-${bookingId}`);
  }

  bookingStatus(bookingId: number): Locator {
    return this.page.getByTestId(`booking-status-${bookingId}`);
  }

  cancelBookingButton(bookingId: number): Locator {
    return this.page.getByTestId(`cancel-booking-btn-${bookingId}`);
  }

  async expectBookingVisible(bookingId: number): Promise<void> {
    await expect(this.bookingRow(bookingId)).toBeVisible();
  }

  async expectBookingStatus(bookingId: number, status: 'CONFIRMED' | 'CANCELLED'): Promise<void> {
    await expect(this.bookingStatus(bookingId)).toHaveText(status);
  }

  async cancelBooking(bookingId: number): Promise<void> {
    await this.cancelBookingButton(bookingId).click();
  }

  async expectBookingsError(expectedSubstring: string): Promise<void> {
    await expect(this.bookingsError).toBeVisible();
    await expect(this.bookingsError).toContainText(expectedSubstring);
  }
}
