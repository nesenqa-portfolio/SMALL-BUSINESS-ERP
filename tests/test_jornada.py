"""Pruebas de contrato del portal, la asistencia y la caja compartida."""
from synthetic_accounts import ADMIN_PASSWORD, SELLER_PASSWORD, ROTATED_PASSWORD
import sys,tempfile,unittest
from datetime import timedelta,datetime
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
from business_erp import jornada as j, operations as op, red
from movil.server import app

class Portal(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old=db.DB
        self.addCleanup(setattr,db,"DB",old)
        db.DB=Path(tmp.name)/"tmp.db"
        clock=patch.object(db,"local_now",return_value=datetime(2026,12,20,9))
        self.clock=clock.start()
        self.addCleanup(clock.stop)
        db.init()
        self.admin=db.setup("Small Business ERP","$","admin",ADMIN_PASSWORD)
        self.seller=op.seller("cajero-a@example.test",SELLER_PASSWORD,self.admin,None,"Vendedor A")
        milk=db.add_ingredient("Material base","Materiales","L",2,4,1,None,self.admin)
        db.create_product("Producto preparado","Producto","",None,[("Estándar","Variante A",10,{milk:200})],self.admin)
        self.sid=db.open_shift(self.admin,20,*red.LOCAL[1:])
        self.client=app.test_client()
        self.host="http://127.0.0.1:8502"
        self.path="/j/"+j.active()["code"]+"/api/"
    def get(self,path,**kwargs):
        return self.client.get(self.path+path,base_url=self.host,**kwargs)
    def post(self,path,**data):
        return self.client.post(self.path+path,base_url=self.host,json=data,headers={"X-ERP-Request":"1"})
    def login(self):
        self.assertEqual(self.post("login",user="CAJERO-A@example.test",password=SELLER_PASSWORD).status_code,200)
    def duty(self):
        self.login()
        self.assertEqual(self.post("entrada").status_code,200)
        return self.get("state").json["duty"]
    def bill(self):
        return dict(duty=self.duty(),cart={"1":1},total=1000,method=db.CASH_TRANSFER,cash=350,token="a"*32)
    def test_unauthorized(self):
        self.assertEqual(self.get("catalog").status_code,401)
        self.assertEqual(self.post("login",user="admin",password=ADMIN_PASSWORD).status_code,401)
        self.assertEqual(self.get("state",environ_overrides={"REMOTE_ADDR":"10.0.1.1"}).status_code,403)
        self.assertEqual(self.client.get(self.path+"state",base_url="http://otro:8502").status_code,403)
        self.assertEqual(self.client.post(self.path+"login",json={},base_url=self.host).status_code,403)
        self.assertEqual(self.client.post(self.path+"entrada",json={},base_url=self.host,headers={"X-ERP-Request":"1","Origin":"http://otro"}).status_code,403)
        self.login()
        self.assertEqual(self.get("catalog").status_code,401)
        self.assertEqual(self.post("sale").status_code,401)
        self.assertEqual(self.get("state").json["duty"],None)
        self.assertEqual(self.post("entrada").status_code,200)
        for name in ("sales","reports","history","staff","hours","employees","admin","database","balances"):
            self.assertEqual(self.get(name).status_code,404)
        self.assertEqual(set(self.get("state").json),set("name currency logo font accent background person duty".split()))
        self.assertEqual(set(self.get("catalog").json[0]),set("product name category photo id size flavor price available".split()))
    def test_idempotence_and_reports(self):
        order=self.bill()
        self.assertEqual(self.post("entrada").status_code,200)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM attendance")["n"],1)
        self.assertEqual(self.post("sale",**order).json,{"ok":True})
        db.init()
        self.login()
        self.assertEqual(self.post("sale",**order).json,{"ok":True})
        self.assertEqual(self.post("sale",**dict(order,cash=400)).status_code,409)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM sales")["n"],1)
        self.assertEqual(db.one("SELECT stock FROM ingredients")["stock"],1800)
        with db.tx() as c: self.assertEqual(db.expected(c,self.sid),2350)
        with self.assertRaises(ValueError): db.close_shift(self.admin,23.5,"")
        self.clock.return_value+=timedelta(hours=2,minutes=45)
        self.assertEqual(self.post("salida",duty=order["duty"]).status_code,200)
        self.assertEqual(self.post("sale",**order).status_code,401)
        self.clock.return_value+=timedelta(minutes=30)
        duty=self.duty()
        self.assertNotEqual(duty,order["duty"])
        self.assertEqual(self.post("sale",**dict(order,token="c"*32)).status_code,409)
        self.clock.return_value+=timedelta(hours=1)
        self.assertEqual(self.post("sale",**dict(order,duty=duty,token="b"*32)).status_code,200)
        sums,history=j.detail("2026-12-20","2026-12-21")
        self.assertEqual(len(history),2)
        self.assertEqual(sums[0]["Horas cerradas"],"02:45:00")
        self.assertEqual(sums[0]["En curso / revisar"],"01:00:00")
        self.assertEqual(sums[0]["Ingresos"],20)
        db.void_sale(2,"Duplicado",True,self.admin,ADMIN_PASSWORD)
        self.post("salida",duty=duty)
        sums,_=j.detail("2026-12-20","2026-12-21")
        self.assertEqual(sums[0]["Ingresos"],10)
        self.assertEqual(sums[0]["Ventas"],1)
        self.assertEqual(sums[0]["Horas cerradas"],"03:45:00")
        db.close_shift(self.admin,23.5,"")
        self.assertNotEqual(self.get("state").status_code,200)
    def test_validation(self):
        order=self.bill()
        for changes in ({"total":1},{"cart":{"1":0}},{"cart":{"1":True}},{"cart":{"1":1.5}},{"cash":1000},{"cash":0},{"cash":"50"},{"method":"Mixto"},{"cart":{"1":11},"total":11000}):
            self.assertEqual(self.post("sale",**dict(order,**changes)).status_code,409)
        self.assertFalse(db.one("SELECT * FROM sales"))
        self.assertEqual(db.one("SELECT stock FROM ingredients")["stock"],2000)
    def test_lost_phone_link_replacement(self):
        order=self.bill()
        old=self.client
        self.client=app.test_client();self.login()
        self.assertEqual(old.get(self.path+"catalog",base_url=self.host).status_code,401)
        j.renew(self.admin,self.sid,ADMIN_PASSWORD,*red.LOCAL[1:])
        self.assertNotEqual(self.post("sale",**order).status_code,200)
        self.path="/j/"+j.active()["code"]+"/api/"
        self.assertEqual(self.get("catalog").status_code,401)
        self.login()
        self.assertEqual(order["duty"],self.get("state").json["duty"])
        j.staff_settings(self.admin,ADMIN_PASSWORD,self.seller,"Vendedor A",True,ROTATED_PASSWORD)
        self.assertEqual(self.get("catalog").status_code,401)
        self.assertEqual(self.post("login",user="cajero-a@example.test",password=SELLER_PASSWORD).status_code,401)
    def test_expiry_and_correction(self):
        self.duty()
        self.clock.return_value+=timedelta(hours=20)
        self.assertNotEqual(self.get("catalog").status_code,200)
        r=db.one("SELECT * FROM attendance")
        args=(r["id"],r["started"],"2026-12-20T17:00:00","Olvidó marcar",(r["started"],None))
        with self.assertRaises(ValueError): j.correct(self.admin,"wrong",*args)
        j.correct(self.admin,ADMIN_PASSWORD,*args)
        with self.assertRaises(ValueError): j.correct(self.admin,ADMIN_PASSWORD,*args)
        self.assertEqual(j.detail("2026-12-20","2026-12-21")[0][0]["Horas cerradas"],"08:00:00")
        db.close_shift(self.admin,20,"")
        db.open_shift(self.admin,0,*red.LOCAL[1:])
        self.assertNotIn(j.active()["code"],self.path)
    def test_subnet(self):
        net={"host":"192.168.0.4","network":"192.168.0.0/24"}
        self.assertTrue(red.allowed(net,"192.168.0.109","192.168.0.4:8502"))
        self.assertFalse(red.allowed(net,"192.168.1.1","192.168.0.4:8502"))
        self.assertFalse(red.allowed(net,"8.8.8.8","192.168.0.4:8502"))
        self.assertFalse(red.allowed(net,"192.168.0.109","192.168.0.4:8501"))
    def test_purchases_from_drawer(self):
        with db.tx() as c: supplier=c.execute("INSERT INTO suppliers(name) VALUES('Material base')").lastrowid
        lines=[{"id":1,"qty":2,"price":4,"unit":"L"}]
        db.purchase(supplier,"N1",lines,True,db.CASH_TRANSFER,self.admin,
                    payments={"Efectivo":300,"Transferencia":500},drawer=self.sid)
        with db.tx() as c: self.assertEqual(db.expected(c,self.sid),1700)
        second=db.purchase(supplier,"N2",lines,False,"Otro",self.admin)
        db.pay_purchase(second,"Efectivo",self.admin,drawer=self.sid)
        with db.tx() as c: self.assertEqual(db.expected(c,self.sid),900)
        with self.assertRaises(ValueError): db.close_shift(self.admin,9,"",self.sid,1700)
        db.close_shift(self.admin,9,"",self.sid,900)
        with self.assertRaises(ValueError): db.purchase(supplier,"N3",lines,True,"Efectivo",self.admin,drawer=self.sid)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM purchases")["n"],2)
    def test_safe_recovery(self):
        import recuperar,sqlite3
        from business_erp import backups
        from contextlib import closing
        self.post("sale",**self.bill())
        backup=backups.snapshot("close")
        with self.assertRaises(ValueError): recuperar.recover(backup)
        target=db.DB.parent/"recovered"/"business_erp.db"
        recuperar.recover(backup,target)
        with closing(sqlite3.connect(target)) as conn:
            self.assertEqual(conn.execute("SELECT total FROM sales").fetchone()[0],1000)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sessions_local").fetchone()[0],0)
            self.assertNotEqual(conn.execute("SELECT code FROM day_links").fetchone()[0],j.active()["code"])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0],"ok")
    def test_simultaneous_sellers(self):
        from concurrent.futures import ThreadPoolExecutor
        self.post("sale",**self.bill())
        # Dos celulares distintos intentan llevarse las nueve porciones restantes.
        u2=op.seller("cajero-b@example.test",ADMIN_PASSWORD,self.admin)
        code=j.active()["code"]
        k1=j.digest(j.sign_in(code,"cajero-a@example.test",SELLER_PASSWORD))
        k2=j.digest(j.sign_in(code,"cajero-b@example.test",ADMIN_PASSWORD))
        with db.tx() as c:
            j.enter(c,j.session(c,code,k2))
            orders=[(j.session(c,code,k)["aid"],k) for k in (k1,k2)]
        def shift_sale(i):
            aid,key=orders[i]
            try:
                db.sale({1:9},"Efectivo",[self.seller,u2][i],"parallel"+str(i),mobile=(code,key,"mobile",aid))
            except ValueError: return False
            return True
        with ThreadPoolExecutor(max_workers=2) as pool: self.assertEqual(sum(pool.map(shift_sale,[0,1])),1)
        self.assertEqual(db.one("SELECT stock FROM ingredients")["stock"],0)
