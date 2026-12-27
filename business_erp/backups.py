"""Respaldo consistente, rotación, integridad; puede ejecutarse sin Streamlit."""
from pathlib import Path
from datetime import datetime,timedelta
import os, sqlite3, uuid
import db
def snapshot(kind="hourly",directory=None):
    root=Path(directory) if directory else db.DB.parent/"backups"
    root.mkdir(parents=True,exist_ok=True)
    stamp=db.local_now()
    if kind=="hourly": suffix=stamp.strftime("%Y%m%d_%H")
    elif kind=="daily": suffix=stamp.strftime("%Y%m%d")
    elif kind=="weekly": suffix=f"{stamp.isocalendar().year}_W{stamp.isocalendar().week:02d}"
    else: suffix=stamp.strftime("%Y%m%d_%H%M%S")+"_"+uuid.uuid4().hex[:6]
    target=root/f"{db.DB.stem}_{kind}_{suffix}.db"
    if target.exists(): return target
    tmp=root/f".{uuid.uuid4().hex}.tmp"
    try:
        db.backup(tmp)
        with sqlite3.connect(tmp) as c:
            if c.execute("PRAGMA quick_check").fetchone()[0]!="ok": raise ValueError("Respaldo inválido.")
        os.replace(tmp,target)
    finally: tmp.unlink(missing_ok=True)
    # 48 horas de copias horarias y 45 días de cierres. Las manuales no se borran.
    for label,days in (("hourly",2),("close",45),("daily",30),("weekly",84)):
        for p in root.glob(f"{db.DB.stem}_{label}_*.db"):
            if datetime.fromtimestamp(p.stat().st_mtime)<datetime.now()-timedelta(days=days): p.unlink(missing_ok=True)
    return target

def scheduled(directory=None):
    files=[snapshot(kind,directory) for kind in ("hourly","daily","weekly")]
    return files
