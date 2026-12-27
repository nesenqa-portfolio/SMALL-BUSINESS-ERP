"""Prueba sintética de consultas indexadas; no representa latencia de caja ni concurrencia."""
from synthetic_accounts import ADMIN_PASSWORD
import sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"load.db"; db.init(); db.setup("Carga","$","admin",ADMIN_PASSWORD)
    u=db.login("admin",ADMIN_PASSWORD)["id"]; sh=db.open_shift(u,0)
    n=200000
    start=time.perf_counter()
    with db.tx() as c:
        c.executemany("INSERT INTO sales(date,user_id,shift_id,total,cost,method,token) VALUES(?,?,?,?,?,?,?)",((f"2025-{(i%12)+1:02d}-{(i%28)+1:02d}T12:00:00",u,sh,1000,300,"Efectivo",f"synthetic-{i}") for i in range(n)))
    build=time.perf_counter()-start
    start=time.perf_counter()
    r=db.one("SELECT COUNT(*) n,SUM(total) total FROM sales WHERE status='OK' AND date>=? AND date<?",("2025-01-01","2026-01-01"))
    elapsed=time.perf_counter()-start
    assert r["n"]==n and r["total"]==n*1000
    print(f"{n:,} ventas sintéticas: inserción {build:.2f}s; agregado anual {elapsed:.3f}s")
