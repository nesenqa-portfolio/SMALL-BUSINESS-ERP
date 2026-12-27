"""Ejecuta con el programador de tareas de Windows (cada hora)."""
import sys
import db
from business_erp.backups import scheduled
if not db.DB.exists(): raise SystemExit("No existe la base de datos. No se creará una vacía.")
print(scheduled(sys.argv[1] if len(sys.argv)>1 else None))
