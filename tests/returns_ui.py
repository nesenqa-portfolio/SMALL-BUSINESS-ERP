from synthetic_accounts import ADMIN_PASSWORD
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"test.db")
    import db
    from business_erp import control
    db.init();a=db.setup("Small Business ERP","$","admin",ADMIN_PASSWORD)
    i=db.add_ingredient("Material base","Materiales","L",2,4,1,None,a)
    with db.tx() as c:c.execute("INSERT INTO suppliers(name) VALUES('Proveedor')")
    sh=db.open_shift(a,30,"127.0.0.1","127.0.0.0/8")
    db.purchase(1,"R-45",[dict(id=i,unit="L",qty=2,price=6)],True,db.CASH_TRANSFER,a,
            payments={"Efectivo":400,"Transferencia":800},drawer=sh)
    at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=25)
    at.session_state["user"]={"id":a};at.run()
    def check():
        assert not at.exception,at.exception
        assert not at.error,[t.value for t in at.error]
    def click(label):next(b for b in at.button if b.label==label).click().run();check()
    def go(page):at.radio(key="nav_page").set_value(page).run();check()
    def widget(group,prefix):return next(x for x in group if x.key and x.key.startswith(prefix))
    def val(key,value):widget(at.text_input,key).set_value(value)
    go("Compras")
    at.selectbox(key="review_buy").select(1).run();check()
    at.radio(key="choice_1").set_value("Devolver una parte").run();check()
    val("ret_","1000");at.run();check()
    val("refund_","2");at.run();check()
    widget(at.radio,"where_").set_value("En la caja abierta").run();check()
    val("reason_","Reintegro parcial");val("pw_",ADMIN_PASSWORD)
    widget(at.checkbox,"checked_").check()
    click("Confirmar · Devolver una parte")
    assert db.one("SELECT stock FROM ingredients")["stock"]==3000
    with db.tx() as c:assert db.expected(c,sh)==2800
    at.selectbox(key="review_buy").select(1).run();check()
    at.radio(key="choice_1").set_value("Anular y preparar corrección").run();check()
    widget(at.radio,"where_").set_value("En la caja abierta").run();check()
    val("reason_","Corrección");val("pw_",ADMIN_PASSWORD)
    widget(at.checkbox,"checked_").check()
    click("Confirmar · Anular y preparar corrección")
    click("Retomar")
    assert at.text_input(key="purchase_ref").value=="R-45"
    val("line_0_","500");click("Actualizar línea");click("Confirmar recepción")
    assert db.one("SELECT stock FROM ingredients")["stock"]==2500
    with db.tx() as c: assert db.expected(c,sh)==3000
    print("OK devolución parcial mixta, corrección, reingreso y caja")
