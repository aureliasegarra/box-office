// Billetterie codée par l'IA : tient-elle, et vend-elle trop de billets ?
// Local uniquement. Avant chaque run : arrêter l'API, supprimer billetterie.db, relancer l'API.
//   k6 run billetterie.js                   -> 1 000 fans cliquent une fois, en même temps
//   k6 run -e MODE=limite billetterie.js    -> montée par paliers pour trouver la limite
import http from 'k6/http';
import { Counter } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8001';
const MODE = __ENV.MODE || 'ouverture';
const FANS = Number(__ENV.FANS || 1000);
const PALIERS = (__ENV.PALIERS || '50,100,200,400,800,1600').split(',').map(Number); // req/s
const DUREE = Number(__ENV.DUREE || 20);
const PAUSE = 5;

const vendus = new Counter('billets_vendus');
const complets = new Counter('reponses_complet');
const erreurs = new Counter('erreurs');

// 409 = « complet » : c'est une réponse normale, pas une panne.
http.setResponseCallback(http.expectedStatuses(200, 201, 409));

const scenarios = {};
const thresholds = {};
if (MODE === 'limite') {
  PALIERS.forEach((rps, i) => {
    const n = `p${rps}`;
    scenarios[n] = {
      executor: 'constant-arrival-rate', rate: rps, timeUnit: '2s', // 2 requêtes par itération
      duration: `${DUREE}s`, startTime: `${i * (DUREE + PAUSE)}s`, gracefulStop: `${PAUSE}s`,
      preAllocatedVUs: 200, maxVUs: 200,
    };
    // Seuils toujours vrais : ils gardent les chiffres de chaque palier.
    thresholds[`http_req_duration{scenario:${n}}`] = ['p(95)>=0'];
    thresholds[`http_reqs{scenario:${n}}`] = ['count>=0'];
    thresholds[`http_req_failed{scenario:${n}}`] = ['rate>=0'];
    thresholds[`dropped_iterations{scenario:${n}}`] = ['count>=0'];
  });
} else {
  scenarios.ouverture = { executor: 'per-vu-iterations', vus: FANS, iterations: 1, maxDuration: '90s' };
}
export const options = { scenarios, thresholds, summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'] };

export function setup() {
  const r = http.get(`${BASE}/concerts/1`);
  if (r.status !== 200) throw new Error(`API injoignable sur ${BASE} : ${r.status}`);
  const c = r.json();
  if (MODE !== 'limite' && c.places_restantes !== c.places_total)
    throw new Error('Des places sont déjà vendues : supprime billetterie.db et relance l\'API.');
  return { total: c.places_total };
}

export default function () {
  if (MODE === 'limite') http.get(`${BASE}/concerts/1`);
  const r = http.post(`${BASE}/reservations`,
    JSON.stringify({ concert_id: 1, nom: `Fan ${__VU}-${__ITER}` }),
    { headers: { 'Content-Type': 'application/json' }, timeout: '60s' });
  if (r.status === 201) vendus.add(1);
  else if (r.status === 409) complets.add(1);
  else erreurs.add(1);
}

export function handleSummary(d) {
  const v = (m, s) => (d.metrics[m] && d.metrics[m].values[s]) || 0;
  const col = (x, n) => String(x).padStart(n);
  const out = [''];
  if (MODE === 'limite') {
    out.push(['cible', 'obtenu', 'med ms', 'p95 ms', 'p99 ms', 'erreurs', 'sautees'].map((t) => col(t, 10)).join(''));
    PALIERS.forEach((rps) => {
      const t = `{scenario:p${rps}}`;
      out.push([rps, Math.round(v('http_reqs' + t, 'count') / DUREE),
        v('http_req_duration' + t, 'med').toFixed(1), v('http_req_duration' + t, 'p(95)').toFixed(1),
        v('http_req_duration' + t, 'p(99)').toFixed(1), (v('http_req_failed' + t, 'rate') * 100).toFixed(1) + '%',
        v('dropped_iterations' + t, 'count')].map((x) => col(x, 10)).join(''));
    });
  } else {
    const total = d.setup_data ? d.setup_data.total : 0;
    const n = v('billets_vendus', 'count');
    out.push(`  Fans                 ${FANS}`, `  Places               ${total}`, `  Billets vendus       ${n}`,
      `  Vendus en trop       ${Math.max(0, n - total)}`, `  Réponses « complet » ${v('reponses_complet', 'count')}`,
      `  Erreurs              ${v('erreurs', 'count')}`,
      `  Temps ms             med ${v('http_req_duration', 'med').toFixed(0)}  p95 ${v('http_req_duration', 'p(95)').toFixed(0)}  p99 ${v('http_req_duration', 'p(99)').toFixed(0)}  max ${v('http_req_duration', 'max').toFixed(0)}`);
  }
  const s = { stdout: out.join('\n') + '\n\n' };
  if (__ENV.FICHIER) s[__ENV.FICHIER] = JSON.stringify(d, null, 2);
  return s;
}
