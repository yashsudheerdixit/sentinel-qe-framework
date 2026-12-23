import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const TEST_USER = __ENV.TEST_USER || 'alice';
const TEST_PASSWORD = __ENV.TEST_PASSWORD || '';

export const options = {
  stages: [
    { duration: '10s', target: 10 },
    { duration: '20s', target: 20 },
    { duration: '10s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<250'],
    http_req_failed: ['rate<0.01'],
  },
};

export default function () {
  const loginRes = http.post(
    `${BASE_URL}/api/auth/login`,
    JSON.stringify({ username: TEST_USER, password: TEST_PASSWORD }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  check(loginRes, { 'login status is 200': (r) => r.status === 200 });

  const token = loginRes.json('access_token');
  const authHeaders = {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
  };

  const itemsRes = http.get(`${BASE_URL}/api/items?available_only=true`, { headers: authHeaders });
  check(itemsRes, { 'items status is 200': (r) => r.status === 200 });

  const itemId = (__VU % 5) + 1;
  const createRes = http.post(
    `${BASE_URL}/api/bookings`,
    JSON.stringify({
      item_id: itemId,
      seats: 1,
      passenger_name: `k6 User ${__VU}-${__ITER}`,
    }),
    { headers: authHeaders }
  );
  check(createRes, { 'create booking status is 201': (r) => r.status === 201 });

  const bookingId = createRes.json('id');
  if (bookingId) {
    const delRes = http.del(`${BASE_URL}/api/bookings/${bookingId}`, null, { headers: authHeaders });
    check(delRes, { 'cancel booking status is 200': (r) => r.status === 200 });
  }

  sleep(0.1);
}
