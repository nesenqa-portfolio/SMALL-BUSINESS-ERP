"""Persistencia y operaciones atómicas. Unidades base: g, ml y unidad."""
import sqlite3, os, hashlib, secrets, hmac, math, time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_UP

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("ERP_DB", ROOT / "data" / "erp.db"))
UNITS = {"g": ("g",1), "kg": ("g",1000), "ml": ("ml",1), "L": ("ml",1000), "u": ("u",1)}
def normalize_unit(unit):
    aliases={"unidad":"u","unidades":"u","uds":"u","ud":"u","u.":"u","litro":"L","litros":"L","l":"L","mililitro":"ml","mililitros":"ml","gramo":"g","gramos":"g","kilogramo":"kg","kilogramos":"kg"}
    code=aliases.get(str(unit).strip().lower(),str(unit).strip())
    if code not in UNITS: raise ValueError("Unidad inválida. Usa L, ml, kg, g o unidades.")
    return code

def container_values(count, content, unit, price, minimum_count=0):
    """Convierte envases cerrados a cantidad/número de unidades y costo neto."""
    base,f=UNITS[normalize_unit(unit)]
    if base=="u": raise ValueError("El contenido del contenedor debe ser volumen o peso.")
    count=nonnegative(count)
    if count!=int(count): raise ValueError("El número de contenedores debe ser entero.")
    size=positive(content)*f
    cost=nonnegative(price)/size
    q=count*size
    minimum=nonnegative(minimum_count)*size
    if not all(math.isfinite(x) for x in (size,cost,q,minimum)): raise ValueError("Cantidad o costo fuera de rango.")
    return base,q,cost,minimum,size

PAY = ("Efectivo","Billetera digital","Pago QR","Tarjeta","Transferencia","Otro")
CASH_TRANSFER = "Efectivo + Transferencia"
PAY_OPTIONS = (*PAY,CASH_TRANSFER)
def payment_parts(method,total,payments=None):
    """Montos en céntimos; una combinación siempre suma exactamente el total."""
    if method not in PAY_OPTIONS and method!="Mixto": raise ValueError("Medio de pago inválido.")
    if method in PAY:
        if payments is None: return {method:total}
        if payments!={method:total}: raise ValueError("El medio de pago no coincide con el importe.")
    if not payments or any(k not in PAY or type(v) is not int or v<0 for k,v in payments.items()) or sum(payments.values())!=total:
        raise ValueError("Los pagos deben sumar el total exacto.")
    if method==CASH_TRANSFER and (set(payments)!={"Efectivo","Transferencia"} or any(v<=0 for v in payments.values())):
        raise ValueError("Indica una parte en efectivo y otra por transferencia.")
    return payments
def purchase_line_total(x):
    pack=x.get("container")
    return cents(pack["count"]*pack["price"] if pack else x["qty"]*x["price"])
def record_purchase_payment(c,p,total,method,user,payments,drawer=None):
    parts=payment_parts(method,total,payments)
    pay_id=c.execute("INSERT INTO purchase_payments(purchase_id,date,amount,method,user_id) VALUES(?,?,?,?,?)",(p,now(),total,method,user)).lastrowid
    c.executemany("INSERT INTO purchase_payment_parts(payment_id,method,amount) VALUES(?,?,?)",[(pay_id,k,v) for k,v in parts.items()])
    if drawer is not None:
        if not c.execute("SELECT 1 FROM shifts WHERE id=? AND user_id=? AND closed IS NULL",(drawer,user)).fetchone():
            raise ValueError("Revisa la jornada antes de retirar efectivo.")
        cash=parts.get("Efectivo",0)
        if cash<=0: raise ValueError("Solo el efectivo puede salir de caja.")
        c.execute("INSERT INTO purchase_drawer VALUES(?,?,?)",(pay_id,drawer,cash))
def local_now(): return datetime.now(ZoneInfo(os.environ.get("ERP_TIMEZONE", "UTC"))).replace(tzinfo=None)
def now(): return local_now().isoformat(timespec="seconds")
def today(): return local_now().date()
def cents(n):
    n=float(n)
    if not math.isfinite(n): raise ValueError("Introduce un número válido.")
    return int((Decimal(str(n))*100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
def positive(n):
    n=float(n)
    if not math.isfinite(n) or n<=0: raise ValueError("La cantidad debe ser positiva.")
    return n
def nonnegative(n):
    n=float(n)
    if not math.isfinite(n) or n<0: raise ValueError("El valor no puede ser negativo.")
    return n
def required(s):
    s=str(s).strip()
    if not s: raise ValueError("Completa los campos obligatorios.")
    return s
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c=sqlite3.connect(DB, timeout=15)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=15000")
    return c
@contextmanager
def tx():
    c=connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except: c.rollback(); raise
    finally: c.close()
def rows(sql, args=()):
    c=connect()
    try: return [dict(r) for r in c.execute(sql,args)]
    finally: c.close()
def one(sql,args=()):
    r=rows(sql,args)
    return r[0] if r else None
def init():
    c=connect()
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, name TEXT NOT NULL, contact TEXT, role TEXT, salary INTEGER DEFAULT 0, shift TEXT, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE, password TEXT NOT NULL, role TEXT CHECK(role IN ('Admin','Encargado','Cajero')), employee_id INTEGER REFERENCES employees(id), active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS ingredients(id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, category TEXT, unit TEXT NOT NULL, stock REAL NOT NULL CHECK(stock>=-0.000001), avg_cost REAL NOT NULL CHECK(avg_cost>=0), min_stock REAL DEFAULT 0, image BLOB, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, category TEXT, description TEXT, image BLOB, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS variants(id INTEGER PRIMARY KEY, product_id INTEGER REFERENCES products(id), size TEXT, flavor TEXT, price INTEGER NOT NULL CHECK(price>=0), active INTEGER DEFAULT 1, UNIQUE(product_id,size,flavor));
        CREATE TABLE IF NOT EXISTS recipes(variant_id INTEGER REFERENCES variants(id), ingredient_id INTEGER REFERENCES ingredients(id), qty REAL CHECK(qty>0), PRIMARY KEY(variant_id,ingredient_id));
        CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, contact TEXT, notes TEXT);
        CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, supplier_id INTEGER REFERENCES suppliers(id), invoice TEXT, total INTEGER, paid INTEGER, method TEXT, user_id INTEGER REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS purchase_payments(id INTEGER PRIMARY KEY, purchase_id INTEGER UNIQUE REFERENCES purchases(id), date TEXT, amount INTEGER, method TEXT, user_id INTEGER REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS purchase_items(id INTEGER PRIMARY KEY, purchase_id INTEGER REFERENCES purchases(id), ingredient_id INTEGER REFERENCES ingredients(id), qty REAL, unit_cost REAL, total INTEGER, expiry TEXT);
        CREATE TABLE IF NOT EXISTS shifts(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id), opened TEXT, opening INTEGER, closed TEXT, counted INTEGER, expected INTEGER, note TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS one_open_shift ON shifts(user_id) WHERE closed IS NULL;
        CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, user_id INTEGER REFERENCES users(id), shift_id INTEGER REFERENCES shifts(id), total INTEGER, cost INTEGER, method TEXT, status TEXT DEFAULT 'OK', token TEXT UNIQUE, void_date TEXT, void_reason TEXT);
        CREATE TABLE IF NOT EXISTS sale_items(id INTEGER PRIMARY KEY, sale_id INTEGER REFERENCES sales(id), variant_id INTEGER REFERENCES variants(id), label TEXT, qty INTEGER, unit_price INTEGER, cost INTEGER);
        CREATE TABLE IF NOT EXISTS consumption(id INTEGER PRIMARY KEY, sale_item_id INTEGER REFERENCES sale_items(id), ingredient_id INTEGER REFERENCES ingredients(id), qty REAL, unit_cost REAL);
        CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY, date TEXT, ingredient_id INTEGER REFERENCES ingredients(id), qty REAL, unit_cost REAL, kind TEXT, ref TEXT, user_id INTEGER REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, date TEXT, category TEXT, description TEXT, amount INTEGER, method TEXT, user_id INTEGER REFERENCES users(id), shift_id INTEGER REFERENCES shifts(id));
        CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY, employee_id INTEGER REFERENCES employees(id), started TEXT, ended TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS one_attendance ON attendance(employee_id) WHERE ended IS NULL;
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, date TEXT, user_id INTEGER REFERENCES users(id), action TEXT, details TEXT);
        """)
        c.commit()
        from business_erp.migrations import migrate
        if c.execute("SELECT 1 FROM users LIMIT 1").fetchone() and (not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone() or not c.execute("SELECT 1 FROM schema_migrations WHERE version=3").fetchone()):
            folder=DB.parent/"backups"; folder.mkdir(exist_ok=True)
            target=folder/f"{DB.stem}_before_v15_{datetime.now():%Y%m%d_%H%M%S}.db"
            dest=sqlite3.connect(target)
            try: c.backup(dest)
            finally: dest.close()
        if (c.execute("SELECT 1 FROM users LIMIT 1").fetchone() and
            c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone() and
            not c.execute("SELECT 1 FROM schema_migrations WHERE version=4").fetchone()):
            from business_erp import backups
            backups.snapshot("antes_v21")
        migrate(c)
        from business_erp.jornada import SCHEMA
        c.executescript(SCHEMA)
        from business_erp import control
        c.executescript("BEGIN IMMEDIATE;"+control.SCHEMA+"INSERT OR IGNORE INTO schema_migrations(version) VALUES(4); COMMIT;")
    finally: c.close()
def audit(c,user,action,details=""):
    c.execute("INSERT INTO audit(date,user_id,action,details) VALUES(?,?,?,?)",(now(),user,action,str(details)))
def hash_password(p):
    if len(p)<8: raise ValueError("Usa al menos 8 caracteres.")
    salt=secrets.token_hex(16)
    return salt+"$"+hashlib.pbkdf2_hmac("sha256",p.encode(),bytes.fromhex(salt),310000).hex()
def login(username,password):
    username=username.strip().lower(); timestamp=time.time()
    with tx() as c:
        attempt=c.execute("SELECT * FROM login_attempts WHERE username=?",(username,)).fetchone()
        if attempt and attempt["locked_until"]>timestamp: return None
        u=c.execute("SELECT * FROM users WHERE username=? AND active=1",(username,)).fetchone()
        valid=False
        if u:
            salt,expected=u["password"].split("$")
            actual=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),310000).hex()
            valid=hmac.compare_digest(expected,actual)
        if valid:
            c.execute("DELETE FROM login_attempts WHERE username=?",(username,))
            return {k:v for k,v in dict(u).items() if k!="password"}
        if u:
            fails=(attempt["failures"] if attempt and not attempt["locked_until"] else 0)+1
            c.execute("INSERT INTO login_attempts VALUES(?,?,?) ON CONFLICT(username) DO UPDATE SET failures=excluded.failures,locked_until=excluded.locked_until",(username,fails,timestamp+300 if fails>=5 else 0))
        return None
def require_password(c,user,password,roles=("Admin","Encargado")):
    """Reautentica la cuenta que realiza el cambio; no guarda la contraseña."""
    r=c.execute("SELECT password,role,active FROM users WHERE id=?",(user,)).fetchone()
    if not r or not r["active"] or r["role"] not in roles:
        raise ValueError("No tienes permiso para modificar este registro.")
    if not password: raise ValueError("Introduce tu contraseña para confirmar.")
    salt,expected=r["password"].split("$")
    actual=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),310000).hex()
    if not hmac.compare_digest(expected,actual):
        raise ValueError("Contraseña incorrecta. No se guardaron cambios.")
def adjust_stock_authenticated(i,actual,expected,unit,reason,user,password):
    with tx() as c:
        require_password(c,user,password)
        r=ingredient(c,i)
        base,f=UNITS[unit]
        if base!=r["unit"]: raise ValueError("Unidad incompatible.")
        if abs(r["stock"]-expected)>1e-6: raise ValueError("El stock cambió. Actualiza el conteo e inténtalo de nuevo.")
        actual=nonnegative(actual)*f; q=actual-r["stock"]; reason=required(reason)
        if abs(q)>1e-9: stock_delta(c,i,q,r["avg_cost"],"Ajuste",reason,user)
        audit(c,user,"Ajuste manual",f"{r['name']}: {r['stock']:g} → {actual:g} {base}; {reason}")
def edit_ingredient_authenticated(i,name,category,minimum,unit,active,image,price,reason,user,password,kind=None):
    with tx() as c:
        require_password(c,user,password)
        r=ingredient(c,i)
        base,f=UNITS[unit]
        if base!=r["unit"]: raise ValueError("Unidad incompatible.")
        cost=r["avg_cost"] if price is None else nonnegative(price)/f
        if price is not None:
            reason=required(reason)
            audit(c,user,"Corrección costo",f"{r['name']}: {r['avg_cost']:.8f} → {cost:.8f} por {base}; {reason}")
        c.execute("UPDATE ingredients SET name=?,category=?,min_stock=?,active=?,image=?,avg_cost=?,kind=? WHERE id=?",(required(name),category,nonnegative(minimum)*f,int(active),image,cost,kind or r["kind"],i))
        audit(c,user,"Editar insumo",f"ID {i}; {r['name']} → {name}")
BUSINESS_DETAILS=("branch_name","legal_name","tax_id","phone","address","business_email","admin_name")
def save_business_details(c,details):
    # Los nuevos datos usan la tabla de configuración existente.
    pairs=[(k,str(details[k]).strip()) for k in BUSINESS_DETAILS if k in details]
    c.executemany("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",pairs)
def setup(name,currency,username,password,brand=None,details=None):
    with tx() as c:
        if c.execute("SELECT 1 FROM users").fetchone(): raise ValueError("El sistema ya está configurado.")
        c.executemany("INSERT INTO settings VALUES(?,?)",[("name",required(name)),("currency",required(currency))])
        account=c.execute("INSERT INTO users(username,password,role) VALUES(?,?,'Admin')",(required(username),hash_password(password))).lastrowid
        if details: save_business_details(c,details)
        if brand:
            from business_erp.operations import save_brand
            save_brand(c,*brand)
        audit(c,account,"Configuración inicial")
        return account
def add_ingredient(name,category,unit,quantity,price,minimum,image,user,kind="Materia prima",container=None):
    unit=normalize_unit(unit)
    if container:
        pack_name=required(container["name"])
        base,q,cost,minimum_base,pack_size=container_values(quantity,container["content"],unit,price,minimum)
    else:
        base,f=UNITS[unit]; q=nonnegative(quantity)*f; cost=nonnegative(price)/f
        minimum_base=nonnegative(minimum)*f; pack_name=pack_size=None
    with tx() as c:
        i=c.execute("INSERT INTO ingredients(name,category,unit,stock,avg_cost,min_stock,image,kind,pack_name,pack_size) VALUES(?,?,?,?,?,?,?,?,?,?)",(required(name),category,base,q,cost,minimum_base,image,kind,pack_name,pack_size)).lastrowid
        if q: movement(c,i,q,cost,"Inicial","Alta",user)
        audit(c,user,"Alta insumo",name)
        return i
def movement(c,i,q,cost,kind,ref,user):
    c.execute("INSERT INTO movements(date,ingredient_id,qty,unit_cost,kind,ref,user_id) VALUES(?,?,?,?,?,?,?)",(now(),i,q,cost,kind,str(ref),user))
def ingredient(c,i):
    r=c.execute("SELECT * FROM ingredients WHERE id=?",(i,)).fetchone()
    if not r: raise ValueError("Insumo inexistente.")
    return r
def stock_delta(c,i,q,cost,kind,ref,user,incoming=False):
    r=ingredient(c,i); new=r["stock"]+q
    if new < -1e-6: raise ValueError(f"Stock insuficiente: {r['name']}. Disponible: {r['stock']:g} {r['unit']}.")
    avg=(r["stock"]*r["avg_cost"]+q*cost)/new if incoming and new>0 else r["avg_cost"]
    c.execute("UPDATE ingredients SET stock=?,avg_cost=? WHERE id=?",(max(0,new),avg,i))
    movement(c,i,q,cost,kind,ref,user)
def adjust(i,actual,reason,user):
    with tx() as c:
        r=ingredient(c,i); q=nonnegative(actual)-r["stock"]
        if abs(q)>1e-9: stock_delta(c,i,q,r["avg_cost"],"Ajuste",required(reason),user)
        audit(c,user,"Conciliación",f"{r['name']}: {q:g} {r['unit']} / {reason}")
def previous_invoice(c,supplier,invoice):
    if supplier is None or not (invoice or "").strip(): return None
    row=c.execute("""SELECT id FROM purchase_state WHERE supplier_id=? AND LOWER(TRIM(invoice))=LOWER(TRIM(?))
                    AND status!='Anulada' ORDER BY id DESC LIMIT 1""",(supplier,invoice)).fetchone()
    return row[0] if row else None

def purchase(supplier,invoice,lines,paid,method,user,attachment=None,payments=None,drawer=None,draft=None,token=None,reviewed_duplicate=None):
    if not lines: raise ValueError("Compra vacía.")
    if method not in PAY_OPTIONS: raise ValueError("Medio inválido.")
    with tx() as c:
        from business_erp import control
        control.jornada.admin(c,user)
        if token is not None:
            existing=c.execute("SELECT p.id FROM purchase_tokens t JOIN purchases p ON p.id=t.purchase_id WHERE token=? AND p.user_id=?",(control.valid_id(token),user)).fetchone()
            if existing:return existing[0]
        if token is not None and previous_invoice(c,supplier,invoice)!=reviewed_duplicate:
            raise ValueError("Ya existe una compra vigente con ese comprobante. Revisa el historial del proveedor.")
        if draft is not None: control.require_draft(c,draft,user,"compra",None)
        prepared=[]
        for x in lines:
            r=ingredient(c,x["id"]); pack=x.get("container")
            if not r["active"]: raise ValueError("Hay un insumo archivado en la compra. Retíralo antes de continuar.")
            if pack:
                unit,q,cost,_,size=container_values(positive(pack["count"]),pack["content"],pack["unit"],pack["price"])
                meta=(required(pack["name"]),size,int(pack["count"]),nonnegative(pack["price"]))
                line=cents(pack["count"]*pack["price"])
            else:
                unit,f=UNITS[normalize_unit(x["unit"])]
                q=positive(x["qty"])*f; cost=nonnegative(x["price"])/f
                meta=(None,None,None,None); line=cents(q*cost)
            if unit!=r["unit"]: raise ValueError("Unidad incompatible.")
            prepared.append((r["id"],q,cost,line,x.get("expiry"),*meta))
        total=sum(x[3] for x in prepared)
        p=c.execute("INSERT INTO purchases(date,supplier_id,invoice,total,paid,method,user_id) VALUES(?,?,?,?,?,?,?)",(now(),supplier,invoice,total,int(paid),method,user)).lastrowid
        if paid: record_purchase_payment(c,p,total,method,user,payments,drawer)
        elif payments is not None or drawer is not None: raise ValueError("Una compra pendiente no puede incluir pagos.")
        for i,q,cost,line,expiry,*meta in prepared:
            c.execute("INSERT OR IGNORE INTO cost_before_purchase SELECT ?,id,avg_cost FROM ingredients WHERE id=?",(p,i))
            stock_delta(c,i,q,cost,"Compra",p,user,True)
            c.execute("INSERT INTO purchase_items(purchase_id,ingredient_id,qty,unit_cost,total,expiry,pack_name,pack_size,pack_count,pack_price) VALUES(?,?,?,?,?,?,?,?,?,?)",(p,i,q,cost,line,expiry,*meta))
        if attachment: c.execute("INSERT INTO purchase_attachments VALUES(?,?,?,?)",(p,*attachment))
        if token is not None: c.execute("INSERT INTO purchase_tokens VALUES(?,?)",(token,p))
        control.finish(c,draft,user,"compra",None,"Confirmado",p)
        audit(c,user,"Compra",p); return p
def pay_purchase(p,method,user,payments=None,drawer=None,reviewed=None):
    if method not in PAY_OPTIONS: raise ValueError("Medio inválido.")
    with tx() as c:
        r=c.execute("SELECT * FROM purchase_state WHERE id=?",(p,)).fetchone()
        if not r or r["paid"] or r["status"]=="Anulada": raise ValueError("Compra inexistente o ya pagada.")
        if reviewed is not None and reviewed!=r["net"]: raise ValueError("Cambió el saldo. Revisa la compra.")
        record_purchase_payment(c,p,r["net"],method,user,payments,drawer)
        c.execute("UPDATE purchases SET paid=1,method=? WHERE id=?",(method,p))
        audit(c,user,"Pago de compra",p)
def record_expense(category,description,amount,method,user,shift=None,payments=None):
    total=cents(positive(amount))
    parts=payment_parts(method,total,payments)
    with tx() as c:
        if shift is not None:
            if not c.execute("SELECT 1 FROM shifts WHERE id=? AND user_id=? AND closed IS NULL",(shift,user)).fetchone():
                raise ValueError("La caja ya está cerrada.")
            if parts.get("Efectivo",0)<=0: raise ValueError("Solo la parte en efectivo puede salir del cajón.")
        e=c.execute("INSERT INTO expenses(date,category,description,amount,method,user_id,shift_id) VALUES(?,?,?,?,?,?,?)",(now(),category,required(description),total,method,user,shift)).lastrowid
        c.executemany("INSERT INTO expense_payment_parts(expense_id,method,amount) VALUES(?,?,?)",[(e,k,v) for k,v in parts.items()])
        audit(c,user,"Gasto",e)
        return e
def save_variant(c,p,size,flavor,price,recipe):
    if not recipe: raise ValueError("La receta debe contener insumos.")
    for i,q in recipe.items():
        positive(q)
        if not ingredient(c,i)["active"]: raise ValueError("Hay un insumo archivado.")
    c.execute("INSERT INTO variants(product_id,size,flavor,price) VALUES(?,?,?,?) ON CONFLICT(product_id,size,flavor) DO UPDATE SET price=excluded.price,active=1",(p,required(size),required(flavor),cents(nonnegative(price))))
    v=c.execute("SELECT id FROM variants WHERE product_id=? AND size=? AND flavor=?",(p,size.strip(),flavor.strip())).fetchone()[0]
    c.execute("DELETE FROM recipes WHERE variant_id=?",(v,))
    c.executemany("INSERT INTO recipes VALUES(?,?,?)",[(v,i,q) for i,q in recipe.items()])
    return v
def create_product(name,category,description,image,variants,user):
    if not variants: raise ValueError("Agrega al menos una variante.")
    with tx() as c:
        p=c.execute("INSERT INTO products(name,category,description,image) VALUES(?,?,?,?)",(required(name),required(category),description,image)).lastrowid
        for size,flavor,price,recipe in variants: save_variant(c,p,size,flavor,price,recipe)
        audit(c,user,"Alta producto",name); return p
def open_shift(user,opening,host="",network=""):
    from business_erp import jornada
    with tx() as c:
        jornada.admin(c,user)
        if c.execute("SELECT 1 FROM shifts WHERE closed IS NULL").fetchone():
            raise ValueError("Ya hay una jornada abierta. Vuelve a Inicio.")
        opened=now()
        sid=c.execute("INSERT INTO shifts(user_id,opened,opening) VALUES(?,?,?)",(user,opened,cents(nonnegative(opening)))).lastrowid
        jornada.share(c,sid,opened,host,network)
        audit(c,user,"Apertura de jornada",sid)
        return sid
def available(v):
    r=one("""SELECT MIN(CASE WHEN i.active=0 THEN 0 ELSE i.stock/r.qty END) AS stock FROM recipes r JOIN ingredients i ON i.id=r.ingredient_id WHERE r.variant_id=?""",(v,))
    return max(0,math.floor((r["stock"] or 0)+1e-9))
def sale(cart,method,user,token,discount=0,payments=None,customer=None,pending=False,quoted_total=None,mobile=None,draft=None,expected_shift=None):
    if not cart or (method not in PAY_OPTIONS and method!="Mixto"): raise ValueError("Carrito o medio inválido.")
    with tx() as c:
        from business_erp import jornada
        if mobile:
            code,key,fp,aid=mobile
            seller=jornada.session(c,code,key)
            if seller["uid"]!=user or seller["aid"]!=aid or not seller["aid"]: raise PermissionError("Registra tu entrada antes de vender.")
        else: jornada.admin(c,user)
        duplicate=c.execute("SELECT id,user_id,status FROM sales WHERE token=?",(token,)).fetchone()
        if duplicate:
            if duplicate["user_id"]!=user: raise ValueError("Operación inválida.")
            if mobile and not c.execute("SELECT 1 FROM sales_duty WHERE sale_id=? AND fingerprint=? AND attendance_id=?",(duplicate["id"],fp,seller["aid"])).fetchone():
                raise ValueError("Este identificador corresponde a otra venta. Consulta al administrador.")
            if duplicate["status"]!="OK": raise ValueError("El cobro ya fue anulado. Verifica con el administrador.")
            return duplicate["id"]
        shift=c.execute("SELECT s.id FROM shifts s JOIN day_links l ON l.shift=s.id WHERE s.closed IS NULL AND l.deadline>?",(now(),)).fetchone()
        if not shift: raise ValueError("La jornada está cerrada o vencida. Revisa el panel de Inicio.")
        if expected_shift is not None and shift[0]!=expected_shift: raise ValueError("Se cambió la jornada. Vuelve a armar el pedido.")
        from business_erp import control
        if draft is not None: control.require_draft(c,draft,user,"venta",shift[0])
        lines=[]; needs={}; total=cost=0
        for v,qty in cart.items():
            if int(qty)!=qty or qty<=0: raise ValueError("Cantidad inválida.")
            r=c.execute("SELECT v.*,p.name FROM variants v JOIN products p ON p.id=v.product_id WHERE v.id=? AND v.active=1 AND p.active=1",(v,)).fetchone()
            if not r: raise ValueError("Producto no disponible.")
            rec=c.execute("SELECT r.*,i.avg_cost,i.active FROM recipes r JOIN ingredients i ON i.id=r.ingredient_id WHERE variant_id=?",(v,)).fetchall()
            if not rec or any(not x["active"] for x in rec): raise ValueError("Receta no disponible.")
            linecost=cents(sum(x["qty"]*qty*x["avg_cost"] for x in rec))
            for x in rec: needs[x["ingredient_id"]]=needs.get(x["ingredient_id"],0)+x["qty"]*qty
            total+=r["price"]*qty; cost+=linecost; lines.append((r,qty,rec,linecost))
        for i,q in needs.items():
            r=ingredient(c,i)
            if q>r["stock"]+1e-6 and mobile: raise ValueError("Cantidad no disponible. Reduce el pedido o consulta al administrador.")
            if q>r["stock"]+1e-6: raise ValueError(f"Stock insuficiente: {r['name']}.")
        subtotal=total
        if quoted_total is not None and quoted_total!=subtotal: raise ValueError("Cambió el precio del carrito; revisa el total.")
        discount=cents(nonnegative(discount))
        if discount>subtotal: raise ValueError("El descuento supera el subtotal.")
        total=subtotal-discount
        payments=payment_parts(method,total,payments)
        method=next(iter(payments)) if len(payments)==1 else CASH_TRANSFER if set(payments)=={"Efectivo","Transferencia"} else "Mixto"
        if customer and not c.execute("SELECT 1 FROM customers WHERE id=? AND active=1",(customer,)).fetchone(): raise ValueError("Cliente no disponible.")
        s=c.execute("INSERT INTO sales(date,user_id,shift_id,total,cost,method,token,discount,customer_id,order_status) VALUES(?,?,?,?,?,?,?,?,?,?)",(now(),user,shift[0],total,cost,method,token,discount,customer,"Pendiente" if pending else "Entregado")).lastrowid
        c.executemany("INSERT INTO sale_payments(sale_id,method,amount) VALUES(?,?,?)",[(s,k,v) for k,v in payments.items()])
        if customer: c.execute("INSERT INTO customer_points(customer_id,sale_id,points) VALUES(?,?,?)",(customer,s,total//100))
        allocated=0; running=0
        for idx,(r,qty,rec,lc) in enumerate(lines):
            running+=r["price"]*qty
            target=discount*running//subtotal if subtotal else 0
            ld=target-allocated; allocated=target
            label=f"{r['name']} · {r['size']} · {r['flavor']}"
            item=c.execute("INSERT INTO sale_items(sale_id,variant_id,label,qty,unit_price,cost,discount) VALUES(?,?,?,?,?,?,?)",(s,r["id"],label,qty,r["price"],lc,ld)).lastrowid
            for x in rec:
                i=x["ingredient_id"]; q=x["qty"]*qty
                stock_delta(c,i,-q,x["avg_cost"],"Venta",s,user)
                c.execute("INSERT INTO consumption(sale_item_id,ingredient_id,qty,unit_cost) VALUES(?,?,?,?)",(item,i,q,x["avg_cost"]))
        if mobile: c.execute("INSERT INTO sales_duty VALUES(?,?,?)",(s,seller["aid"],fp))
        control.finish(c,draft,user,"venta",shift[0],"Confirmado",s)
        audit(c,user,"Venta",s); return s
def void_sale(s,reason,restore,user,password=None):
    from business_erp import control
    with tx() as c:
        require_password(c,user,password,roles=("Admin",))
        reason=control.note(reason)
        r=c.execute("SELECT s.*,sh.closed FROM sales s JOIN shifts sh ON sh.id=s.shift_id WHERE s.id=?",(s,)).fetchone()
        if not r or r["status"]!="OK": raise ValueError("Venta no vigente.")
        if r["closed"]: raise ValueError("No se puede anular una venta de caja cerrada.")
        if restore:
            for x in c.execute("SELECT co.* FROM consumption co JOIN sale_items si ON si.id=co.sale_item_id WHERE si.sale_id=?",(s,)).fetchall():
                stock_delta(c,x["ingredient_id"],x["qty"],x["unit_cost"],"Anulación",s,user,True)
        else:
            # Mantener costo como merma operativa; no devolver insumos ya preparados.
            c.execute("INSERT INTO expenses(date,category,description,amount,method,user_id) VALUES(?,?,?,?,?,?)",(now(),"Merma por anulación",f"Venta {s}",r["cost"],"Sin salida de caja",user))
        c.execute("UPDATE sales SET status='ANULADA',void_date=?,void_reason=? WHERE id=?",(now(),required(reason),s))
        control.resolve(c,s,user,"Aprobada",reason)
        audit(c,user,"Anulación",f"{s}: {reason}; repuesto={restore}")
def drawer_parts(c,shift):
    r=c.execute("SELECT opening FROM shifts WHERE id=?",(shift,)).fetchone()
    sales=c.execute("SELECT COALESCE(SUM(p.amount),0) FROM sale_payments p JOIN sales s ON s.id=p.sale_id WHERE s.shift_id=? AND s.status='OK' AND p.method='Efectivo'",(shift,)).fetchone()[0]
    expenses=c.execute("SELECT COALESCE(SUM(COALESCE((SELECT p.amount FROM expense_payment_parts p WHERE p.expense_id=e.id AND p.method='Efectivo'), CASE WHEN e.method='Efectivo' THEN e.amount ELSE 0 END)),0) FROM expenses e WHERE e.shift_id=?",(shift,)).fetchone()[0]
    purchases=c.execute("SELECT COALESCE(SUM(cash),0) FROM purchase_drawer WHERE shift=?",(shift,)).fetchone()[0]
    refunds=c.execute("""SELECT COALESCE(SUM(f.amount),0) FROM purchase_returns r JOIN purchase_refunds f
                ON f.return_id=r.id WHERE r.drawer=? AND f.method='Efectivo'""",(shift,)).fetchone()[0]
    return r[0],sales,expenses,purchases-refunds
def expected(c,shift):
    opening,sales,expenses,purchases=drawer_parts(c,shift)
    return opening+sales-expenses-purchases
def close_shift(user,counted,note,sid=None,reviewed=None):
    with tx() as c:
        r=c.execute("SELECT id FROM shifts WHERE user_id=? AND closed IS NULL",(user,)).fetchone()
        if not r or (sid is not None and sid!=r[0]): raise ValueError("Actualiza la jornada antes de cerrar.")
        if c.execute("SELECT 1 FROM duty d JOIN attendance a ON a.id=d.attendance_id WHERE d.shift=? AND a.ended IS NULL",(r[0],)).fetchone():
            raise ValueError("Faltan salidas. Revisa el equipo antes de cerrar la jornada.")
        from business_erp import control
        control.check_close(c,r[0])
        c.execute("DELETE FROM sessions_local WHERE shift=?",(r[0],))
        e=expected(c,r[0])
        if reviewed is not None and e!=reviewed: raise ValueError("El efectivo esperado cambió. Actualiza el panel y revisa el importe.")
        c.execute("UPDATE shifts SET closed=?,counted=?,expected=?,note=? WHERE id=?",(now(),cents(nonnegative(counted)),e,note,r[0]))
        audit(c,user,"Cierre caja",r[0]); return e
def backup(path):
    c=connect(); dest=sqlite3.connect(path)
    try: c.backup(dest)
    finally: dest.close(); c.close()
