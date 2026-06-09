import http from 'k6/http';
import { check } from 'k6';

const TARGET = __ENV.TARGET_URL || 'http://localhost:8085';

export const options = {
  vus: 20,
  duration: '30s',
  thresholds: { http_req_duration: ['p(95)<200'] },
};

export default function () {
  const res = http.post(
    `${TARGET}/api/shorten`,
    JSON.stringify({ url: `https://example.com/${Math.random()}` }),
    { headers: { 'Content-Type': 'application/json' } },
  );
  check(res, { 'status is 201': (r) => r.status === 201 });
}
