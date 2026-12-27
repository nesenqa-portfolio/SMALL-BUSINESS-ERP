"""Pausas y correcciones. Una operación confirmada conserva su comprobante original."""
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP
import json, math, uuid, re
import db
from business_erp import jornada

SCHEMA="""
CREATE TABLE IF NOT EXISTS drafts(
 id TEXT PRIMARY KEY,owner INTEGER NOT NULL REFERENCES users(id),kind TEXT NOT NULL CHECK(kind IN ('venta','compra')),
 shift INTEGER REFERENCES shifts(id),saved TEXT NOT NULL,label TEXT NOT NULL,payload TEXT NOT NULL,
 filename TEXT,mime TEXT,attachment BLOB,state TEXT NOT NULL DEFAULT 'Pendiente',result_id INTEGER);
CREATE INDEX IF NOT EXISTS draft_owner ON drafts(owner,kind,shift,state);
CREATE TABLE IF NOT EXISTS sale_requests(
 sale INTEGER PRIMARY KEY REFERENCES sales(id),requested TEXT NOT NULL,reason TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'Pendiente',resolved TEXT,admin INTEGER REFERENCES users(id),response TEXT);
CREATE TABLE IF NOT EXISTS cost_before_purchase(
 purchase_id INTEGER NOT NULL REFERENCES purchases(id),ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
 cost REAL NOT NULL,PRIMARY KEY(purchase_id,ingredient_id));
CREATE TABLE IF NOT EXISTS purchase_tokens(
 token TEXT PRIMARY KEY,purchase_id INTEGER UNIQUE NOT NULL REFERENCES purchases(id));
CREATE TABLE IF NOT EXISTS purchase_returns(
 id INTEGER PRIMARY KEY,purchase_id INTEGER NOT NULL REFERENCES purchases(id),
 date TEXT NOT NULL,user_id INTEGER NOT NULL REFERENCES users(id),kind TEXT NOT NULL,
 reason TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>=0),variance INTEGER NOT NULL,
 drawer INTEGER REFERENCES shifts(id),draft_id TEXT REFERENCES drafts(id));
CREATE INDEX IF NOT EXISTS return_purchase ON purchase_returns(purchase_id);
CREATE INDEX IF NOT EXISTS return_date ON purchase_returns(date);
CREATE TABLE IF NOT EXISTS return_lines(
 return_id INTEGER NOT NULL REFERENCES purchase_returns(id),item INTEGER NOT NULL REFERENCES purchase_items(id),
 qty REAL NOT NULL CHECK(qty>0),amount INTEGER NOT NULL CHECK(amount>=0),PRIMARY KEY(return_id,item));
CREATE INDEX IF NOT EXISTS return_item ON return_lines(item);
CREATE TABLE IF NOT EXISTS purchase_refunds(
 return_id INTEGER NOT NULL REFERENCES purchase_returns(id),method TEXT NOT NULL,
 amount INTEGER NOT NULL CHECK(amount>0),PRIMARY KEY(return_id,method));
CREATE VIEW IF NOT EXISTS remaining_lines AS
 SELECT pi.*,max(0,pi.qty-COALESCE((SELECT sum(x.qty) FROM return_lines x WHERE x.item=pi.id),0)) AS remaining,
 pi.total-COALESCE((SELECT sum(x.amount) FROM return_lines x WHERE x.item=pi.id),0) AS balance
 FROM purchase_items pi;
CREATE VIEW IF NOT EXISTS purchase_state AS
 SELECT p.*, p.total-COALESCE((SELECT sum(r.amount) FROM purchase_returns r WHERE r.purchase_id=p.id),0) AS net,
 CASE WHEN NOT EXISTS (SELECT 1 FROM purchase_returns r WHERE r.purchase_id=p.id) THEN 'Vigente'
 WHEN EXISTS (SELECT 1 FROM remaining_lines l WHERE l.purchase_id=p.id AND l.remaining>0.000001) THEN 'Parcial'
 ELSE 'Anulada' END status FROM purchases p;
CREATE INDEX IF NOT EXISTS purchase_detail ON purchase_items(purchase_id);
CREATE VIEW IF NOT EXISTS supplier_flow AS
 SELECT pp.purchase_id,pp.date,p.method,p.amount,'Pago' AS action
 FROM purchase_payment_parts p JOIN purchase_payments pp ON pp.id=p.payment_id
 UNION ALL SELECT r.purchase_id,r.date,f.method,-f.amount,'Reintegro'
 FROM purchase_refunds f JOIN purchase_returns r ON r.id=f.return_id;
"""

def valid_id(key):
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{32}",key):
        raise ValueError("Identificador de borrador inválido.")
    return key

def note(value):
    if not isinstance(value,str) or not value.strip() or len(value.strip())>350:
        raise ValueError("Escribe un motivo de hasta 350 caracteres.")
    return value.strip()

def require_draft(c,key,owner,kind,shift):
    r=c.execute("SELECT * FROM drafts WHERE id=? AND owner=? AND kind=? AND shift IS ? AND state='Pendiente'",
                (valid_id(key),owner,kind,shift)).fetchone()
    if not r: raise ValueError("Ese borrador ya se procesó o cambió. Actualiza antes de continuar.")
    return r

def finish(c,key,owner,kind,shift,status,result=None):
    if key is None: return
    require_draft(c,key,owner,kind,shift)
    c.execute("UPDATE drafts SET state=?,result_id=?,attachment=NULL,payload='{}' WHERE id=?",(status,result,key))

def _store(c,owner,kind,shift,label,data,key,old=None,doc=None):
    valid_id(key)
    body=json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False)
    if not isinstance(label,str) or len(label)>90: raise ValueError("Usa una referencia de hasta 90 caracteres.")
    existing=c.execute("SELECT * FROM drafts WHERE id=?",(key,)).fetchone()
    if existing:
        if existing["owner"]==owner and existing["kind"]==kind and existing["shift"]==shift and existing["payload"]==body and existing["state"]=="Pendiente":
            return key
        raise ValueError("Ya se procesó la pausa. Actualiza la lista.")
    if old: finish(c,old,owner,kind,shift,"Actualizado")
    c.execute("""INSERT INTO drafts(id,owner,kind,shift,saved,label,payload,filename,mime,attachment)
                 VALUES(?,?,?,?,?,?,?,?,?,?)""",(key,owner,kind,shift,db.now(),label.strip() or "Sin referencia",body,*(doc or (None,None,None))))
    db.audit(c,owner,"Pausa de "+kind,key[:8])
    return key

def list_drafts(owner,kind,shift=None,conn=None):
    sql="""SELECT id,saved,label,payload,filename FROM drafts WHERE state='Pendiente'
         AND owner=? AND kind=? AND shift IS ? ORDER BY rowid DESC"""
    args=(owner,kind,shift)
    rows=[dict(x) for x in conn.execute(sql,args)] if conn is not None else db.rows(sql,args)
    for r in rows: r["data"]=json.loads(r.pop("payload"))
    return rows

def attachment(owner,key):
    if not key:return None
    with closing(db.connect()) as c:
        r=require_draft(c,key,owner,"compra",None)
        if r["attachment"] is not None: return r["filename"],r["mime"],r["attachment"]

def buy_pause(uid,label,data,old=None,doc=None):
    with db.tx() as c:
        jornada.admin(c,uid)
        if not data.get("lines") or not data.get("supplier"): raise ValueError("Selecciona proveedor y añade al menos un insumo.")
        return _store(c,uid,"compra",None,label,data,uuid.uuid4().hex,old,doc)

def cart_data(cart):
    if type(cart)!=dict or not 1<=len(cart)<=100 or any(not re.fullmatch("[1-9][0-9]{0,9}",str(k)) or type(v)!=int or not 1<=v<=999 for k,v in cart.items()):
        raise ValueError("Comprueba el carrito y las cantidades.")
    return {str(k):v for k,v in cart.items()}

def pause_pos(c,uid,sid,key,label,cart,old=None,extras=None):
    if not c.execute("""SELECT 1 FROM shifts s JOIN day_links l ON s.id=l.shift
             WHERE s.id=? AND s.closed IS NULL AND l.deadline>?""",(sid,db.now())).fetchone():
        raise ValueError("La jornada ya no está disponible.")
    data={"cart":cart_data(cart)}
    if extras: data.update(extras)
    return _store(c,uid,"venta",sid,label,data,key,old)

def admin_pause(uid,sid,label,cart,old,extras):
    with db.tx() as c:
        jornada.admin(c,uid)
        return pause_pos(c,uid,sid,uuid.uuid4().hex,label,cart,old,extras)

def discard(c,key,owner,kind,shift,actor,reason):
    if owner!=actor: jornada.admin(c,actor)
    finish(c,valid_id(key),owner,kind,shift,"Descartado")
    db.audit(c,actor,"Descartar "+kind+" suspendida",key[:8]+" · "+note(reason))

def admin_discard(uid,pwd,key,reason):
    with db.tx() as c:
        db.require_password(c,uid,pwd,roles=("Admin",))
        r=c.execute("SELECT * FROM drafts WHERE id=?",(key,)).fetchone()
        if not r: raise ValueError("Actualiza la lista.")
        discard(c,key,r["owner"],r["kind"],r["shift"],uid,reason)

def request_void(c,u,token,reason):
    r=c.execute("""SELECT s.id FROM sales s JOIN sales_duty d ON d.sale_id=s.id
         WHERE s.token=? AND s.user_id=? AND s.shift_id=? AND d.attendance_id=? AND s.status='OK'""",
         (valid_id(token),u["uid"],u["shift"],u["aid"])).fetchone()
    if not r: raise ValueError("Consulta la operación con el administrador.")
    msg=note(reason)
    prior=c.execute("SELECT state FROM sale_requests WHERE sale=?",(r[0],)).fetchone()
    if prior:
        if prior[0]=="Pendiente": return
        raise ValueError("El administrador ya revisó esta solicitud.")
    c.execute("INSERT INTO sale_requests(sale,requested,reason) VALUES(?,?,?)",(r[0],db.now(),msg))
    db.audit(c,u["uid"],"Solicitar anulación",r[0])

def resolve(c,sid,uid,state,reason):
    return c.execute("""UPDATE sale_requests SET state=?,resolved=?,admin=?,response=?
          WHERE sale=? AND state='Pendiente'""",(state,db.now(),uid,reason,sid)).rowcount

def reject(uid,pwd,sid,reason):
    with db.tx() as c:
        db.require_password(c,uid,pwd,roles=("Admin",))
        if not resolve(c,sid,uid,"Rechazada",note(reason)):
            raise ValueError("Esta solicitud ya se revisó.")
        db.audit(c,uid,"Rechazar anulación",f"#{sid} · {reason}")

def check_close(c,shift):
    if c.execute("SELECT 1 FROM drafts WHERE kind='venta' AND shift=? AND state='Pendiente'",(shift,)).fetchone():
        raise ValueError("Resuelve los pedidos en pausa antes del cierre.")
    if c.execute("""SELECT 1 FROM sale_requests r JOIN sales s ON s.id=r.sale
                 WHERE r.state='Pendiente' AND s.shift_id=?""",(shift,)).fetchone():
        raise ValueError("Quedan solicitudes de anulación sin resolver.")

def receipt(c,pid):
    p=c.execute("""SELECT p.*,s.name AS supplier FROM purchase_state p LEFT JOIN suppliers s ON s.id=p.supplier_id
                  WHERE p.id=?""",(pid,)).fetchone()
    if not p or p["status"]=="Anulada": raise ValueError("Esta compra ya fue anulada o no existe.")
    lines=c.execute("""SELECT l.*,i.name,i.unit,i.stock,i.avg_cost FROM remaining_lines l
                 JOIN ingredients i ON i.id=l.ingredient_id WHERE l.purchase_id=? AND l.remaining>0.000001 ORDER BY l.id""",(pid,)).fetchall()
    if not lines: raise ValueError("No quedan insumos por devolver.")
    version=c.execute("SELECT COUNT(*) FROM purchase_returns WHERE purchase_id=?",(pid,)).fetchone()[0]
    return dict(p),[dict(x) for x in lines],(version,p["paid"])

def return_amount(line,qty):
    q=db.positive(qty)
    if q>line["remaining"]+1e-6: raise ValueError("La cantidad excede lo disponible para devolver.")
    if abs(q-line["remaining"])<=1e-6: return line["balance"]
    if line["unit"]=="u" and not q.is_integer():raise ValueError("Indica un número entero de unidades.")
    # Diferencia acumulada, para que devoluciones sucesivas nunca pierdan céntimos.
    gross=Decimal(line["total"])*Decimal(str(line["qty"]-line["remaining"]+q))/Decimal(str(line["qty"]))
    return max(0,min(line["balance"],int(gross.quantize(Decimal('1'),rounding=ROUND_HALF_UP))-(line["total"]-line["balance"])))

def as_cart(lines):
    data=[]
    for x in lines:
        pack=None
        size=x["pack_size"]
        if size and math.isclose(x["remaining"]/size,round(x["remaining"]/size),abs_tol=1e-8):
            pack={"name":x["pack_name"],"unit":x["unit"],"count":round(x["remaining"]/size),"content":size,"price":x["pack_price"]}
        data.append({"id":x["ingredient_id"],"name":x["name"],"unit":x["unit"],"qty":x["remaining"],
                     "price":x["unit_cost"],"expiry":x["expiry"],"container":pack})
    return data

def payment_balance(c,pid):
    return {r[0]:r[1] for r in c.execute("""SELECT method,SUM(amount) FROM supplier_flow
             WHERE purchase_id=? GROUP BY method HAVING SUM(amount)>0""",(pid,))}

def plan(c,pid,quantities,kind):
    p,lines,stamp=receipt(c,pid)
    if kind not in ("Anulación","Devolución","Corrección"): raise ValueError("Acción inválida.")
    full={l["id"]:l["remaining"] for l in lines}
    if kind!="Devolución": quantities=full
    if not quantities or set(quantities)-set(full): raise ValueError("Selecciona cantidades a devolver.")
    entries=[]; grouped={}; amount=0
    for l in lines:
        if l["id"] not in quantities: continue
        q=db.positive(quantities[l["id"]])
        part=return_amount(l,q)
        q=min(q,l["remaining"])
        if abs(q-l["remaining"])<=1e-6:q=l["remaining"]
        amount+=part
        entries.append((l["id"],q,part))
        g=grouped.setdefault(l["ingredient_id"],{"qty":0,"value":0,"row":l})
        g["qty"]+=q;g["value"]+=q*l["unit_cost"]
    movement=[];delta=0
    for i,g in grouped.items():
        l=g["row"]; q=g["qty"]; left=l["stock"]-q
        if left < -1e-6: raise ValueError(f"Solo quedan {l['stock']:g} {l['unit']} de {l['name']}. Revisa las salidas o devuelve una parte menor.")
        # No reescribir costos históricos de ventas si el insumo ya se consumió.
        consumed=c.execute("""SELECT 1 FROM movements WHERE ingredient_id=? AND qty<0
            AND kind NOT IN ('Devolución de compra','Anulación de compra','Corrección de compra')
            AND id>(SELECT COALESCE(MIN(id),0) FROM movements WHERE ingredient_id=? AND kind='Compra' AND ref=?) LIMIT 1""",(i,i,str(pid))).fetchone()
        value=l["stock"]*l["avg_cost"]-g["value"]
        cost=g["value"]/q
        if consumed or value < 0 or left<=1e-6: cost=l["avg_cost"]
        delta+=g["value"]-cost*q
        movement.append((i,q,cost,l["stock"],l["avg_cost"]))
    return {"purchase":p,"lines":lines,"stamp":stamp,"entries":entries,"moves":movement,
            "variance":db.cents(delta),"amount":amount,"payments":payment_balance(c,pid)}

def reverse(uid,password,pid,kind,quantities,reason,reviewed,refunds,drawer=None):
    # Todo se aplica junto. Un fallo de stock o una vista previa obsoleta deshace la operación.
    with db.tx() as c:
        db.require_password(c,uid,password,roles=("Admin",))
        reason=note(reason)
        x=plan(c,pid,quantities,kind)
        if x!=reviewed: raise ValueError("La compra o el inventario cambió. Revisa de nuevo antes de confirmar.")
        p=x["purchase"]; amount=x["amount"]; allowed=x["payments"]
        if (any(k not in allowed or type(v)!=int or not 0<v<=allowed[k] for k,v in refunds.items())
             or sum(refunds.values())!=(amount if p["paid"] else 0)):
            raise ValueError("El reembolso debe coincidir con los importes pagados y sus medios.")
        if drawer is not None:
            if not refunds.get("Efectivo") or not c.execute("SELECT 1 FROM shifts WHERE id=? AND closed IS NULL AND user_id=?",(drawer,uid)).fetchone():
                raise ValueError("Revisa el efectivo y la caja abierta.")
        draft=None
        if kind=="Corrección":
            if not p["supplier_id"]: raise ValueError("La compra necesita proveedor para crear un borrador.")
            att=c.execute("SELECT filename,mime,data FROM purchase_attachments WHERE purchase_id=?",(pid,)).fetchone()
            draft=_store(c,uid,"compra",None,f"Corregir compra #{pid}",
                {"lines":as_cart(x["lines"]),"supplier":p["supplier_id"],"invoice":p["invoice"] or "","corrects":pid},
                uuid.uuid4().hex,doc=tuple(att) if att else None)
        rid=c.execute("""INSERT INTO purchase_returns(purchase_id,date,user_id,kind,reason,amount,variance,drawer,draft_id)
             VALUES(?,?,?,?,?,?,?,?,?)""",(pid,db.now(),uid,kind,reason,amount,x["variance"],drawer,draft)).lastrowid
        c.executemany("INSERT INTO return_lines VALUES(?,?,?,?)",[(rid,*e) for e in x["entries"]])
        c.executemany("INSERT INTO purchase_refunds VALUES(?,?,?)",[(rid,k,v) for k,v in refunds.items()])
        for i,q,cost,stock,avg in x["moves"]:
            db.stock_delta(c,i,-q,cost,kind+" de compra",pid,uid,True)
            if stock-q<=1e-6:
                prior=c.execute("SELECT cost FROM cost_before_purchase WHERE purchase_id=? AND ingredient_id=?",(pid,i)).fetchone()
                if prior:
                    c.execute("UPDATE ingredients SET avg_cost=? WHERE id=?",(prior[0],i))
        db.audit(c,uid,kind+" de compra",f"#{pid} · {reason} · registro {rid}")
        return rid
