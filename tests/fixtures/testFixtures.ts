import { test as base, expect, Page } from '@playwright/test';
import { BookingsPage } from '../pages/BookingsPage';
import { CatalogPage } from '../pages/CatalogPage';
import { LoginPage } from '../pages/LoginPage';
import { SentinelApiClient } from './apiClient';
import { BookingFactory } from './bookingFactory';
import { DbVerifier } from './dbVerifier';

export interface SentinelFixtures {
  loginPage: LoginPage;
  catalogPage: CatalogPage;
  bookingsPage: BookingsPage;
  authenticatedPage: Page;
  apiClient: SentinelApiClient;
  dbVerifier: DbVerifier;
  bookingFactory: BookingFactory;
}

export const test = base.extend<SentinelFixtures>({
  loginPage: async ({ page }, use, testInfo) => {
    const lp = new LoginPage(page);
    await use(lp);
    lp.attachCapturedRequestIds(testInfo);
  },

  catalogPage: async ({ page }, use, testInfo) => {
    const cp = new CatalogPage(page);
    await use(cp);
    cp.attachCapturedRequestIds(testInfo);
  },

  bookingsPage: async ({ page }, use, testInfo) => {
    const bp = new BookingsPage(page);
    await use(bp);
    bp.attachCapturedRequestIds(testInfo);
  },

  authenticatedPage: async ({ page }, use) => {
    const lp = new LoginPage(page);
    await lp.gotoHome();
    await lp.login('alice', 'SentinelPass123!');
    await lp.expectLoggedInAs('alice');
    await use(page);
  },

  apiClient: async ({ request }, use, testInfo) => {
    const client = new SentinelApiClient(request, testInfo);
    await use(client);
  },

  dbVerifier: async ({}, use) => {
    await use(new DbVerifier());
  },

  bookingFactory: async ({ apiClient }, use) => {
    const factory = new BookingFactory();
    await use(factory);
    await factory.cleanup(apiClient);
  },
});

export { expect };
