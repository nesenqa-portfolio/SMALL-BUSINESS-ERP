"""Un inicio para el administrador en esta PC y el portal móvil en la red local."""
from pathlib import Path
from threading import Thread
import os, socket, sys, time, urllib.request, webbrowser
from waitress import create_server
import db
from business_erp import backups,red
from movil.server import app

def navegador():
    for _ in range(60):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8501/_stcore/health",timeout=1) as r:
                if r.status==200: break
        except OSError: pass
        time.sleep(.5)
    else: return
    if not os.environ.get("ERP_SIN_NAVEGADOR"): webbrowser.open("http://127.0.0.1:8501")

def copias():
    flag=db.DB.parent/"aviso_respaldo.txt"
    while True:
        try:
            if db.one("SELECT id FROM users LIMIT 1"): backups.scheduled()
            flag.unlink(missing_ok=True)
        except Exception as exc:
            print("Revisa las copias de seguridad:",exc)
            try: flag.write_text(db.now(),encoding="utf8")
            except OSError: pass
        time.sleep(300)

def main():
    os.chdir(Path(__file__).resolve().parent)
    if "--practica" in sys.argv:
        db.DB=db.ROOT/"practica"/"ensayo.db"
        os.environ["ERP_DB"]=str(db.DB)
        os.environ["ERP_PRACTICA"]="1"
        print("MODO PRACTICA: base de pruebas separada del local.")
    try:
        # Un puerto recién cerrado puede seguir en TIME_WAIT al pasar de práctica al local.
        # Comprobamos si hay otro servidor escuchando sin intentar reservar el puerto.
        with socket.socket() as probe:
            probe.settimeout(.5)
            if probe.connect_ex(("127.0.0.1",8501))==0:
                raise OSError("El panel de administracion ya esta en uso.")
        portal=create_server(app,host="0.0.0.0",port=red.PORT,threads=8,max_request_body_size=65536,expose_tracebacks=False)
    except OSError as exc:
        raise SystemExit("Los puertos 8501 y 8502 deben estar disponibles. Comprueba si Small Business ERP ya esta abierto.\n"+str(exc))
    db.init()
    os.environ["ERP_PORTAL"]="1"
    for fn in (portal.run,copias,navegador): Thread(target=fn,daemon=True).start()
    print("\nSmall Business ERP | Administracion: http://127.0.0.1:8501\nComparte el enlace desde Inicio. Manten esta ventana abierta.\n")
    from streamlit.web import cli
    sys.argv=["streamlit","run","app.py","--server.address=127.0.0.1","--server.port=8501","--server.headless=true","--server.fileWatcherType=none"]
    try: cli.main()
    finally: portal.close()
if __name__=="__main__": main()
