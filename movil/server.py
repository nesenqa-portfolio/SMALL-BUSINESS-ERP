"""Portal exclusivo para el vendedor. No se sirven archivos del proyecto ni del administrador."""
from contextlib import closing
import hashlib, json, re, os
from pathlib import Path
from flask import Flask, request, jsonify, g, Response, send_file
from werkzeug.exceptions import HTTPException
import db
from business_erp import jornada as j, red, control

app=Flask(__name__,static_folder=None)
app.config["MAX_CONTENT_LENGTH"]=32768
ROOT=Path(__file__).parent
COOKIE="business_erp_session"

@app.before_request
def gate():
    if not request.view_args or not re.fullmatch("[A-Za-z0-9_-]{24}",request.view_args["code"]): return "Enlace no disponible",404
    code=request.view_args["code"]
    with closing(db.connect()) as c:
        row=j.link(c,code)
        if not red.allowed(row,request.remote_addr,request.host):
            return "Conéctate al Wi-Fi del local y abre el enlace que te envió el administrador.",403
    g.key=j.digest(request.cookies.get(COOKIE,""))
    if request.method=="POST":
        if (request.headers.get("X-ERP-Request")!="1" or not request.is_json
            or request.headers.get("Origin",request.host_url[:-1])!=request.host_url[:-1]):
            return jsonify(error="Petición no autorizada."),403
        g.body=request.get_json()
        if type(g.body)!=dict: raise ValueError("Petición inválida.")

@app.after_request
def headers(r):
    r.headers.update({"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
        "X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY",
        "Content-Security-Policy":"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"})
    return r

@app.errorhandler(PermissionError)
def auth(e): return jsonify(error=str(e)),401
@app.errorhandler(ValueError)
def invalid(e):
    if request.endpoint=="main": return str(e),410,{"Content-Type":"text/plain; charset=utf-8"}
    return jsonify(error=str(e)),409
@app.errorhandler(HTTPException)
def http_error(e): return jsonify(error="Petición no disponible."),e.code
@app.errorhandler(Exception)
def failed(e):
    app.logger.exception("Error de operación móvil")
    return jsonify(error="Respuesta pendiente. Revisa la conexión y reintenta."),503

@app.get("/j/<code>")
def main(code): return Response((ROOT/"index.html").read_text("utf-8").replace("./CODE/","./"+code+"/"),mimetype="text/html")
@app.get("/j/<code>/<asset>")
def asset(code,asset):
    if asset in ("pos.js","pos.css"): return send_file(ROOT/asset,mimetype="text/javascript" if asset.endswith(".js") else "text/css")
    if asset=="logo":
        row=db.one("SELECT logo FROM branding WHERE id=1")
        if row["logo"]: return Response(row["logo"],mimetype="image/png")
    return "",404

def current(code):
    with closing(db.connect()) as c: return j.session(c,code,g.key)

def nonce(u):
    # Un carrito sobrevive a la reconexión, pero no se reutiliza tras marcar otra entrada.
    return j.digest(f'{u["shift"]}/{u["uid"]}/{u["aid"]}')[:24] if u["aid"] else None

def on_duty(code):
    u=current(code)
    if not u["aid"]: raise PermissionError("Registra tu entrada para vender.")
    return u

@app.get("/j/<code>/api/state")
def state(code):
    conf=dict((x["key"],x["value"]) for x in db.rows("SELECT * FROM settings WHERE key IN ('name','currency')"))
    if os.environ.get("ERP_PRACTICA"): conf["name"]="PRÁCTICA · "+conf["name"]
    conf.update(db.one("SELECT logo IS NOT NULL AS logo,font,accent,background FROM branding WHERE id=1"))
    try: u=current(code)
    except PermissionError: return jsonify(conf)
    return jsonify(**conf,person=u["name"],duty=nonce(u))

@app.post("/j/<code>/api/login")
def login(code):
    user,pwd=g.body.get("user"),g.body.get("password")
    if not all(isinstance(x,str) and 0<len(x)<=512 for x in (user,pwd)): raise ValueError("Completa tus credenciales.")
    token=j.sign_in(code,user.strip().lower(),pwd)
    r=jsonify(ok=True)
    r.set_cookie(COOKIE,token,httponly=True,samesite="Strict",path="/j/"+code)
    return r

@app.post("/j/<code>/api/<action>")
def clock(code,action):
    if action not in ("entrada","salida","logout"): return "",404
    with db.tx() as c:
        u=j.session(c,code,g.key)
        if action=="entrada": j.enter(c,u)
        elif action=="salida":
            if g.body.get("duty")!=nonce(u): raise ValueError("El turno cambió. Actualiza la pantalla.")
            j.leave(c,u)
        else: c.execute("DELETE FROM sessions_local WHERE hash=?",(g.key,))
    r=jsonify(ok=True)
    if action!="entrada": r.delete_cookie(COOKIE,path="/j/"+code)
    return r

@app.get("/j/<code>/api/catalog")
def catalog(code):
    on_duty(code)
    return jsonify(db.rows("""SELECT p.id product,p.name,p.category,p.image IS NOT NULL photo,
      v.id,v.size,v.flavor,v.price,MIN(CASE WHEN i.active=1 AND i.stock+0.000001>=r.qty THEN 1 ELSE 0 END) available
      FROM products p JOIN variants v ON v.product_id=p.id JOIN recipes r ON r.variant_id=v.id
      JOIN ingredients i ON i.id=r.ingredient_id WHERE v.active=1 AND p.active=1
      GROUP BY v.id ORDER BY p.name COLLATE NOCASE,v.id"""))

@app.get("/j/<code>/photo/<int:pid>")
def photo(code,pid):
    on_duty(code)
    item=db.one("SELECT image FROM products WHERE active=1 AND id=?",(pid,))
    if not item or not item["image"]: return "",404
    return Response(item["image"],mimetype="image/jpeg")

@app.post("/j/<code>/api/sale")
def sell(code):
    u=on_duty(code)
    data=g.body
    if data.get("duty")!=nonce(u): raise ValueError("Cambió tu turno. Consulta el cobro con el administrador.")
    token=data.get("token")
    if not isinstance(token,str) or not re.fullmatch("[0-9a-f]{32}",token): raise ValueError("Identificador incorrecto.")
    cart=data.get("cart")
    if type(cart)!=dict or not 1<=len(cart)<=100 or any(not re.fullmatch("[1-9][0-9]{0,9}",k) or type(v)!=int or not 1<=v<=999 for k,v in cart.items()):
        raise ValueError("Comprueba las cantidades.")
    total=data.get("total")
    method=data.get("method")
    if type(total)!=int or total<0 or method not in db.PAY_OPTIONS: raise ValueError("Revisa el importe.")
    parts=None
    if method==db.CASH_TRANSFER:
        cash=data.get("cash")
        if type(cash)!=int or not 0<cash<total: raise ValueError("Revisa el efectivo.")
        parts={"Efectivo":cash,"Transferencia":total-cash}
    fp=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    db.sale({int(k):v for k,v in cart.items()},method,u["uid"],token,payments=parts,
            quoted_total=total,draft=data.get("draft"),mobile=(code,g.key,fp,u["aid"]),pending=data.get("pending") is True)
    return jsonify(ok=True)

@app.get("/j/<code>/api/pausas")
def pauses(code):
    with closing(db.connect()) as c:
        u=j.session(c,code,g.key)
        if not u["aid"]: raise PermissionError("Registra tu entrada.")
        drafts=control.list_drafts(u["uid"],"venta",u["shift"],c)
        return jsonify([{"id":x["id"],"label":x["label"],"cart":x["data"]["cart"]} for x in drafts])

@app.post("/j/<code>/api/pausar")
@app.post("/j/<code>/api/descartar")
@app.post("/j/<code>/api/solicitar")
def modify(code):
    data=g.body
    with db.tx() as c:
        u=j.session(c,code,g.key)
        if not u["aid"] or data.get("duty")!=nonce(u):raise PermissionError("Verifica tu entrada.")
        if request.path.endswith("/pausar"):
            control.pause_pos(c,u["uid"],u["shift"],data.get("token"),data.get("label",""),data.get("cart"),data.get("draft"))
        elif request.path.endswith("/descartar"):
            control.discard(c,data.get("draft"),u["uid"],"venta",u["shift"],u["uid"],data.get("reason"))
        else:
            control.request_void(c,u,data.get("token"),data.get("reason"))
    return jsonify(ok=True)
