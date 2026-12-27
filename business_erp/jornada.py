"""Caja única del local. Todo cambio de estado se comprueba dentro de la transacción."""
from datetime import datetime, timedelta
from contextlib import closing
import hashlib, secrets, sqlite3, time
import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions_local (
    hash TEXT PRIMARY KEY, user_id INTEGER UNIQUE REFERENCES users(id),
    shift INTEGER NOT NULL REFERENCES shifts(id), expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS day_links (
    shift INTEGER PRIMARY KEY REFERENCES shifts(id), code TEXT NOT NULL UNIQUE,
    deadline TEXT NOT NULL, host TEXT NOT NULL, network TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS duty (
    attendance_id INTEGER PRIMARY KEY REFERENCES attendance(id),
    shift INTEGER NOT NULL REFERENCES shifts(id), user_id INTEGER NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS sales_duty (
    sale_id INTEGER PRIMARY KEY REFERENCES sales(id),
    attendance_id INTEGER NOT NULL REFERENCES attendance(id), fingerprint TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS by_duty ON sales_duty(attendance_id);
CREATE INDEX IF NOT EXISTS by_day ON duty(shift,user_id);
CREATE TABLE IF NOT EXISTS purchase_drawer(
    payment INTEGER PRIMARY KEY REFERENCES purchase_payments(id),
    shift INTEGER NOT NULL REFERENCES shifts(id), cash INTEGER NOT NULL CHECK(cash>0));
CREATE INDEX IF NOT EXISTS by_purchase_drawer ON purchase_drawer(shift);
CREATE INDEX IF NOT EXISTS by_attendance ON attendance(started,ended);
CREATE INDEX IF NOT EXISTS by_expense_drawer ON expenses(shift_id);
CREATE INDEX IF NOT EXISTS by_order_status ON sales(order_status,status);
CREATE INDEX IF NOT EXISTS by_stock_movement ON movements(kind,date);
"""
def until(start):
    # Se permiten cierres nocturnos en la madrugada siguiente.
    dt=datetime.fromisoformat(start)
    return (dt.replace(hour=4,minute=0,second=0)+timedelta(days=int(dt.hour>=4))).isoformat(timespec="seconds")

def active():
    return db.one("""SELECT s.*,l.code,l.deadline,l.host,l.network FROM shifts s
        JOIN day_links l ON l.shift=s.id WHERE s.closed IS NULL""")

def admin(c,uid):
    if not c.execute("SELECT 1 FROM users WHERE id=? AND active=1 AND role='Admin'",(uid,)).fetchone():
        raise ValueError("Solo el administrador puede gestionar la jornada.")

def share(c,sid,opened,host,network):
    c.execute("INSERT INTO day_links VALUES(?,?,?,?,?)",(sid,secrets.token_urlsafe(18),until(opened),host,network))

def renew(uid,sid,password,host,network):
    with db.tx() as c:
        db.require_password(c,uid,password,roles=("Admin",))
        res=c.execute("""UPDATE day_links SET code=?,host=?,network=? WHERE shift=?
                     AND deadline>? AND shift IN (SELECT id FROM shifts WHERE closed IS NULL)""",
                     (secrets.token_urlsafe(18),host,network,sid,db.now()))
        if not res.rowcount: raise ValueError("Actualiza el panel o cierra la jornada vencida.")
        c.execute("DELETE FROM sessions_local WHERE shift=?",(sid,))
        db.audit(c,uid,"Cambio de enlace de jornada",sid)

def link(c,code):
    row=c.execute("""SELECT l.* FROM day_links l JOIN shifts s ON s.id=l.shift
                     WHERE code=? AND s.closed IS NULL AND deadline>?""",(code,db.now())).fetchone()
    if not row: raise ValueError("El enlace ya no está activo. Pide al administrador el de la jornada actual.")
    return row

def session(c,code,key):
    l=link(c,code)
    data=c.execute("""SELECT u.id uid, u.employee_id eid,e.name, a.id aid,
                 l.shift FROM sessions_local l JOIN users u ON u.id=l.user_id
                 JOIN employees e ON e.id=u.employee_id
                 LEFT JOIN attendance a ON a.employee_id=e.id AND a.ended IS NULL
                 WHERE l.hash=? AND l.shift=? AND l.expires>? AND u.active=1
                 AND e.active=1 AND u.role='Cajero'""",(key,l['shift'],time.time())).fetchone()
    if not data: raise PermissionError("Inicia sesión con tu cuenta de vendedor.")
    return data

def sign_in(code,user,pwd):
    # La puerta móvil nunca autentica credenciales del administrador.
    with closing(db.connect()) as c: link(c,code)
    candidate=db.one("SELECT id,password FROM users WHERE username=? AND role='Cajero' AND active=1",(user.strip(),))
    u=db.login(user,pwd) if candidate else None
    if not u or u["role"]!="Cajero": raise PermissionError("Revisa tu correo y contraseña o pide ayuda al administrador.")
    token=secrets.token_urlsafe(32)
    with db.tx() as c:
        d=link(c,code)
        if not c.execute("SELECT 1 FROM users WHERE id=? AND password=? AND active=1 AND role='Cajero'",(u["id"],candidate["password"])).fetchone():
            raise PermissionError("Vuelve a iniciar sesión.")
        c.execute("DELETE FROM sessions_local WHERE user_id=?",(u["id"],))
        c.execute("INSERT INTO sessions_local VALUES(?,?,?,?)",(digest(token),u["id"],d["shift"],time.time()+86400))
        session(c,code,digest(token))
    return token

def digest(token): return hashlib.sha256(token.encode()).hexdigest()

def enter(c,u):
    if u["aid"]: return
    aid=c.execute("INSERT INTO attendance(employee_id,started) VALUES(?,?)",(u["eid"],db.now())).lastrowid
    c.execute("INSERT INTO duty VALUES(?,?,?)",(aid,u["shift"],u["uid"]))
    db.audit(c,u["uid"],"Entrada",aid)

def leave(c,u):
    if c.execute("SELECT 1 FROM drafts WHERE shift=? AND owner=? AND kind='venta' AND state='Pendiente'",(u["shift"],u["uid"])).fetchone():
        raise ValueError("Tienes pedidos en pausa. Cóbralos o descártalos antes de salir.")
    if not u["aid"]: raise ValueError("No tienes una entrada abierta.")
    if not c.execute("UPDATE attendance SET ended=? WHERE id=? AND ended IS NULL AND started<=?",(db.now(),u["aid"],db.now())).rowcount:
        raise ValueError("Revisa la hora del servidor con el administrador.")
    c.execute("DELETE FROM sessions_local WHERE user_id=?",(u["uid"],))
    db.audit(c,u["uid"],"Salida",u["aid"])

def staff_settings(admin_id,pwd,uid,name,enabled,new_pwd,details=None):
    with db.tx() as c:
        db.require_password(c,admin_id,pwd,roles=("Admin",))
        row=c.execute("SELECT * FROM users WHERE id=? AND role='Cajero'",(uid,)).fetchone()
        if not row: raise ValueError("Selecciona una cuenta de vendedor.")
        if not enabled and c.execute("SELECT 1 FROM attendance WHERE employee_id=? AND ended IS NULL",(row["employee_id"],)).fetchone():
            raise ValueError("Registra primero la salida pendiente.")
        c.execute("UPDATE employees SET name=?,active=? WHERE id=?",(db.required(name),int(enabled),row["employee_id"]))
        c.execute("UPDATE users SET active=? WHERE id=?",(int(enabled),uid))
        if details:
            contact,timing,salary=details
            c.execute("UPDATE employees SET contact=?,shift=?,salary=? WHERE id=?",(contact,timing,db.cents(db.nonnegative(salary.replace(",","."))),row["employee_id"]))
        if new_pwd:
            c.execute("UPDATE users SET password=? WHERE id=?",(db.hash_password(new_pwd),uid))
            c.execute("DELETE FROM login_attempts WHERE username=?",(row['username'],))
        c.execute("DELETE FROM sessions_local WHERE user_id=?",(uid,))
        db.audit(c,admin_id,"Actualizar vendedor",uid)

def correct(admin_id,pwd,aid,started,ended,reason,old):
    with db.tx() as c:
        db.require_password(c,admin_id,pwd,roles=("Admin",))
        r=c.execute("""SELECT a.*,s.opened,s.closed,l.deadline,d.user_id FROM attendance a
                       JOIN duty d ON d.attendance_id=a.id JOIN shifts s ON s.id=d.shift
                       JOIN day_links l ON l.shift=s.id WHERE a.id=?""",(aid,)).fetchone()
        if not r or (r["started"],r["ended"])!=old: raise ValueError("El registro cambió. Actualiza el panel.")
        a,b=(datetime.fromisoformat(x).isoformat(timespec="seconds") for x in (started,ended))
        if not r["opened"]<=a<=b<=min(db.now(),r["closed"] or db.now(),r["deadline"]):
            raise ValueError("Comprueba la entrada y salida. Deben estar dentro de la jornada, en orden y sin horas futuras.")
        if c.execute("SELECT 1 FROM attendance WHERE employee_id=? AND id!=? AND started<? AND (ended IS NULL OR ended>?)",(r["employee_id"],aid,b,a)).fetchone():
            raise ValueError("Este horario se cruza con otra entrada.")
        if c.execute("""SELECT 1 FROM sales s JOIN sales_duty d ON d.sale_id=s.id
                      WHERE d.attendance_id=? AND (s.date<? OR s.date>?)""",(aid,a,b)).fetchone():
            raise ValueError("Hay ventas fuera del horario indicado. Revisa ambas horas.")
        c.execute("UPDATE attendance SET started=?,ended=? WHERE id=?",(a,b,aid))
        if r['ended'] is None: c.execute("DELETE FROM sessions_local WHERE user_id=?",(r["user_id"],))
        db.audit(c,admin_id,"Corrección de asistencia",f"{aid} · {old} → {a} / {b} · {db.required(reason)}")

def detail(start,end,employee=None):
    # Horas y ventas se calculan por separado para evitar multiplicar montos por las marcas.
    people=db.rows("""SELECT u.id, e.name, u.username FROM users u JOIN employees e ON e.id=u.employee_id
                   WHERE u.role='Cajero' ORDER BY e.name COLLATE NOCASE""")
    if employee is not None: people=[r for r in people if r["id"]==employee]
    marks=db.rows("""SELECT d.user_id,a.id,a.started,a.ended,l.deadline FROM attendance a JOIN duty d ON d.attendance_id=a.id
        JOIN day_links l ON l.shift=d.shift WHERE a.started<? AND COALESCE(a.ended,l.deadline)>=? ORDER BY a.started DESC""",(end,start))
    sales=db.rows("""SELECT user_id,COUNT(*) n,SUM(total) money FROM sales WHERE status='OK' AND date>=? AND date<? GROUP BY user_id""",(start,end))
    byid={r["user_id"]:r for r in sales}
    rows=[]; history=[]
    for p in people:
        done=live=0; state="Sin turno"
        for r in marks:
            if p["id"]!=r["user_id"]: continue
            finish=r["ended"] or min(db.now(),r["deadline"])
            sec=max(0,int((datetime.fromisoformat(min(finish,end))-datetime.fromisoformat(max(start,r["started"]))).total_seconds()))
            if r["ended"]: done+=sec
            else:
                state="Revisar salida" if db.now()>=r["deadline"] else "En turno"
                live+=sec
            history.append({"Empleado":p["name"],"Usuario":p["username"],"Entrada":r["started"].replace("T"," "),"Salida":r["ended"].replace("T"," ") if r["ended"] else "Pendiente","Duración en el período":duration(sec)})
        v=byid.get(p["id"],{})
        rows.append({"Empleado":p["name"],"Usuario":p["username"],"Estado":state,"Horas cerradas":duration(done),"En curso / revisar":duration(live),"Ventas":v.get("n",0),"Ingresos":v.get("money",0)/100})
    return rows,history

def duration(sec):
    return f"{sec//3600:02d}:{sec//60%60:02d}:{sec%60:02d}"
