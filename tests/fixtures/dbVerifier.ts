import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

export interface InventoryItemRow {
  id: number;
  sku: string;
  title: string;
  category: string;
  origin: string;
  destination: string;
  price_cents: number;
  available_seats: number;
  total_seats: number;
}

export interface BookingRow {
  id: number;
  booking_ref: string;
  user_id: number;
  item_id: number;
  seats: number;
  total_price_cents: number;
  status: 'CONFIRMED' | 'CANCELLED';
  passenger_name: string;
}

export interface AuditLogRow {
  id: number;
  entity_type: string;
  entity_id: number;
  action: string;
  actor_user_id: number;
  request_id: string;
  details: string;
  created_at: string;
}

export interface DbIntegrityReport {
  healthy: boolean;
  anomalies: string[];
}

function resolvePythonBin(): string {
  if (process.env.PYTHON_BIN) {
    return process.env.PYTHON_BIN;
  }
  const repoRoot = path.resolve(__dirname, '..', '..');
  const winVenv = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(winVenv)) {
    return winVenv;
  }
  const unixVenv = path.join(repoRoot, '.venv', 'bin', 'python');
  if (fs.existsSync(unixVenv)) {
    return unixVenv;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

export class DbVerifier {
  private readonly pythonBin: string;
  private readonly repoRoot: string;

  constructor() {
    this.pythonBin = resolvePythonBin();
    this.repoRoot = path.resolve(__dirname, '..', '..');
  }

  private query<T>(payload: Record<string, unknown>): T {
    const stdout = execFileSync(this.pythonBin, ['-m', 'sut.db_query'], {
      cwd: this.repoRoot,
      input: JSON.stringify(payload),
      encoding: 'utf-8',
    });
    return JSON.parse(stdout) as T;
  }

  getItemById(itemId: number): InventoryItemRow | null {
    return this.query<InventoryItemRow | null>({ action: 'get_item', item_id: itemId });
  }

  getBookingById(bookingId: number): BookingRow | null {
    return this.query<BookingRow | null>({ action: 'get_booking', booking_id: bookingId });
  }

  getLatestBookingForUser(userId: number): BookingRow | null {
    return this.query<BookingRow | null>({ action: 'get_latest_booking_for_user', user_id: userId });
  }

  getAuditLogs(entityType: string, entityId: number): AuditLogRow[] {
    return this.query<AuditLogRow[]>({
      action: 'get_audit_logs',
      entity_type: entityType,
      entity_id: entityId,
    });
  }

  checkIntegrity(): DbIntegrityReport {
    return this.query<DbIntegrityReport>({ action: 'integrity' });
  }
}
