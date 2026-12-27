"""Prueba de campos digitables y reautenticación por modificación."""
from synthetic_accounts import ADMIN_PASSWORD
import os, tempfile, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"test.db")
    import db
    db.init()
    db.setup("Prueba","$","admin",ADMIN_PASSWORD)
    uid=db.login("admin",ADMIN_PASSWORD)["id"]
    i=db.add_ingredient("Material base","Materiales","L",20,4,5,None,uid)
    p=db.create_product("Producto preparado","Productos","",None,[("Estándar","Variante A",10,{i:200})],uid)
    app=Path(__file__).resolve().parents[1]/"app.py"
    at=AppTest.from_file(str(app),default_timeout=30); at.session_state["user"]={"id":uid}
    at.run(timeout=30)
    def go(page):
        next(r for r in at.radio if r.label=="Navegación").set_value(page); at.run()
        assert not at.exception,at.exception
    def set_radio(key,value):
        at.radio(key=key).set_value(value).run()
        assert not at.exception,at.exception
    def fill(key,value): at.text_input(key=key).set_value(value)
    def submit(label):
        next(b for b in at.button if b.label==label).click().run()
        assert not at.exception,at.exception
    def stock(): return db.one("SELECT stock FROM ingredients WHERE id=?",(i,))["stock"]
    go("Insumos"); set_radio("inventory_view","Editar / ajustar")
    fill(f"actual_{i}_L","17,5")
    next(t for t in at.text_input if t.label=="Motivo obligatorio").set_value("Conteo")
    fill(f"verify_stock_{i}_L","incorrecta")
    submit("Confirmar ajuste")
    assert stock()==20000
    assert any("Contraseña incorrecta" in e.value for e in at.error)
    fill(f"verify_stock_{i}_L",ADMIN_PASSWORD)
    submit("Confirmar ajuste")
    assert stock()==17500
    assert at.text_input(key=f"verify_stock_{i}_L").value==""
    fill(f"actual_{i}_L","16")
    next(t for t in at.text_input if t.label=="Motivo obligatorio").set_value("Conteo")
    submit("Confirmar ajuste")
    assert stock()==17500
    # Second successful modification must re-authenticate.
    fill(f"verify_stock_{i}_L",ADMIN_PASSWORD)
    submit("Confirmar ajuste")
    assert stock()==16000
    assert at.text_input(key=f"verify_stock_{i}_L").value==""
    # Edit a product; password protected.
    go("Productos y recetas"); set_radio("recipe_view","Editar producto / receta")
    next(t for t in at.text_input if t.label=="Nombre").set_value("Producto preparado nuevo")
    submit("Actualizar producto")
    assert db.one("SELECT name FROM products WHERE id=?",(p,))["name"]=="Producto preparado"
    fill(f"verify_product_{p}",ADMIN_PASSWORD)
    submit("Actualizar producto")
    assert db.one("SELECT name FROM products WHERE id=?",(p,))["name"]=="Producto preparado nuevo"
    assert at.text_input(key=f"verify_product_{p}").value==""
    # POS works without requesting password and accepts typed quantity.
    db.open_shift(uid,0)
    go("Punto de venta"); submit("Producto preparado nuevo")
    fill("posqty","2"); submit("Añadir al carrito"); submit("CONFIRMAR VENTA")
    assert db.one("SELECT total FROM sales")["total"]==2000
    assert stock()==15600
    print("OK: edición protegida, contraseña vacía después de cada cambio, unidades decimales por teclado, venta sin contraseña")
