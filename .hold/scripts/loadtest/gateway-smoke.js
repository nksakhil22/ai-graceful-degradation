import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 5,
  duration: '30s',
};

const BASE = __ENV.BASE_URL || 'http://localhost:8080';

export default function () {
  const r = http.get(`${BASE}/users/1`);
  check(r, { 'status 200': (x) => x.status === 200 });
  sleep(1);
}
