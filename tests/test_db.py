from synthetic_accounts import ADMIN_PASSWORD
import tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
class TestOperations(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); db.DB=Path(self.temp.name)/"test.db"; db.init()
        db.setup("Demo","$","admin",ADMIN_PASSWORD)
        self.u=db.login("ADMIN",ADMIN_PASSWORD)["id"]
        self.m=db.add_ingredient("Material base","Materiales","L",2,4,0.5,None,self.u)
        self.f=db.add_ingredient("Variante A","Fruta","kg",1,12,0.2,None,self.u)
        self.p=db.create_product("Producto preparado","Productos","",None,[("Estándar","Variante A",10,{self.m:200,self.f:100})],self.u)
        self.v=db.one("SELECT id FROM variants")["id"]
        self.sh=db.open_shift(self.u,50)
    def tearDown(self): self.temp.cleanup()
    def qty(self,i): return db.one("SELECT stock FROM ingredients WHERE id=?",(i,))["stock"]
    def test_sale_snapshot_idempotency(self):
        s=db.sale({self.v:2},"Efectivo",self.u,"unique")
        self.assertEqual(db.sale({self.v:2},"Efectivo",self.u,"unique"),s)
        self.assertEqual(self.qty(self.m),1600)
        self.assertEqual(self.qty(self.f),800)
        record=db.one("SELECT * FROM sales")
        self.assertEqual(record["total"],2000); self.assertEqual(record["cost"],400)
        self.assertEqual(db.close_shift(self.u,70,"OK"),7000)
    def test_insufficient_rollback(self):
        with self.assertRaises(ValueError): db.sale({self.v:11},"Tarjeta",self.u,"bad")
        self.assertEqual(self.qty(self.m),2000); self.assertFalse(db.rows("SELECT * FROM sales"))
    def test_weighted_cost(self):
        with db.tx() as c: sup=c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')").lastrowid
        db.sale({self.v:1},"Tarjeta",self.u,"first")
        db.purchase(sup,"A",[{"id":self.m,"unit":"L","qty":1.8,"price":8}],True,"Efectivo",self.u)
        self.assertAlmostEqual(db.one("SELECT avg_cost FROM ingredients WHERE id=?",(self.m,))["avg_cost"],.006)
        db.sale({self.v:1},"Tarjeta",self.u,"second")
        self.assertEqual([x["cost"] for x in db.rows("SELECT cost FROM sales ORDER BY id")],[200,240])
    def test_void_and_adjust(self):
        s=db.sale({self.v:1},"Efectivo",self.u,"one")
        db.void_sale(s,"Error",True,self.u,ADMIN_PASSWORD)
        self.assertEqual(self.qty(self.m),2000)
        with self.assertRaises(ValueError): db.void_sale(s,"Error",True,self.u,ADMIN_PASSWORD)
        db.adjust(self.m,1900,"Merma",self.u); self.assertEqual(self.qty(self.m),1900)
    def test_void_with_merma(self):
        s=db.sale({self.v:1},"Efectivo",self.u,"one")
        db.void_sale(s,"Preparado",False,self.u,ADMIN_PASSWORD)
        self.assertEqual(self.qty(self.m),1800); self.assertEqual(db.one("SELECT amount FROM expenses")["amount"],200)
    def test_purchase_payment(self):
        with db.tx() as c: sup=c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')").lastrowid
        p=db.purchase(sup,"A",[{"id":self.m,"unit":"L","qty":1,"price":4}],False,"Efectivo",self.u)
        self.assertFalse(db.rows("SELECT * FROM purchase_payments"))
        db.pay_purchase(p,"Transferencia",self.u)
        self.assertEqual(db.one("SELECT amount FROM purchase_payments")["amount"],400)
        with self.assertRaises(ValueError): db.pay_purchase(p,"Transferencia",self.u)
    def test_protected_adjustments(self):
        with self.assertRaises(ValueError):
            db.adjust_stock_authenticated(self.m,1.5,2000,"L","Conteo",self.u,"incorrecta")
        self.assertEqual(self.qty(self.m),2000)
        db.adjust_stock_authenticated(self.m,1.5,2000,"L","Conteo",self.u,ADMIN_PASSWORD)
        self.assertEqual(self.qty(self.m),1500)
        with self.assertRaises(ValueError):
            db.adjust_stock_authenticated(self.m,1,2000,"L","Conteo",self.u,ADMIN_PASSWORD)
        self.assertEqual(self.qty(self.m),1500)
        mov=db.one("SELECT * FROM movements WHERE kind='Ajuste'")
        self.assertEqual(mov["qty"],-500)
        self.assertEqual(mov["ref"],"Conteo")
    def test_protected_cost(self):
        db.sale({self.v:1},"Tarjeta",self.u,"first")
        with self.assertRaises(ValueError):
            db.edit_ingredient_authenticated(self.m,"Material base","Materiales",.5,"L",True,None,8,"Corrección",self.u,"bad")
        self.assertAlmostEqual(db.one("SELECT avg_cost FROM ingredients WHERE id=?",(self.m,))["avg_cost"],.004)
        db.edit_ingredient_authenticated(self.m,"Material base","Materiales",.5,"L",True,None,8,"Corrección",self.u,ADMIN_PASSWORD)
        self.assertAlmostEqual(db.one("SELECT avg_cost FROM ingredients WHERE id=?",(self.m,))["avg_cost"],.008)
        self.assertEqual(db.one("SELECT cost FROM sales")["cost"],200)
        self.assertEqual(self.qty(self.m),1800)
    def test_login_backup(self):
        self.assertIsNone(db.login("admin","incorrecta"))
        path=Path(self.temp.name)/"copy.db"; db.backup(path); self.assertTrue(path.exists())
    def test_recipe_rollback(self):
        with self.assertRaises(ValueError): db.create_product("Otro","Producto","",None,[("1","Variante",5,{})],self.u)
        self.assertFalse(db.one("SELECT id FROM products WHERE name='Otro'"))
if __name__=="__main__": unittest.main()
