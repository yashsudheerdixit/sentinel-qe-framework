import { APIRequestContext, TestInfo } from '@playwright/test';

export interface ApiResponseWrapper<T = unknown> {
  status: number;
  ok: boolean;
  data: T;
  requestId: string;
  durationMs: number;
  headers: Record<string, string>;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: {
    id: number;
    username: string;
    email: string;
    full_name: string;
    role: string;
  };
}

export interface InventoryItem {
  id: number;
  sku: string;
  title: string;
  category: string;
  origin: string;
  destination: string;
  price_cents: number;
  available_seats: number;
  total_seats: number;
  description: string;
  updated_at: string;
}

export interface Booking {
  id: number;
  booking_ref: string;
  user_id: number;
  item_id: number;
  item_sku: string;
  item_title: string;
  item_category: string;
  seats: number;
  total_price_cents: number;
  status: 'CONFIRMED' | 'CANCELLED';
  passenger_name: string;
  created_at: string;
  updated_at: string;
}

export class SentinelApiClient {
  private readonly request: APIRequestContext;
  private readonly testInfo?: TestInfo;
  private authToken: string | null = null;
  readonly capturedRequestIds: string[] = [];

  constructor(request: APIRequestContext, testInfo?: TestInfo) {
    this.request = request;
    this.testInfo = testInfo;
  }

  setToken(token: string | null): void {
    this.authToken = token;
  }

  private recordRequestId(requestId: string): void {
    if (!requestId) return;
    if (!this.capturedRequestIds.includes(requestId)) {
      this.capturedRequestIds.push(requestId);
      if (this.testInfo) {
        this.testInfo.annotations.push({
          type: 'x-request-id',
          description: requestId,
        });
      }
    }
  }

  private async call<T>(
    method: 'GET' | 'POST' | 'DELETE',
    url: string,
    options: {
      data?: unknown;
      headers?: Record<string, string>;
      tokenOverride?: string | null;
    } = {}
  ): Promise<ApiResponseWrapper<T>> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    };

    const effectiveToken = options.tokenOverride !== undefined ? options.tokenOverride : this.authToken;
    if (effectiveToken) {
      headers['Authorization'] = `Bearer ${effectiveToken}`;
    }

    const start = performance.now();
    const res = await this.request.fetch(url, {
      method,
      headers,
      data: options.data !== undefined ? options.data : undefined,
    });
    const durationMs = performance.now() - start;

    const resHeaders = res.headers();
    const requestId = resHeaders['x-request-id'] || '';
    this.recordRequestId(requestId);

    let parsed: unknown = null;
    try {
      parsed = await res.json();
    } catch {
      parsed = await res.text();
    }

    return {
      status: res.status(),
      ok: res.ok(),
      data: parsed as T,
      requestId,
      durationMs,
      headers: resHeaders,
    };
  }

  async health(): Promise<ApiResponseWrapper<{ status: string; service: string; chaos_mode: string; db_ok: boolean }>> {
    return this.call('GET', '/health');
  }

  async login(username: string, password: string): Promise<ApiResponseWrapper<LoginResponse>> {
    const res = await this.call<LoginResponse>('POST', '/api/auth/login', {
      data: { username, password },
      tokenOverride: null,
    });
    if (res.ok && res.data?.access_token) {
      this.authToken = res.data.access_token;
    }
    return res;
  }

  async getItems(params?: {
    q?: string;
    category?: string;
    available_only?: boolean;
  }): Promise<ApiResponseWrapper<{ items: InventoryItem[]; total: number }>> {
    const qs = new URLSearchParams();
    if (params?.q) qs.set('q', params.q);
    if (params?.category) qs.set('category', params.category);
    if (params?.available_only) qs.set('available_only', 'true');
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.call('GET', `/api/items${suffix}`);
  }

  async getItem(itemId: number): Promise<ApiResponseWrapper<InventoryItem>> {
    return this.call('GET', `/api/items/${itemId}`);
  }

  async createBooking(
    payload: { item_id: number; seats: number; passenger_name: string } | Record<string, unknown>,
    options: { tokenOverride?: string | null; chaosMode?: string } = {}
  ): Promise<ApiResponseWrapper<Booking>> {
    const headers: Record<string, string> = {};
    if (options.chaosMode) {
      headers['X-Chaos-Mode'] = options.chaosMode;
    }
    return this.call('POST', '/api/bookings', {
      data: payload,
      headers,
      tokenOverride: options.tokenOverride,
    });
  }

  async getBookings(tokenOverride?: string | null): Promise<ApiResponseWrapper<{ bookings: Booking[]; total: number }>> {
    return this.call('GET', '/api/bookings', { tokenOverride });
  }

  async getBooking(bookingId: number, tokenOverride?: string | null): Promise<ApiResponseWrapper<Booking>> {
    return this.call('GET', `/api/bookings/${bookingId}`, { tokenOverride });
  }

  async cancelBooking(bookingId: number, tokenOverride?: string | null): Promise<ApiResponseWrapper<Booking>> {
    return this.call('DELETE', `/api/bookings/${bookingId}`, { tokenOverride });
  }
}
