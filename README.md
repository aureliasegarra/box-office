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

1,000 fans, one click each, at the same time.

| Version | Seats | Sold | Oversold | Errors | p95 |
|---|---|---|---|---|---|
| `v1-simple` | 100 | 100 | 0 | 0 | 210 to 222 ms (3 runs) |
| `v3-blind` | 10,000 | coming soon | | | |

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
