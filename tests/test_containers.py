"""Prueba de contenido neto y costos, sobre una base temporal."""
from synthetic_accounts import ADMIN_PASSWORD
import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
from business_erp import operations as op

class Containers(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); db.DB=Path(self.tmp.name)/"test.db"
        db.init(); db.setup("Negocio de demostración","$","admin",ADMIN_PASSWORD)
        self.a=db.login("admin",ADMIN_PASSWORD)["id"]
    def tearDown(self): self.tmp.cleanup()
    def test_net_and_recipe(self):
        milk=db.add_ingredient("Material base","Materiales","ml",30,3.9,5,None,self.a,container={"name":"Tarro","content":390})
        cups=db.add_ingredient("Envases","Empaque","unidades",100,.35,10,None,self.a,"Empaque")
        m=db.one("SELECT * FROM ingredients WHERE id=?",(milk,))
        self.assertEqual(m["stock"],11700); self.assertAlmostEqual(m["avg_cost"],.01)
        self.assertEqual(m["min_stock"],1950); self.assertEqual(m["pack_size"],390)
        db.create_product("Producto preparado","Productos","",None,[("Estándar","Variante A",12,{milk:200,cups:1})],self.a)
        db.open_shift(self.a,0)
        v=db.one("SELECT id FROM variants")["id"]
        db.sale({v:1},"Efectivo",self.a,"token")
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(milk,))["stock"],11500)
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(cups,))["stock"],99)
        self.assertEqual(db.one("SELECT cost FROM sales")["cost"],235)
        with db.tx() as c: supplier=c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')").lastrowid
        pack={"name":"Tarro","count":30,"unit":"ml","content":390,"price":4.29}
        db.purchase(supplier,"1",[{"id":milk,"unit":"ml","qty":11700,"price":4.29/390,"container":pack}],True,"Efectivo",self.a)
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(milk,))["stock"],23200)
        detail=db.one("SELECT * FROM purchase_items")
        self.assertEqual(detail["total"],12870); self.assertEqual(detail["pack_count"],30)
        self.assertEqual(detail["pack_size"],390); self.assertAlmostEqual(op.purchase_reference(milk,supplier)[0],.011)
        self.assertEqual(db.container_values(3,.5,"kg",5)[1],1500)
    def test_invalid(self):
        for args in [(1.5,390,"ml",4),(1,0,"ml",4),(1,390,"u",4),(1,390,"ml",-1)]:
            with self.assertRaises(ValueError): db.container_values(*args)
        self.assertEqual(db.normalize_unit("Unidades"),"u")
