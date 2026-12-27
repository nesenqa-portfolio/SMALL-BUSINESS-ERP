"""Verifica importes exactos, transacciones atómicas y conciliación del efectivo."""
from synthetic_accounts import ADMIN_PASSWORD
import sys,tempfile,unittest,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db

class MixedPaymentTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); db.DB=Path(self.t.name)/"test.db"
        db.init(); self.user=db.setup("Negocio de demostración","$","admin",ADMIN_PASSWORD)
        self.ing=db.add_ingredient("Material base","Materiales","L",10,4,0,None,self.user)
        with db.tx() as c: self.supplier=c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')").lastrowid
        self.lines=[{"id":self.ing,"unit":"L","qty":20,"price":5}]
        self.parts={"Efectivo":4000,"Transferencia":6000}
    def tearDown(self): self.t.cleanup()
    def test_purchase_mixed_and_rollback(self):
        with self.assertRaises(ValueError):
            db.purchase(self.supplier,"bad",self.lines,True,db.CASH_TRANSFER,self.user,payments={"Efectivo":4000,"Transferencia":5000})
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(self.ing,))["stock"],10000)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM purchases")["n"],0)
        p=db.purchase(self.supplier,"ok",self.lines,True,db.CASH_TRANSFER,self.user,payments=self.parts)
        self.assertEqual(db.one("SELECT total FROM purchases WHERE id=?",(p,))["total"],10000)
        self.assertEqual(db.one("SELECT SUM(amount) n FROM purchase_payments")["n"],10000)
        self.assertEqual({r["method"]:r["amount"] for r in db.rows("SELECT * FROM purchase_payment_parts")},self.parts)
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(self.ing,))["stock"],30000)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM purchase_payments")["n"],1)
    def test_pending_settlement(self):
        p=db.purchase(self.supplier,"pending",self.lines,False,"Otro",self.user)
        self.assertFalse(db.rows("SELECT * FROM purchase_payment_parts"))
        with self.assertRaises(ValueError): db.pay_purchase(p,db.CASH_TRANSFER,self.user,{"Efectivo":10000,"Transferencia":0})
        self.assertEqual(db.one("SELECT paid FROM purchases WHERE id=?",(p,))["paid"],0)
        db.pay_purchase(p,db.CASH_TRANSFER,self.user,self.parts)
        with self.assertRaises(ValueError): db.pay_purchase(p,db.CASH_TRANSFER,self.user,self.parts)
        self.assertEqual(db.one("SELECT SUM(amount) n FROM purchase_payment_parts")["n"],10000)
        self.assertEqual(db.one("SELECT stock FROM ingredients")["stock"],30000)
    def test_sale_and_expense_cash_drawer(self):
        db.create_product("Producto preparado","Productos","",None,[("Estándar","Variante A",100,{self.ing:200})],self.user)
        v=db.one("SELECT id FROM variants")["id"]; sh=db.open_shift(self.user,50)
        db.sale({v:1},db.CASH_TRANSFER,self.user,"sale",payments=self.parts)
        db.record_expense("Otros","Gasto",20,db.CASH_TRANSFER,self.user,sh,{"Efectivo":700,"Transferencia":1300})
        with db.connect() as c: self.assertEqual(db.expected(c,sh),8300)
        self.assertEqual(db.one("SELECT SUM(amount) n FROM expenses")["n"],2000)
        self.assertEqual(db.one("SELECT SUM(amount) n FROM expense_payment_parts")["n"],2000)
        self.assertEqual(db.one("SELECT method FROM sales")["method"],db.CASH_TRANSFER)
    def test_migration_backfills_existing_and_backups(self):
        # Reproduce an earlier database: original parent rows, no detail tables.
        p=db.purchase(self.supplier,"old",self.lines,True,"Transferencia",self.user)
        db.record_expense("Otros","Anterior",5,"Efectivo",self.user)
        with db.tx() as c:
            c.execute("DROP TABLE purchase_payment_parts")
            c.execute("DROP TABLE expense_payment_parts")
            c.execute("DELETE FROM schema_migrations WHERE version=3")
        db.init()
        self.assertEqual(db.one("SELECT amount FROM purchase_payment_parts")["amount"],10000)
        self.assertEqual(db.one("SELECT amount FROM expense_payment_parts")["amount"],500)
        self.assertEqual(db.one("SELECT total FROM purchases WHERE id=?",(p,))["total"],10000)
        self.assertTrue(list(db.DB.parent.glob("backups/*before_v15*")))
        db.init()
        self.assertEqual(db.one("SELECT COUNT(*) n FROM purchase_payment_parts")["n"],1)
