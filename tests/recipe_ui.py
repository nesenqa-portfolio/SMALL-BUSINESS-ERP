"""Registro de receta con insumos seleccionados y conversión de unidades."""
from synthetic_accounts import ADMIN_PASSWORD
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"demo.db")
    import db
    db.init(); db.setup("Prueba","$","admin",ADMIN_PASSWORD)
    uid=db.login("admin",ADMIN_PASSWORD)["id"]
    milk=db.add_ingredient("Material base","Materiales","L",20,4,5,None,uid)
    berry=db.add_ingredient("Variante A","Frutas","kg",4,12,1,None,uid)
    at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30)
    at.session_state["user"]={"id":uid}; at.run()
    next(r for r in at.radio if r.label=="Navegación").set_value("Productos y recetas").run()
    next(t for t in at.text_input if t.label=="Nombre principal").set_value("Producto preparado")
    at.text_input(key="price_direct_Estándar_Variante A").set_value("10")
    at.multiselect(key="select_direct_Estándar_Variante A").set_value([milk,berry]).run()
    at.selectbox(key=f"unit_direct_Estándar_Variante A_{milk}").set_value("L").run()
    at.text_input(key=f"qty_direct_Estándar_Variante A_{milk}_L").set_value("0,2")
    at.text_input(key=f"qty_direct_Estándar_Variante A_{berry}_g").set_value("100")
    next(b for b in at.button if b.label=="INGRESAR RECETA").click().run()
    assert not at.exception,at.exception
    assert db.one("SELECT price FROM variants")["price"]==1000
    recipe={r["ingredient_id"]:r["qty"] for r in db.rows("SELECT * FROM recipes")}
    assert recipe=={milk:200.0,berry:100.0},recipe
    print("OK: receta creada con 0,2 L de material base y 100 g de material adicional")
