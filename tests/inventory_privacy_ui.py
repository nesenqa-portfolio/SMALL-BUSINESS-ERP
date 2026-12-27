"""Comprueba los datos enviados por Streamlit con y sin permiso de consulta."""
from synthetic_accounts import ADMIN_PASSWORD
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from streamlit.testing.v1 import AppTest

with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"] = str(Path(tmp) / "inventario.db")
    import db

    db.init()
    uid = db.setup("Negocio de demostración", "$", "admin", ADMIN_PASSWORD)
    milk = db.add_ingredient("Material base", "Materiales", "ml", 30, 3.90, 2, None, uid,
                             container={"name": "Tarro", "content": 390})
    cups = db.add_ingredient("Envase", "Empaques", "u", 100, .35, 5, None, uid)
    db.create_product("Producto preparado", "Productos", "", None, [("Estándar", "Variante A", 12, {milk: 200, cups: 1})], uid)
    db.open_shift(uid, 20)
    db.sale({1: 1}, "Billetera digital", uid, "venta-prueba")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25)
    at.session_state["user"] = {"id": uid}
    at.run()

    def go(page):
        at.radio(key="nav_page").set_value(page).run()
        assert not at.exception, at.exception

    def click(key):
        at.button(key=key).click().run()
        assert not at.exception, at.exception

    def show(key):
        click(key)
        at.text_input(key="stock_view_password").set_value(ADMIN_PASSWORD)
        click("stock_view_submit")

    def cards():
        return " ".join(str(t.proto) for t in at.get("html"))

    def locked():
        assert at.metric[-1].value == "$ ****"
        assert all(s in cards() for s in ("11.5 L", "99 unidades", "$ ****"))
        assert all(s not in cards() for s in ("115.00", "34.65", "0.35 por unidad"))

    go("Insumos")
    locked()
    show(f"stock_reveal_{milk}")
    assert at.metric[-1].value == "$ ****"
    assert "115.00" in cards() and "34.65" not in cards()
    click("stock_hide")
    locked()
    show("stock_reveal_total")
    assert at.metric[-1].value == "$ 149.65"
    assert "115.00" not in cards() and "34.65" not in cards()
    click("stock_hide")
    show("stock_reveal_all")
    assert at.metric[-1].value == "$ 149.65"
    assert "115.00" in cards() and "34.65" in cards()
    go("Cierre de inventario")
    assert (at.dataframe[0].value["Costo"] == "****").all()
    assert (at.dataframe[1].value["Costo unitario"] == "****").all()
    show("stock_reveal_closing")
    assert dict(zip(at.dataframe[0].value["Insumo"], at.dataframe[0].value["Costo"])) == {"Material base": 2., "Envase": .35}
    assert set(at.dataframe[1].value["Costo unitario"]) == {.01, .35}
    go("Insumos")
    locked()
    print("OK privacidad por insumo, total, todos los importes, consumo y movimientos")
