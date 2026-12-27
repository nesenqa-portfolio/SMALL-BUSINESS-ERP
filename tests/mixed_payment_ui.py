"""Prueba de la nueva opción en compra y gasto, con base temporal."""
from synthetic_accounts import ADMIN_PASSWORD
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"test.db")
    import db
    db.init(); a=db.setup("Negocio de demostración","$","admin",ADMIN_PASSWORD)
    ing=db.add_ingredient("Material base","Materiales","L",20,5,1,None,a)
    with db.tx() as c: c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')")
    at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30)
    at.session_state["user"]={"id":a}; at.run()
    def check(): assert not at.exception,at.exception
    def click(label): next(b for b in at.button if b.label==label).click().run();check()
    def go(page): at.radio(key="nav_page").set_value(page).run();check()
    go("Compras")
    at.text_input(key=f"buy_qty_{ing}_L").set_value("20").run();check()
    click("Añadir insumo a compra")
    at.selectbox(key="buy_payment_method").set_value(db.CASH_TRANSFER).run();check()
    at.text_input(key="mix_purchase_10000").set_value("40").run();check()
    click("Confirmar recepción")
    assert {r["method"]:r["amount"] for r in db.rows("SELECT * FROM purchase_payment_parts")}=={"Efectivo":4000,"Transferencia":6000}
    go("Finanzas")
    at.text_input(key="expense_desc").set_value("Transporte")
    at.text_input(key="expense_amount").set_value("20").run();check()
    at.selectbox(key="expense_method").set_value(db.CASH_TRANSFER).run();check()
    at.text_input(key="mix_expense_2000").set_value("7").run()
    click("Registrar gasto")
    assert {r["method"]:r["amount"] for r in db.rows("SELECT * FROM expense_payment_parts")}=={"Efectivo":700,"Transferencia":1300}
    go("Reportes")
    print("OK compra y gasto mixto desde la interfaz y reporte")
