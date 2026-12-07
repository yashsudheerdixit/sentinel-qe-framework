import { expect, Locator, Page } from '@playwright/test';
import { BasePage } from './BasePage';

export class CatalogPage extends BasePage {
  readonly catalogView: Locator;
  readonly searchInput: Locator;
  readonly categoryFilter: Locator;
  readonly availableOnlyCheckbox: Locator;
  readonly catalogGrid: Locator;
  readonly catalogError: Locator;
  readonly emptyState: Locator;

  readonly bookingModal: Locator;
  readonly passengerNameInput: Locator;
  readonly seatsInput: Locator;
  readonly confirmBookingBtn: Locator;
  readonly closeModalBtn: Locator;
  readonly cancelModalBtn: Locator;
  readonly bookingError: Locator;

  constructor(page: Page) {
    super(page);
    this.catalogView = page.getByTestId('catalog-view');
    this.searchInput = page.getByTestId('search-input');
    this.categoryFilter = page.getByTestId('category-filter');
    this.availableOnlyCheckbox = page.getByTestId('available-only-checkbox');
    this.catalogGrid = page.getByTestId('catalog-grid');
    this.catalogError = page.getByTestId('catalog-error');
    this.emptyState = page.getByTestId('catalog-empty');

    this.bookingModal = page.getByTestId('booking-modal');
    this.passengerNameInput = page.getByTestId('passenger-name-input');
    this.seatsInput = page.getByTestId('seats-input');
    this.confirmBookingBtn = page.getByTestId('confirm-booking-btn');
    this.closeModalBtn = page.getByTestId('close-modal-btn');
    this.cancelModalBtn = page.getByTestId('cancel-modal-btn');
    this.bookingError = page.getByTestId('booking-error');
  }

  itemCard(itemId: number): Locator {
    return this.page.getByTestId(`item-card-${itemId}`);
  }

  itemSeatsLabel(itemId: number): Locator {
    return this.page.getByTestId(`item-seats-${itemId}`);
  }

  bookButton(itemId: number): Locator {
    return this.page.getByTestId(`book-btn-${itemId}`);
  }

  async search(query: string): Promise<void> {
    await this.searchInput.fill(query);
  }

  async filterByCategory(category: 'ALL' | 'FLIGHT' | 'RAIL' | 'PACKAGE' | 'LOUNGE'): Promise<void> {
    await this.categoryFilter.selectOption(category);
  }

  async setAvailableOnly(checked: boolean): Promise<void> {
    await this.availableOnlyCheckbox.setChecked(checked);
  }

  async expectItemVisible(itemId: number): Promise<void> {
    await expect(this.itemCard(itemId)).toBeVisible();
  }

  async expectItemNotVisible(itemId: number): Promise<void> {
    await expect(this.itemCard(itemId)).toBeHidden();
  }

  async expectItemAvailableSeats(itemId: number, expectedSeats: number): Promise<void> {
    await expect(this.itemSeatsLabel(itemId)).toContainText(`${expectedSeats} of `);
  }

  async expectBookButtonDisabled(itemId: number): Promise<void> {
    await expect(this.bookButton(itemId)).toBeDisabled();
  }

  async openBookingModal(itemId: number): Promise<void> {
    await this.bookButton(itemId).click();
    await expect(this.bookingModal).toBeVisible();
  }

  async fillAndConfirmBooking(passengerName: string, seats: number): Promise<void> {
    await this.passengerNameInput.fill(passengerName);
    await this.seatsInput.fill(String(seats));
    await this.confirmBookingBtn.click();
  }

  async closeModal(): Promise<void> {
    await this.closeModalBtn.click();
    await expect(this.bookingModal).toBeHidden();
  }

  async expectBookingError(expectedSubstring: string): Promise<void> {
    await expect(this.bookingError).toBeVisible();
    await expect(this.bookingError).toContainText(expectedSubstring);
  }

  async expectCatalogError(expectedSubstring: string): Promise<void> {
    await expect(this.catalogError).toBeVisible();
    await expect(this.catalogError).toContainText(expectedSubstring);
  }
}
