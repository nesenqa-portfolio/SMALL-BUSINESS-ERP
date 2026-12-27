from synthetic_accounts import ADMIN_PASSWORD, SELLER_PASSWORD
import sys,tempfile,unittest,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
from business_erp import operations as op, backups, jornada as j
class V12(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); db.DB=Path(self.t.name)/"t.db"; db.init()
        db.setup("ERP","$","admin",ADMIN_PASSWORD,("Moderna","#FFF4F8","#AD316B",None))
        self.a=db.login("admin",ADMIN_PASSWORD)["id"]
        self.m=db.add_ingredient("Material base","Materiales","L",20,4,1,None,self.a)
        db.create_product("Producto preparado","Productos","",None,[("16oz","Variante A",10,{self.m:200})],self.a)
        self.v=db.one("SELECT id FROM variants")["id"]
    def tearDown(self): self.t.cleanup()
    def test_seller_journey_and_mixed(self):
        with self.assertRaises(ValueError): op.seller("v@example.test",SELLER_PASSWORD,self.a,"wrong")
        u=op.seller("v@example.test",SELLER_PASSWORD,self.a,ADMIN_PASSWORD)
        self.assertEqual(db.login("V@example.test",SELLER_PASSWORD)["role"],"Cajero")
        with self.assertRaises(ValueError): db.open_shift(u,20)
        sh=db.open_shift(self.a,20)
        code=j.active()["code"]
        key=j.digest(j.sign_in(code,"v@example.test",SELLER_PASSWORD))
        with db.tx() as c:
            j.enter(c,j.session(c,code,key))
            aid=j.session(c,code,key)["aid"]
        mobile=(code,key,"test",aid)
        with self.assertRaises(ValueError): db.sale({self.v:2},"Mixto",u,"bad",1,{"Efectivo":500,"Billetera digital":100},mobile=mobile)
        sale=db.sale({self.v:2},"Mixto",u,"good",1,{"Efectivo":500,"Billetera digital":1400},mobile=mobile)
        self.assertEqual(db.one("SELECT total FROM sales WHERE id=?",(sale,))["total"],1900)
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(self.m,))["stock"],19600)
        c=db.connect()
        try: self.assertEqual(db.expected(c,sh),2500)
        finally: c.close()
        with self.assertRaises(ValueError): db.close_shift(self.a,25,"")
        with db.tx() as c: j.leave(c,j.session(c,code,key))
        db.close_shift(self.a,25,"")
        self.assertIsNotNone(db.one("SELECT ended FROM attendance")["ended"])
        self.assertEqual(db.one("SELECT user_id FROM sales")["user_id"],u)
    def test_brand_production_and_reference(self):
        self.assertEqual(op.branding()["background"],"#FFF4F8")
        out=db.add_ingredient("Base","Elaborados","L",0,0,0,None,self.a)
        op.produce(out,1000,{self.m:1200},None,"",self.a)
        r=db.one("SELECT stock,avg_cost FROM ingredients WHERE id=?",(out,))
        self.assertEqual(r["stock"],1000); self.assertAlmostEqual(r["avg_cost"],.0048)
        with db.tx() as c: sup=c.execute("INSERT INTO suppliers(name) VALUES('A')").lastrowid
        self.assertEqual(op.purchase_reference(self.m,sup)[0],.004)
        db.purchase(sup,"A",[{"id":self.m,"unit":"L","qty":2,"price":6}],True,"Billetera digital",self.a,("f.pdf","application/pdf",b"test"))
        self.assertEqual(op.purchase_reference(self.m,sup)[0],.006)
        self.assertEqual(db.one("SELECT filename FROM purchase_attachments")["filename"],"f.pdf")
    def test_backup_and_migration(self):
        db.init(); self.assertEqual(db.one("SELECT COUNT(*) n FROM schema_migrations")["n"],4)
        target=backups.snapshot()
        with sqlite3.connect(target) as c: self.assertEqual(c.execute("PRAGMA quick_check").fetchone()[0],"ok")
    def test_concurrent_sales_no_negative_stock(self):
        from concurrent.futures import ThreadPoolExecutor
        db.open_shift(self.a,0)
        # 100 servings available; eight 15-serving orders compete for stock.
        def job(i):
            try: db.sale({self.v:15},"Billetera digital",self.a,f"parallel-{i}"); return True
            except ValueError: return False
        with ThreadPoolExecutor(max_workers=8) as ex: result=list(ex.map(job,range(8)))
        self.assertEqual(sum(result),6)
        self.assertEqual(db.one("SELECT stock FROM ingredients WHERE id=?",(self.m,))["stock"],2000)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM sales")["n"],6)
    def test_permission_and_discount_snapshot(self):
        db.open_shift(self.a,0)
        with db.tx() as c: customer=c.execute("INSERT INTO customers(name) VALUES('Ejemplo')").lastrowid
        s=db.sale({self.v:1},"Billetera digital",self.a,"test",2,customer=customer,pending=True)
        self.assertEqual(db.one("SELECT discount FROM sale_items WHERE sale_id=?",(s,))["discount"],200)
        self.assertEqual(db.one("SELECT points FROM customer_points")["points"],8)
        self.assertEqual(db.one("SELECT order_status FROM sales")["order_status"],"Pendiente")
if __name__=="__main__": unittest.main()
