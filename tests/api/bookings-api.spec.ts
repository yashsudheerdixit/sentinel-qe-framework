import crypto from 'node:crypto';
import { z } from 'zod';
import { expect, test } from '../fixtures/testFixtures';

const HealthSchema = z.object({
  status: z.literal('ok'),
  service: z.literal('sentinel-sut'),
  chaos_mode: z.enum(['none', 'db_inventory_leak', 'checkout_500']),
  db_ok: z.literal(true),
  request_id: z.string().min(5),
});

const LoginSchema = z.object({
  access_token: z.string().min(20),
  token_type: z.literal('bearer'),
  expires_in: z.number().int().positive(),
  user: z.object({
    id: z.number().int().positive(),
    username: z.string(),
    email: z.string().email(),
    full_name: z.string(),
    role: z.string(),
  }),
});

const InventoryItemSchema = z.object({
  id: z.number().int().positive(),
  sku: z.string().min(3),
  title: z.string().min(3),
  category: z.enum(['FLIGHT', 'RAIL', 'PACKAGE', 'LOUNGE']),
  origin: z.string(),
  destination: z.string(),
  price_cents: z.number().int().nonnegative(),
  available_seats: z.number().int().nonnegative(),
  total_seats: z.number().int().nonnegative(),
  description: z.string(),
  updated_at: z.string(),
});

const BookingSchema = z.object({
  id: z.number().int().positive(),
  booking_ref: z.string().regex(/^SNT-[A-F0-9]{6}$/),
  user_id: z.number().int().positive(),
  item_id: z.number().int().positive(),
  item_sku: z.string(),
  item_title: z.string(),
  item_category: z.string(),
  seats: z.number().int().positive(),
  total_price_cents: z.number().int().nonnegative(),
  status: z.enum(['CONFIRMED', 'CANCELLED']),
  passenger_name: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
});

function buildExpiredJwt(): string {
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url');
  const past = Math.floor(Date.now() / 1000) - 3600;
  const payload = Buffer.from(
    JSON.stringify({ sub: '1', username: 'alice', role: 'customer', iat: past - 60, exp: past })
  ).toString('base64url');
  const secret = process.env.SENTINEL_JWT_SECRET || 'sentinel-qe-dev-secret-key-2026-hmac-sha256';
  const signature = crypto.createHmac('sha256', secret).update(`${header}.${payload}`).digest('base64url');
  return `${header}.${payload}.${signature}`;
}

test.describe('Bookings REST API Contract, Auth, DB & SLA Suite', () => {
  test('GET /health and GET /api/items conform to strict Zod contract and latency SLA @smoke @api', async ({
    apiClient,
  }) => {
    const healthRes = await apiClient.health();
    expect(healthRes.status).toBe(200);
    expect(healthRes.requestId).toBeTruthy();
    expect(healthRes.durationMs).toBeLessThan(250);
    HealthSchema.parse(healthRes.data);

    const itemsRes = await apiClient.getItems({ category: 'FLIGHT', available_only: true });
    expect(itemsRes.status).toBe(200);
    expect(itemsRes.durationMs).toBeLessThan(250);
    expect(itemsRes.data.items.length).toBeGreaterThan(0);
    for (const item of itemsRes.data.items) {
      InventoryItemSchema.parse(item);
      expect(item.category).toBe('FLIGHT');
      expect(item.available_seats).toBeGreaterThan(0);
    }
  });

  test('POST/GET/DELETE /api/bookings validates contract, atomic DB inventory, and audit logs @smoke @api @db @regression', async ({
    apiClient,
    dbVerifier,
    bookingFactory,
  }) => {
    const loginRes = await apiClient.login('alice', 'SentinelPass123!');
    expect(loginRes.status).toBe(200);
    LoginSchema.parse(loginRes.data);

    const targetItemId = 4; // RAIL-PAR-NCE-401
    const beforeItem = dbVerifier.getItemById(targetItemId);
    expect(beforeItem).not.toBeNull();
    const initialSeats = beforeItem!.available_seats;

    const payload = bookingFactory.buildBookingPayload({
      item_id: targetItemId,
      seats: 2,
      passenger_name: 'API Contract Traveler',
    });

    const createRes = await apiClient.createBooking(payload);
    expect(createRes.status, `Unexpected status (Request-ID: ${createRes.requestId})`).toBe(201);
    expect(createRes.durationMs).toBeLessThan(250);
    const created = BookingSchema.parse(createRes.data);
    bookingFactory.trackBooking(created.id);

    // Verify DB seat decrement and audit log
    const afterCreateItem = dbVerifier.getItemById(targetItemId);
    expect(afterCreateItem!.available_seats).toBe(initialSeats - 2);
    const auditsAfterCreate = dbVerifier.getAuditLogs('booking', created.id);
    expect(auditsAfterCreate.some((a) => a.action === 'BOOKING_CREATED' && a.request_id === createRes.requestId)).toBe(
      true
    );

    // Fetch single + list
    const getRes = await apiClient.getBooking(created.id);
    expect(getRes.status).toBe(200);
    BookingSchema.parse(getRes.data);

    const listRes = await apiClient.getBookings();
    expect(listRes.status).toBe(200);
    expect(listRes.data.bookings.some((b) => b.id === created.id)).toBe(true);

    // Cancel and verify restoration
    const cancelRes = await apiClient.cancelBooking(created.id);
    expect(cancelRes.status).toBe(200);
    const cancelled = BookingSchema.parse(cancelRes.data);
    expect(cancelled.status).toBe('CANCELLED');

    const restoredItem = dbVerifier.getItemById(targetItemId);
    expect(restoredItem!.available_seats).toBe(initialSeats);

    const integrity = dbVerifier.checkIntegrity();
    expect(integrity.healthy, `DB integrity failure: ${integrity.anomalies.join('; ')}`).toBe(true);
  });

  test('protected endpoints reject missing, tampered, and expired JWT tokens with 401 @api @negative @regression', async ({
    apiClient,
  }) => {
    const missingTokenRes = await apiClient.getBookings(null);
    expect(missingTokenRes.status).toBe(401);

    const tamperedRes = await apiClient.createBooking(
      { item_id: 1, seats: 1, passenger_name: 'Tampered Token' },
      { tokenOverride: 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.invalid_sig' }
    );
    expect(tamperedRes.status).toBe(401);

    const expiredToken = buildExpiredJwt();
    const expiredRes = await apiClient.getBookings(expiredToken);
    expect(expiredRes.status).toBe(401);
  });

  test('out-of-stock returns 409 and invalid booking payloads return 422 @api @negative @regression', async ({
    apiClient,
  }) => {
    await apiClient.login('alice', 'SentinelPass123!');

    // Item 10 is seeded sold-out (0 seats available)
    const soldOutRes = await apiClient.createBooking({
      item_id: 10,
      seats: 1,
      passenger_name: 'Late Booker',
    });
    expect(soldOutRes.status).toBe(409);

    // Item 9 has 2 seats; requesting 5 must fail with 409
    const insufficientRes = await apiClient.createBooking({
      item_id: 9,
      seats: 5,
      passenger_name: 'Group Traveler',
    });
    expect(insufficientRes.status).toBe(409);

    // Invalid seats (0) -> 422
    const invalidSeatsRes = await apiClient.createBooking({
      item_id: 1,
      seats: 0,
      passenger_name: 'Zero Seats',
    });
    expect(invalidSeatsRes.status).toBe(422);

    // Invalid passenger name (too short) -> 422
    const invalidNameRes = await apiClient.createBooking({
      item_id: 1,
      seats: 1,
      passenger_name: 'X',
    });
    expect(invalidNameRes.status).toBe(422);

    // Unknown item -> 404
    const missingItemRes = await apiClient.createBooking({
      item_id: 9999,
      seats: 1,
      passenger_name: 'Ghost Route',
    });
    expect(missingItemRes.status).toBe(404);
  });
});
