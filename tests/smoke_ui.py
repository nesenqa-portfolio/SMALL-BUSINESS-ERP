"""Prueba de navegación local con datos temporales; no modifica datos del negocio."""
from synthetic_accounts import ADMIN_PASSWORD
import sys, tempfile, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"smoke.db")
    import db
    app=Path(__file__).resolve().parents[1]/"app.py"
    at=AppTest.from_file(str(app),default_timeout=30).run(timeout=30)
    assert not at.exception,at.exception
    db.setup("Prueba","$","admin",ADMIN_PASSWORD)
    uid=db.login("admin",ADMIN_PASSWORD)["id"]
    at.session_state["user"]={"id":uid}
    at.run(timeout=30)
    def navigate():
        nav=next(r for r in at.radio if r.label=="Navegación")
        for page in list(nav.options):
            next(r for r in at.radio if r.label=="Navegación").set_value(page)
            at.run(timeout=30)
            assert not at.exception,(page,[e.message for e in at.exception])
            print("OK",page)
    navigate()
    milk=db.add_ingredient("Material base","Materiales","L",20,4,5,None,uid)
    db.create_product("Producto preparado","Productos","",None,[("Estándar","Variante A",10,{milk:200})],uid)
    db.open_shift(uid,20)
    db.sale({db.one("SELECT id FROM variants")["id"]:1},"Efectivo",uid,"smoke")
    navigate()

    next(r for r in at.radio if r.label=="Navegación").set_value("Punto de venta")
    at.run(timeout=30)
    next(b for b in at.button if b.label=="Producto preparado").click().run(timeout=30)
    assert not at.exception
    next(b for b in at.button if b.label=="Añadir al carrito").click().run(timeout=30)
    assert not at.exception
    next(b for b in at.button if b.label=="CONFIRMAR VENTA").click().run(timeout=30)
    assert not at.exception
    assert db.one("SELECT COUNT(*) AS n FROM sales")["n"]==2
    assert db.one("SELECT stock FROM ingredients WHERE id=?",(milk,))["stock"]==19600
    print("OK venta completa desde interfaz y stock descontado")
