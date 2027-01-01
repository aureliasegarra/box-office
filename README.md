<img src="images/banner.png" width="100%" alt="Box Office: a ticketing API written by AI, tested with k6. 1,000 fans click in the same second for 100 seats. Who waits the longest?">

# Box Office

> AI wrote a concert ticketing API. Does it hold when 1,000 fans show up at once?

Same question, two versions. The AI code is kept as generated, with no manual fix.

| Version | What the AI was asked | Time to write | Stack |
|---|---|---|---|
| [`v1-simple`](v1-simple) | 3 routes in one file | 46 s | FastAPI, SQLite |
| [`v3-blind`](v3-blind) | A real ticketing service: accounts, seat categories, 10-minute holds, payment, tickets | 8 min 14 s | FastAPI, PostgreSQL, Docker |

The AI was never told about the load test.

## Results

**`v1-simple`**: 1,000 fans, one click each, 100 seats.

| Sold | Oversold | Errors | p95 |
|---|---|---|---|
| 100 | 0 | 0 | 210 to 222 ms (3 runs) |

**`v3-blind`**: each fan logs in, picks a category, books one seat and pays. All at the same time.

| Fans | Runs | Oversold | Errors | Full journey, median | Full journey, p95 |
|---|---|---|---|---|---|
| 1,000 | 4 | 0 | 0 | 6.5 to 7.1 s | 7.8 to 8.3 s |
| 1,500 | 1 | 0 | 0 | 9.7 s | 11.3 s |
| 2,000 | 3 | 0 | 15 to 22 | 12.8 to 13.4 s | 15.0 to 15.8 s |

- The first errors appear between 1,500 and 2,000 fans. In the run where the logs were checked, all 16 were `503`: no database connection free after 10 seconds.
- Login is the longest step. With 1,000 fans already logged in, buying takes 2.2 s (median, 1 run).
- Some fans get "sold out" on purpose: one third of them want the 100 best seats.

Measured on one Mac, with k6 on the same machine. These are not production numbers.

## Run it

You need [Docker](https://docs.docker.com/get-docker/) and [k6](https://grafana.com/docs/k6/latest/set-up/install-k6/).

```bash
cd v3-blind
docker compose up --build -d
k6 run ../k6/ticketing-v3.js
```

Reset the data between two runs with `docker compose down -v`. Only test a system you own.

## About

Part of **Carnet p99**, my performance testing notebook. The concert is fictional. Not affiliated with Grafana Labs or any ticketing company.
