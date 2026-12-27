"""Prueba de instalación desde cero: sin credenciales ni catálogo preexistentes."""
from synthetic_accounts import ADMIN_PASSWORD
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as tmp:
    os.environ["ERP_DB"]=str(Path(tmp)/"new.db")
    import db
    app=Path(__file__).resolve().parents[1]/"app.py"
    at=AppTest.from_file(str(app),default_timeout=30).run()
    def check(): assert not at.exception,at.exception
    def click(label):
        next(b for b in at.button if b.label==label).click().run(); check()
    def fill(key,value): at.text_input(key=key).set_value(value)
    check()
    assert db.one("SELECT COUNT(*) n FROM users")["n"]==0
    fill("welcome_b_name","");click("Continuar a la apariencia")
    assert at.error
    fill("welcome_b_name","Small Business ERP");fill("welcome_b_branch","Local centro")
    fill("welcome_b_phone","000000000"); fill("welcome_b_tax","00000000000"); fill("welcome_b_email","local@example.test")
    click("Continuar a la apariencia")
    at.selectbox(key="welcome_style_font").set_value("Moderna").run(); check()
    click("Volver a datos del negocio")
    assert at.text_input(key="welcome_b_name").value=="Small Business ERP"
    assert at.text_input(key="welcome_b_branch").value=="Local centro"
    click("Continuar a la apariencia")
    assert at.selectbox(key="welcome_style_font").value=="Moderna"
    click("Continuar a la cuenta")
    def field(label,value): next(t for t in at.text_input if t.label==label).set_value(value)
    field("Tu nombre","Persona de prueba"); field("Correo o nombre de usuario *","admin@example.test")
    field("Crea una contraseña *",ADMIN_PASSWORD); field("Repite la contraseña *","wrong123")
    click("Crear mi negocio y empezar")
    assert at.error and db.one("SELECT COUNT(*) n FROM users")["n"]==0
    field("Repite la contraseña *",ADMIN_PASSWORD)
    click("Crear mi negocio y empezar")
    assert at.radio(key="nav_page").value=="Inicio"
    assert db.one("SELECT COUNT(*) n FROM users")["n"]==1
    assert db.one("SELECT role FROM users")["role"]=="Admin"
    assert db.one("SELECT value FROM settings WHERE key='branch_name'")["value"]=="Local centro"
    assert db.one("SELECT value FROM settings WHERE key='tax_id'")["value"]=="00000000000"
    assert db.one("SELECT font FROM branding")["font"]=="Moderna"
    assert db.one("SELECT COUNT(*) n FROM ingredients")["n"]==0
    # El asistente desaparece definitivamente y la cuenta creada inicia sesión.
    click("Cerrar sesión")
    field("Correo o usuario","admin@example.test"); field("Contraseña",ADMIN_PASSWORD);click("Iniciar sesión")
    assert at.radio(key="nav_page").value=="Inicio"
    at.radio(key="nav_page").set_value("Configuración").run();check()
    assert at.text_input(key="edit_business_branch").value=="Local centro"
    at.text_input(key="edit_business_branch").set_value("Local nuevo")
    click("Guardar datos del negocio")
    assert db.one("SELECT value FROM settings WHERE key='branch_name'")["value"]=="Local centro"
    at.text_input(key="verify_settings").set_value(ADMIN_PASSWORD)
    click("Guardar datos del negocio")
    assert db.one("SELECT value FROM settings WHERE key='branch_name'")["value"]=="Local nuevo"
    print("OK instalación vacía, asistente por pasos, personalización persistente, admin único, login y configuración protegida")
