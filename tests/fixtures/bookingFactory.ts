import { SentinelApiClient } from './apiClient';

export interface BookingSeedPayload {
  item_id: number;
  seats: number;
  passenger_name: string;
}

export class BookingFactory {
  private readonly createdBookingIds: number[] = [];
  private sequence = 0;

  buildBookingPayload(overrides: Partial<BookingSeedPayload> = {}): BookingSeedPayload {
    this.sequence += 1;
    return {
      item_id: overrides.item_id ?? 1,
      seats: overrides.seats ?? 1,
      passenger_name: overrides.passenger_name ?? `Sentinel Passenger ${this.sequence}`,
    };
  }

  trackBooking(bookingId: number): void {
    if (!this.createdBookingIds.includes(bookingId)) {
      this.createdBookingIds.push(bookingId);
    }
  }

  async cleanup(apiClient: SentinelApiClient): Promise<void> {
    if (this.createdBookingIds.length === 0) return;
    await apiClient.login('alice', 'SentinelPass123!');
    for (const id of [...this.createdBookingIds]) {
      const existing = await apiClient.getBooking(id);
      if (existing.ok && existing.data.status === 'CONFIRMED') {
        await apiClient.cancelBooking(id);
      }
    }
    this.createdBookingIds.length = 0;
  }
}
