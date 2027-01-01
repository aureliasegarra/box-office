// box-office v3: 1,000 fans go through the full journey at the same time.
// Login -> concert details -> book one seat -> pay.
// Local use only. Reset the data before each run: docker compose down -v && docker compose up -d
//   k6 run ticketing-v3.js                   -> everyone logs in AND buys at once
//   k6 run -e LOGIN=before ticketing-v3.js   -> everyone is already logged in when sales open
import http from 'k6/http';
import { sleep } from 'k6';
import exec from 'k6/execution';
import { Counter, Trend } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8002/api/v1';
const FANS = Number(__ENV.FANS || 1000);
const LOGIN_BEFORE = __ENV.LOGIN === 'before';
const WAIT = Number(__ENV.WAIT || 60); // seconds left for logins, with LOGIN=before
const PASSWORD = 'load-test-password';
const JSON_HEADERS = { 'Content-Type': 'application/json' };

const STEPS = ['login', 'concert', 'booking', 'payment', 'journey'];
const time = {};
STEPS.forEach((s) => { time[s] = new Trend(`t_${s}`, true); });
const paid = new Counter('seats_paid');
const gone = new Counter('seats_gone'); // as seen by the API at the end
const soldOut = new Counter('sold_out_responses');
const errors = new Counter('errors');

http.setResponseCallback(http.expectedStatuses(200, 201, 409)); // 409 = sold out

export const options = {
  setupTimeout: '10m',
  scenarios: { opening: { executor: 'per-vu-iterations', vus: FANS, iterations: 1, maxDuration: '5m' } },
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max', 'count'],
};

const email = (run, n) => `fan-${run}-${n}@example.com`;
const available = (c) => c.categories.reduce((sum, x) => sum + x.available, 0);

export function setup() {
  const list = http.get(`${BASE}/concerts`);
  if (list.status !== 200) throw new Error(`API not reachable at ${BASE}: ${list.status}`);
  const concert = http.get(`${BASE}/concerts/${list.json()[0].id}`).json();
  if (concert.categories.some((c) => c.available !== c.capacity))
    throw new Error('Some seats are already taken: run docker compose down -v, then docker compose up -d.');

  // Accounts are created before the test, 10 at a time, so they don't count in the results.
  const run = Date.now();
  for (let i = 1; i <= FANS; i += 10) {
    const batch = [];
    for (let n = i; n < i + 10 && n <= FANS; n++)
      batch.push(['POST', `${BASE}/auth/register`, JSON.stringify({ email: email(run, n), password: PASSWORD }), { headers: JSON_HEADERS }]);
    http.batch(batch).forEach((r) => { if (r.status !== 201) throw new Error(`Sign-up failed: ${r.status} ${r.body}`); });
  }
  return { run, id: concert.id, categories: concert.categories.map((c) => c.id), opensAt: Date.now() + WAIT * 1000, available: available(concert) };
}

function fail(step, r) {
  errors.add(1, { step });
  if (exec.vu.idInTest <= 5) console.error(`${step}: ${r.status} ${r.error || r.body}`);
}

export default function (data) {
  const n = exec.vu.idInTest;
  let start = Date.now();

  const login = http.post(`${BASE}/auth/login`, { username: email(data.run, n), password: PASSWORD }, { timeout: '120s' });
  time.login.add(login.timings.duration);
  if (login.status !== 200) return fail('login', login);
  const params = { headers: { ...JSON_HEADERS, Authorization: `Bearer ${login.json().access_token}` }, timeout: '120s' };

  if (LOGIN_BEFORE) {
    const left = data.opensAt - Date.now();
    if (left <= 0) return fail('login too slow, increase WAIT', login);
    sleep(left / 1000);
    start = Date.now();
  }

  const concert = http.get(`${BASE}/concerts/${data.id}`, params);
  time.concert.add(concert.timings.duration);
  if (concert.status !== 200) return fail('concert', concert);

  // One third of the fans goes for each category.
  const body = JSON.stringify({ category_id: data.categories[n % data.categories.length], quantity: 1 });
  const booking = http.post(`${BASE}/reservations`, body, params);
  time.booking.add(booking.timings.duration);
  if (booking.status === 409) { soldOut.add(1); time.journey.add(Date.now() - start); return; }
  if (booking.status !== 201) return fail('booking', booking);

  const payment = http.post(`${BASE}/reservations/${booking.json().id}/payment`, null, params);
  time.payment.add(payment.timings.duration);
  if (payment.status !== 200) return fail('payment', payment);
  paid.add(payment.json().tickets.length);
  time.journey.add(Date.now() - start);
}

export function teardown(data) {
  gone.add(data.available - available(http.get(`${BASE}/concerts/${data.id}`).json()));
}

export function handleSummary(data) {
  const value = (metric, stat) => (data.metrics[metric] && data.metrics[metric].values[stat]) || 0;
  const col = (x, width) => String(x).padStart(width);
  const a = value('seats_paid', 'count');
  const b = value('seats_gone', 'count');
  const out = ['',
    `  Login                ${LOGIN_BEFORE ? 'before sales open' : 'at the same time as everyone'}`,
    `  Fans                 ${FANS}`,
    `  Seats paid           ${a}`,
    `  Seats gone (API)     ${b}${a === b ? '' : '   <- gap to explain'}`,
    `  Sold out responses   ${value('sold_out_responses', 'count')}`,
    `  Errors               ${value('errors', 'count')}`, '',
    '  ' + 'step (ms)'.padEnd(14) + ['med', 'p95', 'p99', 'max', 'count'].map((x) => col(x, 9)).join('')];
  STEPS.forEach((s) => out.push('  ' + s.padEnd(14)
    + ['med', 'p(95)', 'p(99)', 'max', 'count'].map((stat) => col(Math.round(value(`t_${s}`, stat)), 9)).join('')));
  const result = { stdout: out.join('\n') + '\n\n' };
  if (__ENV.OUT) result[__ENV.OUT] = JSON.stringify(data, null, 2);
  return result;
}
