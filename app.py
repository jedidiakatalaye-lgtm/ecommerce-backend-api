"""Single-product checkout. One shared demo token."""
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, contextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field


@contextmanager
def database():
    url = os.getenv("DATABASE_URL")
    if url:
        import psycopg
        conn = psycopg.connect(url)
    else:
        conn = sqlite3.connect(os.getenv("SHOP_DB", "shop.db"), timeout=10)
    try:
        with conn:
            def execute(query, params=()):
                return conn.execute(query.replace("?", "%s") if url else query, params)
            yield execute
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app):
    if len(os.environ.get("SHOP_TOKEN", "")) < 32:
        raise RuntimeError("Set SHOP_TOKEN to a random token of at least 32 characters")
    with database() as sql:
        sql("""CREATE TABLE IF NOT EXISTS products(
               sku TEXT PRIMARY KEY, cents INTEGER NOT NULL CHECK(cents>0),
               stock INTEGER NOT NULL CHECK(stock>=0))""")
        sql("""CREATE TABLE IF NOT EXISTS orders(
               request_id TEXT PRIMARY KEY, sku TEXT REFERENCES products(sku),
               qty INTEGER NOT NULL, total_cents INTEGER NOT NULL)""")
        sql("INSERT INTO products VALUES ('MUG',1250,10) ON CONFLICT DO NOTHING")
    yield


app = FastAPI(title="Cape Checkout", lifespan=lifespan)


def authenticate(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    if not secrets.compare_digest(auth.credentials.encode(), os.environ["SHOP_TOKEN"].encode()):
        raise HTTPException(401, "Invalid token", headers={"WWW-Authenticate": "Bearer"})


class Purchase(BaseModel):
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    sku: str = Field(pattern=r"^[A-Z0-9_-]{1,24}$")
    qty: int = Field(ge=1, le=100, strict=True)


@app.get("/products")
def products():
    with database() as sql:
        return [dict(sku=s, price_cents=p, stock=n)
                for s, p, n in sql("SELECT sku,cents,stock FROM products ORDER BY sku")]


@app.post("/orders", dependencies=[Depends(authenticate)])
def checkout(order: Purchase):
    with database() as sql:
        product = sql("SELECT cents FROM products WHERE sku=?", (order.sku,)).fetchone()
        if not product:
            raise HTTPException(404, "Unknown product")
        total = product[0] * order.qty
        # Reserve the request ID first. A competing retry waits for commit.
        created = sql("""INSERT INTO orders VALUES (?,?,?,?)
                         ON CONFLICT(request_id) DO NOTHING""",
                      (order.request_id, order.sku, order.qty, total)).rowcount
        if created:
            changed = sql("UPDATE products SET stock=stock-? WHERE sku=? AND stock>=?",
                          (order.qty, order.sku, order.qty)).rowcount
            if not changed:
                raise HTTPException(409, "Insufficient stock")
        else:
            sku, qty, total = sql("SELECT sku,qty,total_cents FROM orders WHERE request_id=?",
                                  (order.request_id,)).fetchone()
            if (sku, qty) != (order.sku, order.qty):
                raise HTTPException(409, "Request ID already used for another order")
        return {**order.model_dump(), "total_cents": total, "currency": "USD"}
