// k6 performance smoke — REQ-NFR-03 (p95 < 300 ms for non-AI reads, error rate < 1%).
//   k6 run -e BASE_URL=http://localhost:8000 tests/perf/smoke.js
//   k6 run -e BASE_URL=https://api.insurasafe.example -e READ_ONLY=1 tests/perf/smoke.js   (production: no writes)
import http from 'k6/http';
import { check, group, sleep } from 'k6';

const BASE = __ENV.BASE_URL || 'http://localhost:8000';
const READ_ONLY = __ENV.READ_ONLY === '1';

export const options = {
  scenarios: {
    browse: { executor: 'constant-vus', vus: 10, duration: '1m', exec: 'browse' },
    ...(READ_ONLY ? {} : { quote: { executor: 'ramping-vus', startVUs: 1, stages: [{ duration: '30s', target: 5 }, { duration: '30s', target: 5 }], exec: 'quote' } }),
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{kind:read}': ['p(95)<300'],
    'http_req_duration{kind:write}': ['p(95)<800'],
    checks: ['rate>0.99'],
  },
};

const json = { headers: { 'Content-Type': 'application/json' } };

export function setup() {
  if (READ_ONLY) return {};
  const email = `k6.${Date.now()}@example.com`;
  const password = 'K6-Perf-Passw0rd!';
  http.post(`${BASE}/v1/auth/register`, JSON.stringify({ email, password, first_name: 'K6', last_name: 'Perf', accept_terms_version: 'v1' }), json);
  const r = http.post(`${BASE}/v1/auth/login`, JSON.stringify({ email, password }), json);
  return { token: r.json('access_token') };
}

export function browse() {
  group('catalogue', () => {
    const r = http.get(`${BASE}/v1/products`, { tags: { kind: 'read' } });
    check(r, { 'products 200': (x) => x.status === 200 });
    const body = r.json();
    const items = Array.isArray(body) ? body : (body.items || []);
    if (items.length) {
      const code = items[Math.floor(Math.random() * items.length)].code;
      check(http.get(`${BASE}/v1/products/${code}`, { tags: { kind: 'read' } }), { 'product 200': (x) => x.status === 200 });
    }
    check(http.get(`${BASE}/.well-known/jwks.json`, { tags: { kind: 'read' } }), { 'jwks 200': (x) => x.status === 200 });
  });
  sleep(1);
}

export function quote(data) {
  if (!data.token) return;
  const auth = { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${data.token}`, 'Idempotency-Key': `${__VU}-${__ITER}-${Date.now()}` }, tags: { kind: 'write' } };
  const body = { product_code: 'CYB-PERS', sum_insured: '200000', risk_details: { age: 30, mfa_enabled: true } };
  const r = http.post(`${BASE}/v1/quotes`, JSON.stringify(body), auth);
  check(r, { 'quote 201': (x) => x.status === 201 });
  sleep(1);
}
