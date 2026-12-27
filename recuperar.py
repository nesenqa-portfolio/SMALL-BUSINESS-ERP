"""Recupera un respaldo de esta versión solo en una instalación nueva y vacía."""
from contextlib import closing
from pathlib import Path
import secrets,sqlite3,sys,uuid
import db

def recover(source,target=None):
    source=Path(source).resolve(strict=True)
    dest=Path(target or db.DB)
    if source==dest or any(Path(str(dest)+s).exists() for s in ("","-wal","-shm","-journal")):
        raise ValueError("La carpeta ya tiene datos. Extrae el ZIP en una carpeta nueva y ejecuta recuperar.py allí antes de iniciar.")
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_name("recovery_"+uuid.uuid4().hex+".tmp")
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(tmp)) as out:
            src.execute("PRAGMA trusted_schema=OFF")
            if src.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or src.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("El respaldo está dañado.")
            tables={row[0] for row in src.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if not {"users","branding","sales","day_links","duty","purchase_drawer","sales_duty","sessions_local"}<=tables:
                raise ValueError("Este archivo no es un respaldo compatible de la aplicación.")
            src.backup(out)
            out.execute("PRAGMA trusted_schema=OFF")
            out.execute("PRAGMA journal_mode=DELETE")
            with out:
                out.execute("DELETE FROM sessions_local")
                for (sid,) in out.execute("SELECT id FROM shifts WHERE closed IS NULL").fetchall():
                    out.execute("UPDATE day_links SET code=?,host='127.0.0.1',network='127.0.0.0/8' WHERE shift=?",(secrets.token_urlsafe(18),sid))
                out.execute("INSERT INTO audit(date,action,details) VALUES(?,?,?)",(db.now(),"Recuperación","Accesos móviles invalidados"))
            if out.execute("PRAGMA quick_check").fetchone()[0]!="ok": raise ValueError("Copia inválida.")
        # La creación exclusiva evita que el proceso reemplace una base creada entretanto.
        with dest.open("xb") as dst, tmp.open("rb") as src:
            import shutil
            shutil.copyfileobj(src,dst)
        return dest
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__":
    try:
        if len(sys.argv)!=2: raise ValueError('Usa python recuperar.py "ruta del respaldo.db"')
        print("Recuperado en",recover(sys.argv[1]))
        print("Inicia con python iniciar.py y verifica la última venta. Si había jornada abierta, genera otro enlace.")
    except (ValueError,sqlite3.Error,OSError) as e: raise SystemExit(str(e))
