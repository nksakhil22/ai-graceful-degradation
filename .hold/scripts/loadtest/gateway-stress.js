import http from 'k6/http';
import { check } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '1m',  target: 100 },
    { duration: '2m',  target: 200 },
    { duration: '30s', target: 0 },
  ],
};

const BASE = __ENV.BASE_URL || 'http://localhost:8080';

export default function () {
  const endpoints = ['/users/1', '/products/', '/orders/', '/payments/'];
  const p = endpoints[Math.floor(Math.random() * endpoints.length)];
  const r = http.get(`${BASE}${p}`);
  check(r, { 'ok': (x) => x.status < 500 });
}
