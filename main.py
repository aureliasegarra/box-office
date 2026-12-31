"""API de billetterie de concert (FastAPI + SQLite)."""

import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

DB_PATH = Path(__file__).parent / "billetterie.db"


def get_conn() -> sqlite3.Connection:
    # isolation_level=None : on gère les transactions nous-mêmes (BEGIN IMMEDIATE).
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS concerts (
                id           INTEGER PRIMARY KEY,
                nom          TEXT    NOT NULL,
                places_total INTEGER NOT NULL CHECK (places_total >= 0)
            );
            CREATE TABLE IF NOT EXISTS reservations (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                concert_id INTEGER NOT NULL REFERENCES concerts(id),
                nom        TEXT    NOT NULL,
                created_at TEXT    NOT NULL DEFAULT (datetime('now'))
            );
            INSERT OR IGNORE INTO concerts (id, nom, places_total)
            VALUES (1, 'Concert du Nouvel An', 100);
            """
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Billetterie", lifespan=lifespan)


class ReservationIn(BaseModel):
    concert_id: int
    nom: str = Field(min_length=1, max_length=200)


def places_restantes(conn: sqlite3.Connection, concert_id: int, total: int) -> int:
    (prises,) = conn.execute(
        "SELECT COUNT(*) FROM reservations WHERE concert_id = ?", (concert_id,)
    ).fetchone()
    return total - prises


@app.get("/concerts/{concert_id}")
def get_concert(concert_id: int):
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT id, nom, places_total FROM concerts WHERE id = ?", (concert_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Concert introuvable")
        return {
            "nom": row["nom"],
            "places_total": row["places_total"],
            "places_restantes": places_restantes(conn, row["id"], row["places_total"]),
        }
    finally:
        conn.close()


@app.post("/reservations", status_code=status.HTTP_201_CREATED)
def create_reservation(body: ReservationIn):
    conn = get_conn()
    try:
        # BEGIN IMMEDIATE prend le verrou d'écriture tout de suite : deux requêtes
        # simultanées ne peuvent pas lire "1 place restante" en même temps,
        # donc pas de survente.
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT places_total FROM concerts WHERE id = ?", (body.concert_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Concert introuvable")
            if places_restantes(conn, body.concert_id, row["places_total"]) <= 0:
                raise HTTPException(status.HTTP_409_CONFLICT, "Concert complet")
            cur = conn.execute(
                "INSERT INTO reservations (concert_id, nom) VALUES (?, ?)",
                (body.concert_id, body.nom),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return {"id": cur.lastrowid}
    finally:
        conn.close()


@app.get("/reservations")
def list_reservations():
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, concert_id, nom, created_at FROM reservations ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
