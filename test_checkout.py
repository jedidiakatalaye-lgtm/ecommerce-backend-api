import os
import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app, database


class Checkout(unittest.TestCase):
    def setUp(self):
        # Only use PostgreSQL when explicitly given a disposable test database.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.token = secrets.token_hex(32)
        env = patch.dict(os.environ, SHOP_TOKEN=self.token, SHOP_DB=folder.name+"/test.db",
                         DATABASE_URL=os.getenv("TEST_DATABASE_URL", ""))
        env.start()
        self.addCleanup(env.stop)
        self.client = self.enterContext(TestClient(app))
        with database() as sql:
            sql("DELETE FROM orders")
            sql("UPDATE products SET stock=10 WHERE sku='MUG'")

    def buy(self, key="first", qty=2, token=None):
        return self.client.post("/orders", json=dict(request_id=key, sku="MUG", qty=qty),
                                headers={"Authorization": "Bearer " + (token or self.token)})

    def stock(self):
        return self.client.get("/products").json()[0]["stock"]

    def test_auth(self):
        self.assertEqual(self.buy(token="invalid").status_code, 401)
        self.assertEqual(self.stock(), 10)

    def test_retry(self):
        self.assertEqual(self.buy().json()["total_cents"], 2500)
        self.assertEqual(self.buy().status_code, 200)
        self.assertEqual(self.stock(), 8)
        self.assertEqual(self.buy(qty=3).status_code, 409)

    def test_rollback(self):
        self.assertEqual(self.buy(qty=11).status_code, 409)
        self.assertEqual(self.buy(qty=10).status_code, 200)
        self.assertEqual(self.stock(), 0)

    def test_quantity(self):
        self.assertEqual(self.buy(qty=0).status_code, 422)

    def test_competing_orders(self):
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(lambda key: self.buy(key, 7).status_code, ["a", "b"]))
        self.assertEqual(sorted(codes), [200, 409])
        self.assertEqual(self.stock(), 3)
