"""Servicios de personal, producción, configuración y compras."""
import re, time, math
from datetime import datetime
import db
FONTS={"Sans serif":"Arial, sans-serif","Serif":"Georgia, serif","Moderna":"Verdana, sans-serif","Monoespaciada":"Consolas, monospace"}
def branding():
    return db.one("SELECT * FROM branding WHERE id=1")
def validate_brand(font,bg,accent):
    if font not in FONTS or not all(re.fullmatch(r"#[0-9a-fA-F]{6}",x or "") for x in (bg,accent)): raise ValueError("Personalización no válida.")
def save_brand(c,font,bg,accent,logo=None,remove=False):
    validate_brand(font,bg,accent)
    if logo is not None or remove:
        c.execute("UPDATE branding SET font=?,background=?,accent=?,logo=? WHERE id=1",(font,bg,accent,logo))
    else: c.execute("UPDATE branding SET font=?,background=?,accent=? WHERE id=1",(font,bg,accent))
def seller(email,password,admin,password_admin=None,name=""):
    email=email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise ValueError("Escribe un correo válido.")
    hashed=db.hash_password(password)
    with db.tx() as c:
        if not c.execute("SELECT 1 FROM users WHERE id=? AND role='Admin' AND active=1",(admin,)).fetchone(): raise ValueError("Solo un administrador puede generar vendedores.")
        if password_admin is not None: db.require_password(c,admin,password_admin,roles=("Admin",))
        if c.execute("SELECT 1 FROM users WHERE username=?",(email,)).fetchone(): raise ValueError("Ese correo ya existe.")
        e=c.execute("INSERT INTO employees(name,contact,role,shift) VALUES(?,?,?,?)",(name.strip() or email,email,"Vendedor","")).lastrowid
        u=c.execute("INSERT INTO users(username,password,role,employee_id) VALUES(?,?,'Cajero',?)",(email,hashed,e)).lastrowid
        db.audit(c,admin,"Alta vendedor",email)
        return u
def purchase_reference(i,supplier):
    r=db.one("""SELECT pi.unit_cost,p.date FROM remaining_lines pi JOIN purchases p ON p.id=pi.purchase_id
             WHERE pi.remaining>0.000001 AND pi.ingredient_id=? AND p.supplier_id=? ORDER BY p.id DESC,pi.id DESC LIMIT 1""",(i,supplier))
    if r: return r["unit_cost"],"Último precio de este proveedor"
    return db.one("SELECT avg_cost FROM ingredients WHERE id=?",(i,))["avg_cost"],"Costo registrado en inventario"
def save_production_recipe(output,qty,inputs,user,password):
    with db.tx() as c:
        db.require_password(c,user,password)
        db.positive(qty)
        if not inputs or output in inputs: raise ValueError("Selecciona insumos distintos al producto elaborado.")
        db.ingredient(c,output)
        for i,q in inputs.items(): db.ingredient(c,i); db.positive(q)
        c.execute("DELETE FROM production_recipes WHERE output_id=?",(output,))
        c.executemany("INSERT INTO production_recipes VALUES(?,?,?)",[(output,i,q) for i,q in inputs.items()])
        c.execute("INSERT INTO production_recipe_yields VALUES(?,?) ON CONFLICT(output_id) DO UPDATE SET qty=excluded.qty",(output,qty))
        db.audit(c,user,"Receta de producción",output)
def produce(output,qty,inputs,expiry,note,user):
    qty=db.positive(qty)
    if not inputs or output in inputs: raise ValueError("Insumos de producción inválidos.")
    with db.tx() as c:
        out=db.ingredient(c,output)
        if not out["active"]: raise ValueError("Producto intermedio inactivo.")
        lines=[]
        for i,q in inputs.items():
            r=db.ingredient(c,i); q=db.positive(q)
            if not r["active"] or q>r["stock"]+1e-6: raise ValueError(f"Stock insuficiente: {r['name']}")
            lines.append((i,q,r["avg_cost"]))
        total=sum(q*cost for _,q,cost in lines)
        batch=c.execute("INSERT INTO production_batches(date,output_id,qty,cost,expiry,user_id,note) VALUES(?,?,?,?,?,?,?)",(db.now(),output,qty,db.cents(total),expiry,user,note)).lastrowid
        for i,q,cost in lines:
            db.stock_delta(c,i,-q,cost,"Producción",batch,user)
            c.execute("INSERT INTO production_inputs VALUES(?,?,?,?)",(batch,i,q,cost))
        db.stock_delta(c,output,qty,total/qty,"Producción",batch,user,True)
        db.audit(c,user,"Producción",batch)
        return batch
def forecast(days=30,lead=3):
    return db.rows("""SELECT i.id,i.name,i.stock,i.unit,i.min_stock,
        COALESCE(SUM(CASE WHEN m.date>=date(?,?) AND m.kind IN ('Venta','Producción') AND m.qty<0 THEN -m.qty ELSE 0 END),0)/? AS uso_diario
        FROM ingredients i LEFT JOIN movements m ON i.id=m.ingredient_id AND m.date>=date(?,?)
        WHERE i.active=1 GROUP BY i.id ORDER BY i.name""",(str(db.today()),f"-{days-1} days",days,str(db.today()),f"-{days-1} days"))
