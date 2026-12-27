from synthetic_accounts import ADMIN_PASSWORD, SELLER_PASSWORD
import os,sys,unittest,tempfile,sqlite3
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
from business_erp import control as ctl,jornada,operations as op,red
from movil.server import app

class Control(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup);self.addCleanup(setattr,db,'DB',db.DB)
        db.DB=Path(tmp.name)/'local.db';db.init()
        self.a=db.setup('Local','$','admin',ADMIN_PASSWORD)
        self.i=db.add_ingredient('Material base','Productos','L',2,4,1,None,self.a)
        with db.tx() as c:c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')")
        db.create_product('Producto preparado','Productos','',None,[('Estándar','Variante A',10,{self.i:200})],self.a)
        self.s=db.open_shift(self.a,30,*red.LOCAL[1:])
        self.line={"id":self.i,"unit":"L","qty":2,"price":6,"name":"Material base"}
        self.first=op.seller("a@example.test",SELLER_PASSWORD,self.a)
        self.url=red.url(jornada.active())+"/api/"
    def buy(self,paid=True,**kw):
        return db.purchase(1,"COMPRA",[self.line],paid,db.CASH_TRANSFER if paid else "Otro",self.a,
              payments={"Efectivo":350,"Transferencia":850} if paid else None,drawer=self.s if paid else None,**kw)
    def preview(self,p=1,q=None,kind="Anulación"):
        with closing(db.connect()) as c: return ctl.plan(c,p,q,kind)
    def reverse(self,refunds,drawer=None,q=None,kind="Anulación",p=1,password=ADMIN_PASSWORD,preview=None):
        return ctl.reverse(self.a,password,p,kind,q,"Revisado",preview or self.preview(p,q,kind),refunds,drawer)
    def stock(self):
        return db.one("SELECT stock,avg_cost FROM ingredients WHERE id=1")
    def expected(self):
        with closing(db.connect()) as c:return db.expected(c,self.s)
    def test_full_paid_mixed_and_repeat(self):
        self.buy()
        self.assertEqual(self.expected(),2650)
        self.assertEqual(self.stock(),{"stock":4000,"avg_cost":.005})
        m={"Efectivo":350,"Transferencia":850}
        with self.assertRaises(ValueError):self.reverse(m,self.s,password=SELLER_PASSWORD)
        with self.assertRaises(ValueError):self.reverse({"Efectivo":1200},self.s)
        self.assertEqual(self.expected(),2650)
        self.reverse(m,self.s)
        self.assertEqual(self.expected(),3000)
        self.assertEqual(self.stock(),{"stock":2000,"avg_cost":.004})
        self.assertEqual(db.one("SELECT SUM(amount) n FROM supplier_flow")["n"],0)
        self.assertEqual(db.one("SELECT status FROM purchase_state")["status"],"Anulada")
        self.assertEqual(op.purchase_reference(self.i,1)[0],.004)
        with self.assertRaises(ValueError):self.reverse(m,self.s)
    def test_paid_partial_twice(self):
        self.buy()
        self.reverse({"Efectivo":150,"Transferencia":450},self.s,{1:1000},"Devolución")
        self.assertEqual(self.expected(),2800)
        self.assertEqual(db.one("SELECT net FROM purchase_state")["net"],600)
        with self.assertRaises(ValueError):self.reverse({"Efectivo":350,"Transferencia":250},self.s)
        self.reverse({"Efectivo":200,"Transferencia":400},self.s)
        self.assertEqual(self.expected(),3000)
        self.assertEqual(self.stock()["stock"],2000)
    def test_credit_then_payment_then_void(self):
        self.buy(False)
        self.reverse({},q={1:1000},kind="Devolución")
        self.assertEqual(db.one("SELECT net FROM purchase_state")["net"],600)
        self.assertIsNone(db.one("SELECT * FROM purchase_refunds"))
        db.pay_purchase(1,"Efectivo",self.a,drawer=self.s)
        self.assertEqual(self.expected(),2400)
        self.reverse({"Efectivo":600},self.s)
        self.assertEqual(self.expected(),3000)
        self.assertEqual(self.stock()["stock"],2000)
    def test_void_unpaid_cannot_pay(self):
        self.buy(False);self.reverse({})
        with self.assertRaises(ValueError):db.pay_purchase(1,"Efectivo",self.a)
        self.assertIsNone(db.one("SELECT * FROM supplier_flow"))
    def test_correction_with_attachment(self):
        doc=("documento-demo.pdf","application/pdf",b"prueba")
        self.buy(False,attachment=doc)
        self.reverse({},kind="Corrección")
        draft=ctl.list_drafts(self.a,"compra")[0]
        self.assertEqual(ctl.attachment(self.a,draft["id"]),doc)
        self.assertEqual(self.stock()["stock"],2000)
        lines=draft["data"]["lines"];lines[0]["qty"]=500
        pid=db.purchase(1,"NUEVA",lines,False,"Otro",self.a,draft=draft["id"])
        self.assertEqual(pid,2)
        self.assertEqual(self.stock()["stock"],2500)
        self.assertEqual(db.one("SELECT net FROM purchase_state WHERE id=2")["net"],300)
    def test_stock_changed_and_insufficient(self):
        self.buy(False);old=self.preview()
        db.sale({1:1},"Efectivo",self.a,"more")
        with self.assertRaises(ValueError):self.reverse({},preview=old)
        self.assertEqual(self.preview()["variance"],200)
        db.sale({1:10},"Billetera digital",self.a,"many")
        with self.assertRaises(ValueError):self.reverse({})
        self.assertFalse(db.one("SELECT * FROM purchase_returns"))
        self.assertEqual(self.stock()["stock"],1800)
    def test_rollover_returns_keep_closed_cash(self):
        self.buy();db.close_shift(self.a,26.5,"")
        self.s=db.open_shift(self.a,20,*red.LOCAL[1:])
        self.reverse({"Efectivo":350,"Transferencia":850},self.s)
        self.assertEqual(self.expected(),2350)
        self.assertEqual(db.one("SELECT expected FROM shifts WHERE id=1")["expected"],2650)
    def test_draft_purchase_once(self):
        d=ctl.buy_pause(self.a,"Borrador",{"supplier":1,"lines":[self.line],"invoice":"ABC"})
        db.init()
        self.assertEqual(self.stock()["stock"],2000)
        self.assertFalse(db.one("SELECT * FROM purchases"))
        pid=self.buy(draft=d,token="f"*32)
        self.assertEqual(self.buy(draft=d,token="f"*32),pid)
        with self.assertRaises(ValueError):self.buy(draft=d,token="e"*32)
        self.assertEqual(len(ctl.list_drafts(self.a,"compra")),0)
        self.assertEqual(self.stock()["stock"],4000)
    def test_race_admin_sale(self):
        d=ctl.admin_pause(self.a,self.s,"Mesa 2",{1:2},None,{})
        self.assertEqual(self.stock()["stock"],2000)
        with self.assertRaises(ValueError):db.close_shift(self.a,30,"")
        def checkout(token):
            try:return db.sale({1:2},"Billetera digital",self.a,token,draft=d)
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:self.assertEqual(sum(bool(x) for x in pool.map(checkout,["a","b"])),1)
        self.assertEqual(self.stock()["stock"],1600)
        with self.assertRaises(ValueError):db.void_sale(1,"Motivo",True,self.a,"bad")
        db.void_sale(1,"Motivo",True,self.a,ADMIN_PASSWORD)
        self.assertEqual(self.stock()["stock"],2000)
    def phone(self,user):
        cl=app.test_client()
        def post(action,**data):return cl.post(self.url+action,json=data,headers={"X-ERP-Request":"1"})
        self.assertEqual(post("login",user=user,password=SELLER_PASSWORD).status_code,200)
        self.assertEqual(post("entrada").status_code,200)
        return cl,post,cl.get(self.url+"state").json["duty"]
    def test_mobile_isolation_and_request(self):
        c,post,duty=self.phone("a@example.test")
        d="e"*32
        for repeat in range(2):self.assertEqual(post("pausar",token=d,duty=duty,cart={"1":1},label="Mesa 3").status_code,200)
        paused=c.get(self.url+"pausas").json
        self.assertEqual(len(paused),1)
        self.assertEqual(set(paused[0]),{"id","label","cart"})
        self.assertEqual(post("salida",duty=duty).status_code,409)
        op.seller("b@example.test",SELLER_PASSWORD,self.a)
        c2,other,d2=self.phone("b@example.test")
        self.assertEqual(c2.get(self.url+"pausas").json,[])
        self.assertEqual(other("descartar",draft=d,duty=d2,reason="test").status_code,409)
        sale=dict(cart={"1":1},token="b"*32,total=1000,method="Billetera digital",draft=d)
        self.assertEqual(other("sale",**sale,duty=d2).status_code,409)
        self.assertEqual(post("sale",**sale,duty=duty).status_code,200)
        self.assertEqual(post("sale",**sale,duty=duty).status_code,200)
        self.assertEqual(c.get(self.url+"pausas").json,[])
        self.assertEqual(other("solicitar",duty=d2,token=sale["token"],reason="test").status_code,409)
        self.assertEqual(post("solicitar",duty=duty,token=sale["token"],reason="Error").status_code,200)
        self.assertEqual(self.stock()["stock"],1800)
        self.assertEqual(post("salida",duty=duty).status_code,200)
        self.assertEqual(other("salida",duty=d2).status_code,200)
        with self.assertRaises(ValueError):db.close_shift(self.a,30,"")
        db.void_sale(1,"Aceptada",False,self.a,ADMIN_PASSWORD)
        self.assertEqual(db.one("SELECT state FROM sale_requests")["state"],"Aprobada")
        self.assertEqual(db.one("SELECT amount FROM expenses")["amount"],80)
        self.assertEqual(self.stock()["stock"],1800)
        db.close_shift(self.a,30,"")
    def test_discard_and_reject(self):
        c,post,d=self.phone("a@example.test")
        post("pausar",token="c"*32,duty=d,cart={"1":1},label="Mesa")
        self.assertEqual(post("descartar",draft="c"*32,duty=d,reason="Se fue").status_code,200)
        self.assertEqual(self.stock()["stock"],2000)
        post("sale",cart={"1":1},token="b"*32,total=1000,method="Efectivo",duty=d)
        post("solicitar",token="b"*32,duty=d,reason="Error")
        ctl.reject(self.a,ADMIN_PASSWORD,1,"Venta correcta")
        self.assertEqual(self.expected(),4000)
        self.assertEqual(db.one("SELECT state FROM sale_requests")["state"],"Rechazada")
    def test_rounding_two_tubes_and_zero_stock_catalog(self):
        i=db.add_ingredient("Envase","Envases","u",0,.20,1,None,self.a)
        db.purchase(1,"B",[{"id":i,"qty":3,"price":.333,"unit":"u"}],True,"Billetera digital",self.a)
        with self.assertRaises(ValueError):self.preview(q={1:.25},kind="Devolución")
        for amount in [33,34,33]:
            self.reverse({"Billetera digital":amount},q={1:1},kind="Devolución")
        self.assertEqual(db.one("SELECT SUM(amount) net FROM supplier_flow")["net"],0)
        self.assertEqual(db.one("SELECT stock,avg_cost FROM ingredients WHERE id=?",(i,)),{"stock":0,"avg_cost":.20})
    def test_no_multiple_lines_overdraw(self):
        db.purchase(1,"Dos veces",[self.line,self.line],False,"Otro",self.a)
        db.sale({1:11},"Billetera digital",self.a,"two_ingredients")
        with self.assertRaises(ValueError):self.reverse({})
        self.assertEqual(self.stock()["stock"],3800)
        self.assertIsNone(db.one("SELECT id FROM purchase_returns"))
    def test_original_sale_closed(self):
        db.sale({1:1},"Billetera digital",self.a,"once")
        db.close_shift(self.a,30,"")
        with self.assertRaises(ValueError):db.void_sale(1,"rechazar",False,self.a,ADMIN_PASSWORD)
        self.assertEqual(self.stock()["stock"],1800)
        self.assertIsNone(db.one("SELECT id FROM expenses"))
    def test_duplicate_invoice_warning(self):
        self.buy(False,token="a"*32)
        with self.assertRaises(ValueError):
            db.purchase(1,"  compra ",[self.line],False,"Otro",self.a,token="b"*32)
        self.assertEqual(self.stock()["stock"],4000)
        self.reverse({})
        self.buy(False,token="b"*32)
        self.assertEqual(self.stock()["stock"],4000)
