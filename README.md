# Cape Checkout · FastAPI and PostgreSQL

**Can two buyers claim the last units?** With 10 mugs in stock and two concurrent orders of 7, exactly one should succeed. [Run the race test](test_checkout.py) or inspect the [transaction](app.py).

A single-store demo with one shared bearer token, integer USD cents and a public product catalogue. No payment processing or personal data.

## Try it with Docker Compose

In a Bash terminal with Docker Compose and Python installed, run these commands from the repository root. Keep the generated environment values for subsequent restarts of the same database volume.

```bash
export DB_PASSWORD=$(python -c 'import secrets; print(secrets.token_hex(24))')
export SHOP_TOKEN=$(python -c 'import secrets; print(secrets.token_hex(32))')
docker compose up --build -d --wait
# Once the API is ready, open http://localhost:8000/docs
curl http://localhost:8000/products
curl http://localhost:8000/orders -H "Authorization: Bearer $SHOP_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"demo-1","sku":"MUG","qty":2}'
```

Expect a total of 2500 cents. Repeat the same request and stock stays at eight. Change the quantity while keeping the same ID and the API returns 409. Stop with `docker compose down`.

## Why the transaction matters

1. The server looks up the price. A unique request ID prevents duplicate orders on retry.
2. A conditional UPDATE decrements inventory only when the requested quantity is available.
3. Insufficient stock rolls back the order insert. A failed checkout never consumes its request ID.

## Test locally

In a Python 3.12 virtual environment run `pip install -r requirements.txt` and `python -m unittest -v`. Tests default to temporary SQLite databases. To exercise PostgreSQL set TEST_DATABASE_URL to a **disposable, empty test database**. Tests clear orders and reset stock there.

For a production service I would add per-user identities, customer-scoped request IDs, migrations and a least-privilege database role.
