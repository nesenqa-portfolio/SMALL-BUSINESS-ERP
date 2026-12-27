"""Prueba local de las dos interfaces y del cierre administrativo."""
from synthetic_accounts import ADMIN_PASSWORD, SELLER_PASSWORD
from pathlib import Path
import tempfile,sys,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"demo.db")
    import db
    from business_erp import jornada as j,red
    from movil.server import app
    db.init(); uid=db.setup("Negocio de demostración","$","admin",ADMIN_PASSWORD)
    milk=db.add_ingredient("Material base","Materiales","L",20,4,5,None,uid)
    db.create_product("Producto preparado","Producto","",None,[("Estándar","Variante A",10,{milk:200})],uid)
    at=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30)
    at.session_state["user"]={"id":uid}
    at.run()
    def check(): assert not at.exception,at.exception
    def go(page): at.radio(key="nav_page").set_value(page).run();check()
    def click(text): next(b for b in at.button if b.label==text).click().run();check()
    def fill(text,value): next(t for t in at.text_input if t.label==text).set_value(value)
    go("Empleados y usuarios")
    fill("Correo del vendedor","cajero-a@example.test")
    fill("Contraseña inicial",SELLER_PASSWORD)
    fill("Nombre para el reporte (opcional)","Vendedor A")
    click("Generar vendedor")
    assert db.one("SELECT COUNT(*) n FROM users")["n"]==2
    go("Inicio"); at.selectbox(key="open_net").select(red.LOCAL)
    click("Abrir jornada y generar enlace")
    shift=j.active()
    assert shift["host"]=="127.0.0.1"
    portal=app.test_client()
    root=red.url(shift)+"/api/"
    def post(name,**kw):
        r=portal.post(root+name,json=kw,headers={"X-ERP-Request":"1"})
        assert r.status_code==200,(r.status_code,r.data)
    post("login",user="cajero-a@example.test",password=SELLER_PASSWORD);post("entrada")
    duty=portal.get(root+"state").json["duty"]
    post("sale",cart={"1":1},total=1000,token="a"*32,duty=duty,method="Efectivo")
    go("Empleados y usuarios")
    assert at.dataframe[0].value.iloc[0]["Ingresos"]==10
    go("Caja y ventas")
    assert next(b for b in at.button if b.label=="Confirmar cierre de caja").disabled
    go("Empleados y usuarios")
    fill("Motivo del cambio","Salida olvidada")
    next(t for t in at.text_input if t.label=="Tu contraseña de administrador").set_value(ADMIN_PASSWORD)
    click("Guardar asistencia y cerrar turno")
    assert db.one("SELECT ended FROM attendance")["ended"], at.error
    go("Caja y ventas")
    at.text_input(key="cash_1").set_value("10")
    at.checkbox(key="end_1").check().run();check()
    click("Confirmar cierre de caja")
    assert not j.active()
    assert db.one("SELECT counted,expected FROM shifts")==dict(counted=1000,expected=1000)
    print("OK creación, apertura, venta, asistencia, corrección y cierre de jornada")
