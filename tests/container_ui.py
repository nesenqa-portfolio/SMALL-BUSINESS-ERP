"""Registra empaques y tarros por la interfaz, en base temporal."""
from synthetic_accounts import ADMIN_PASSWORD
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"test.db")
    import db
    db.init(); db.setup("Negocio de demostración","$","admin",ADMIN_PASSWORD)
    a=db.login("admin",ADMIN_PASSWORD)["id"]
    at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30); at.session_state["user"]={"id":a}; at.run()
    def check(): assert not at.exception,at.exception
    def click(label): next(b for b in at.button if b.label==label).click().run(); check()
    def go(page): at.radio(key="nav_page").set_value(page).run(); check()
    assert at.radio(key="nav_page").value=="Inicio"
    at.button(key="home_Insumos").click().run(); check()
    at.radio(key="inventory_view").set_value("Ingresar insumo").run()
    at.selectbox(key="new_kind").set_value("Empaque").run(); check()
    assert next(x for x in at.selectbox if x.label=="Unidad de compra").value=="u"
    at.text_input(key="new_name").set_value("Envase estándar")
    at.text_input(key="new_q_u").set_value("100")
    at.text_input(key="new_cost_u").set_value("0,35")
    click("INGRESAR INSUMO")
    assert db.one("SELECT stock FROM ingredients WHERE name='Envase estándar'")["stock"]==100
    at.selectbox(key="new_kind").set_value("Materia prima").run()
    at.radio(key="new_mode").set_value("Contenedores").run()
    next(x for x in at.selectbox if x.label=="Unidad del contenido").set_value("ml").run(); check()
    at.text_input(key="new_name").set_value("Material base")
    at.text_input(key="new_pack_count").set_value("30")
    at.text_input(key="new_pack_size_ml").set_value("390")
    at.text_input(key="new_pack_price").set_value("3,90")
    at.run(); check()
    assert any("11.7 L" in x.value for x in at.success)
    click("INGRESAR INSUMO")
    m=db.one("SELECT id,stock FROM ingredients WHERE name='Material base'")
    assert m["stock"]==11700
    with db.tx() as c: c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')")
    go("Compras")
    at.selectbox(key="buyi").set_value(m["id"]).run(); check()
    assert at.radio(key=f"buy_mode_{m['id']}_1").value=="Contenedores"
    at.text_input(key=f"buy_count_{m['id']}").set_value("30").run()
    click("Añadir insumo a compra"); click("Confirmar recepción")
    assert db.one("SELECT stock FROM ingredients WHERE id=?",(m["id"],))["stock"]==23400
    assert db.one("SELECT total FROM purchases")["total"]==11700
    print("OK unidades, alta por contenedor, compra y precio sugerido")
