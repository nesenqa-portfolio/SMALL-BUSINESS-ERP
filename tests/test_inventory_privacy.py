"""Importes en céntimos y permisos de consulta del inventario."""
from synthetic_accounts import ADMIN_PASSWORD
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import db
from business_erp import inventory_privacy as privacy, operations


class InventoryAmounts(unittest.TestCase):
    def test_amount_in_base_units(self):
        milk = dict(stock=30 * 390, avg_cost=.01)
        cups = dict(stock=100, avg_cost=.35)
        self.assertEqual(privacy.amount([]), 0)
        self.assertEqual(privacy.amount([milk]), 11700)
        self.assertEqual(privacy.amount([milk, cups]), 15200)

    def test_round_only_after_adding(self):
        item = dict(stock=1, avg_cost=.005)
        self.assertEqual(privacy.amount([item]), 1)
        self.assertEqual(privacy.amount([item, item]), 1)

    def test_scope_and_expiry(self):
        grant = dict(uid=17, area="inventory", target=11, until=90.)
        self.assertIsNone(privacy.current(None, 17, "inventory", 50))
        self.assertEqual(privacy.current(grant, 17, "inventory", 89.99), 11)
        self.assertIsNone(privacy.current(grant, 17, "inventory", 90))
        self.assertIsNone(privacy.current(grant, 18, "inventory", 65))
        self.assertIsNone(privacy.current(grant, 17, "closing", 65))
        grant.update(area="edit:11")
        self.assertIsNone(privacy.current(grant, 17, "edit:12", 65))
        self.assertEqual(privacy.current(grant, 17, "edit:11", 65), 11)


class InventoryAccess(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, db, "DB", db.DB)
        db.DB = Path(tmp.name) / "test.db"
        db.init()
        uid = db.setup("Negocio de demostración", "$", "admin", ADMIN_PASSWORD)
        self.user = dict(id=uid, username="admin", role="Admin")

    def test_current_admin_only(self):
        check = privacy.check_admin
        self.assertFalse(check(self.user, ""))
        self.assertFalse(check(self.user, "incorrecta"))
        self.assertTrue(check(self.user, ADMIN_PASSWORD))
        self.assertFalse(check(dict(self.user, id=256), ADMIN_PASSWORD))
        with db.tx() as c:
            c.execute("UPDATE users SET active=0 WHERE id=?", (self.user["id"],))
        self.assertFalse(check(self.user, ADMIN_PASSWORD))

    def test_seller_is_denied(self):
        email = "ventas@example.test"
        uid = operations.seller(email, "prueba123", self.user["id"])
        user = dict(id=uid, username=email, role="Cajero")
        self.assertFalse(privacy.check_admin(user, "prueba123"))
        self.assertFalse(privacy.check_admin(dict(user, role="Admin"), "prueba123"))

    def test_shared_login_limit(self):
        for _ in range(5):
            self.assertFalse(privacy.check_admin(self.user, "incorrecta"))
        self.assertFalse(privacy.check_admin(self.user, ADMIN_PASSWORD))
        self.assertIsNone(db.login("admin", ADMIN_PASSWORD))


if __name__ == "__main__":
    unittest.main()
