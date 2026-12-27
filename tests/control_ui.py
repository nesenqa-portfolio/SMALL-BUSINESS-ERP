"""Ejecuta el recorrido del administrador con una base de prueba."""
from synthetic_accounts import ADMIN_PASSWORD
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"test.db")
    import db
    from business_erp import control
    db.init(); a=db.setup("Small Business ERP","$","admin",ADMIN_PASSWORD)
    ing=db.add_ingredient("Material base","Materiales","L",20,5,1,None,a)
    with db.tx() as c: c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')")
    sh=db.open_shift(a,30,"127.0.0.1","127.0.0.0/8")
    db.create_product("Producto preparado","Productos","",None,[("Estándar","Variante A",10,{ing:200})],a)
    at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=25)
    at.session_state["user"]={"id":a};at.run()
    def check():
        assert not at.exception,at.exception
        assert not at.error,[t.value for t in at.error]
    def click(label): next(b for b in at.button if b.label==label).click().run();check()
    def go(page): at.radio(key="nav_page").set_value(page).run();check()
    def fill(key,value): next(x for x in at.text_input if x.key and x.key.startswith(key)).set_value(value)
    go("Compras")
    at.text_input(key=f"buy_qty_{ing}_L").set_value("2").run()
    click("Añadir insumo a compra")
    fill("purchase_ref","R-1")
    fill("pause_buy_name","Primera")
    click("Guardar compra en pausa")
    assert not db.one("SELECT * FROM purchases")
    go("Inicio");go("Compras");click("Retomar")
    assert at.text_input(key="purchase_ref").value=="R-1"
    assert not at.checkbox(key="buy_paid").value
    click("Confirmar recepción")
    assert db.one("SELECT stock FROM ingredients")["stock"]==22000
    at.selectbox(key="review_buy").select(1).run();check()
    at.radio(key="choice_1").set_value("Anular compra").run();check()
    fill("reason_","Error");fill("pw_",ADMIN_PASSWORD)
    next(x for x in at.checkbox if x.key and x.key.startswith("checked_")).check()
    click("Confirmar · Anular compra")
    assert db.one("SELECT stock FROM ingredients")["stock"]==20000
    assert db.one("SELECT status FROM purchase_state")["status"]=="Anulada"
    go("Punto de venta");click("Producto preparado");click("Añadir al carrito")
    fill("pause_name","Mesa 3")
    click("Guardar venta en pausa")
    assert not db.one("SELECT * FROM sales")
    click("Retomar");click("CONFIRMAR VENTA")
    assert db.one("SELECT stock FROM ingredients")["stock"]==19800
    go("Caja y ventas")
    at.radio(key="what_void_1").set_value("No se preparó · devolver insumos")
    fill("why_void_","Duplicado");fill("auth_void_",ADMIN_PASSWORD)
    at.checkbox(key="check_void_1").check()
    click("Anular venta")
    assert db.one("SELECT status FROM sales")["status"]=="ANULADA"
    assert db.one("SELECT stock FROM ingredients")["stock"]==20000
    go("Reportes")
    print("OK pausas, reanudación, anulación de compra, anulación de venta e informes")
