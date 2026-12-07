import { expect, Locator, Page, TestInfo } from '@playwright/test';

export class BasePage {
  readonly page: Page;
  readonly capturedRequestIds: string[] = [];

  constructor(page: Page) {
    this.page = page;
    this.page.on('response', (response) => {
      if (response.url().includes('/api/')) {
        const reqId = response.headers()['x-request-id'];
        if (reqId && !this.capturedRequestIds.includes(reqId)) {
          this.capturedRequestIds.push(reqId);
        }
      }
    });
  }

  async gotoHome(): Promise<void> {
    await this.page.goto('/');
  }

  get toastNotification(): Locator {
    return this.page.getByTestId('toast-notification');
  }

  get navCatalogButton(): Locator {
    return this.page.getByTestId('nav-catalog');
  }

  get navBookingsButton(): Locator {
    return this.page.getByTestId('nav-bookings');
  }

  get logoutButton(): Locator {
    return this.page.getByTestId('logout-btn');
  }

  get userBadge(): Locator {
    return this.page.getByTestId('user-badge');
  }

  async navigateToCatalog(): Promise<void> {
    await this.navCatalogButton.click();
    await expect(this.page.getByTestId('catalog-view')).toBeVisible();
  }

  async navigateToBookings(): Promise<void> {
    await this.navBookingsButton.click();
    await expect(this.page.getByTestId('bookings-view')).toBeVisible();
  }

  async logout(): Promise<void> {
    await this.logoutButton.click();
    await expect(this.page.getByTestId('login-view')).toBeVisible();
  }

  async expectToastContains(text: string): Promise<void> {
    await expect(this.toastNotification).toBeVisible();
    await expect(this.toastNotification).toContainText(text);
  }

  attachCapturedRequestIds(testInfo: TestInfo): void {
    if (this.capturedRequestIds.length > 0) {
      testInfo.annotations.push({
        type: 'x-request-id',
        description: this.capturedRequestIds.join(','),
      });
    }
  }
}
