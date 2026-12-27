"""Pantallas privadas del administrador para suspender y corregir operaciones."""
import uuid,hashlib,math
from contextlib import closing
import streamlit as st
import db
from business_erp import control,ux

def cleanup(*names):
    st.session_state.setdefault("_clear_passwords",[]).extend(names)

def reset_sale():
    ss=st.session_state
    ss.cart={};ss.token=uuid.uuid4().hex
    ss.pop("current_sale",None)
    cleanup("sale_discount","pos_pending","pos_customer","posqty","pause_name",
        *[k for k in ss if str(k).startswith(("cash_received_","split_","mix_sale_"))])

def reset_purchase():
    ss=st.session_state
    ss.purchase_cart=[]; ss.purchase_token=uuid.uuid4().hex
    ss.pop("current_purchase",None);ss.pop("document",None)
    cleanup("cash_purchase","purchase_doc","purchase_ref","buy_paid","buy_payment_method","pause_buy_name","drop_document",
            *[k for k in ss if str(k).startswith("mix_purchase_")])

def list_pauses(uid,kind,shift,run):
    ss=st.session_state
    sale=kind=="venta"
    key="current_sale" if sale else "current_purchase"
    cart="cart" if sale else "purchase_cart"
    drafts=control.list_drafts(uid,kind,shift)
    current=ss.get(key)
    if current and current not in [r["id"] for r in drafts]:
        (reset_sale if sale else reset_purchase)()
        ss.flash="Este borrador ya se procesó en otra pantalla. Se retiró el carrito anterior."
        st.rerun()
    if not drafts:return
    if current:
        st.caption("Borrador recuperado. Revisa cantidades, precios y forma de pago antes de confirmar.")
    with st.expander(("Ventas" if sale else "Compras")+f" en pausa · {len(drafts)}",expanded=not ss.get(cart)):
        st.caption("La pausa se conserva hasta que confirmes o descartes el borrador. Para cambiar de pedido, suspende primero el actual.")
        for r in drafts:
            d=r["data"];a,b=st.columns([3,1],vertical_alignment="center")
            a.text(r["label"])
            items=sum(d["cart"].values()) if sale else len(d["lines"])
            suffix="unidades" if sale else "líneas"
            a.caption(f"{r['saved'].replace('T',' ')} · {items} {suffix}"+(" · con adjunto" if r["filename"] else ""))
            if b.button("Retomar",key="resume_"+r["id"],disabled=bool(ss.get(cart)) or bool(current),width="stretch"):
                if sale:
                    ss.cart={int(k):v for k,v in d["cart"].items()};ss.token=uuid.uuid4().hex
                    ss["sale_discount"]=str(d.get("discount",0))
                    ss["pos_pending"]=bool(d.get("pending"))
                    ss["pos_customer"]=d.get("customer")
                else:
                    ss.purchase_cart=d["lines"];ss.purchase_token=uuid.uuid4().hex
                    ss["supplier_buy"]=d["supplier"];ss["purchase_ref"]=d["invoice"]
                    ss.document=control.attachment(uid,r["id"])
                    cleanup("buy_paid")
                    cleanup("purchase_doc","cash_purchase","drop_document","buy_payment_method")
                ss[key]=r["id"]
                st.rerun()
            with st.expander("Descartar · "+r["label"]):
                discard(uid,r,run)
            st.divider()

def discard(uid,r,run):
    with st.form("discard_"+r["id"],clear_on_submit=True):
        st.caption("Se eliminará el borrador sin tocar inventario ni pagos.")
        why=st.text_input("Motivo para descartar",max_chars=350)
        pwd=st.text_input("Contraseña de administrador",type="password")
        if st.form_submit_button("Descartar borrador"):
            if run(control.admin_discard,uid,pwd,r["id"],why,msg="Borrador descartado.")[0]:
                if st.session_state.get("current_purchase")==r["id"]:reset_purchase()
                if st.session_state.get("current_sale")==r["id"]:reset_sale()
                st.rerun()

def pause_sale(uid,shift,cart,discount,customer,pending,run):
    ss=st.session_state
    with st.expander("Suspender venta"):
        st.caption("Guarda los productos, cliente y descuento. Al retomar, se revisarán precios y disponibilidad. El pago se elige de nuevo.")
        label=st.text_input("Referencia del pedido",placeholder="Ej. Mesa 2",key="pause_name",max_chars=60)
        if st.button("Guardar venta en pausa",disabled=not math.isfinite(discount)):
            if run(control.admin_pause,uid,shift,label or "Pedido "+db.now()[11:16],cart,ss.get("current_sale"),
                   dict(discount=discount,customer=customer,pending=pending),msg="Venta suspendida. Ya puedes atender otro pedido.")[0]:
                reset_sale();st.rerun()

def pause_buy(uid,sup,invoice,lines,doc,run):
    ss=st.session_state
    with st.expander("Suspender compra"):
        st.caption("Guarda el proveedor, los insumos, precios, referencia y adjunto. Al retomar, confirma de nuevo si ya pagaste.")
        label=st.text_input("Nombre del borrador",placeholder="Ej. Pedido de material",key="pause_buy_name",max_chars=70)
        if st.button("Guardar compra en pausa",disabled=not lines or not sup):
            info={"supplier":sup["id"],"invoice":invoice,"lines":lines}
            if run(control.buy_pause,uid,label or (sup["name"]+" · "+(invoice or db.now()[11:16]))[:90],info,ss.get("current_purchase"),doc,
                   msg="Compra en pausa. El inventario y la caja siguen iguales.")[0]:
                reset_purchase();st.rerun()

def process_sale(s,uid,run,prefix,request=False):
    mode=prefix+str(s["id"])
    with st.form(mode,clear_on_submit=True):
        st.caption("Si el producto se preparó, su costo quedará como merma. Devuelve insumos solo si no se utilizaron.")
        decision=st.radio("Qué ocurrió",["Elige una opción","No se preparó · devolver insumos","Ya se preparó · registrar merma"]+
                          (["Rechazar solicitud y conservar la venta"] if request else []),key="what_"+mode)
        reason=st.text_input("Motivo de la decisión",max_chars=350,key="why_"+mode)
        check=st.checkbox("Verifiqué el cobro y, si corresponde, el reembolso al cliente.",key="check_"+mode)
        pwd=st.text_input("Contraseña de administrador",type="password",key="auth_"+mode)
        if st.form_submit_button("Resolver solicitud" if request else "Anular venta"):
            if decision.startswith("Rechazar"):
                ok=run(control.reject,uid,pwd,s["id"],reason,msg="Solicitud rechazada. Venta conservada.")[0]
            elif decision.startswith("Elige") or not check:
                st.error("Indica qué pasó con el producto y confirma el cobro.");return
            else:
                ok=run(db.void_sale,s["id"],reason,decision.startswith("No se"),uid,pwd,msg=f"Venta #{s['id']} anulada. Caja actualizada.")[0]
            if ok:st.rerun()

def before_close(uid,shift,run,money):
    pending=db.rows("""SELECT s.id,s.total,s.method,u.username,r.reason,r.requested FROM sale_requests r
             JOIN sales s ON s.id=r.sale JOIN users u ON u.id=s.user_id
             WHERE r.state='Pendiente' AND s.shift_id=? ORDER BY r.requested""",(shift,))
    drafts=db.rows("""SELECT d.id,d.label,u.username FROM drafts d JOIN users u ON u.id=d.owner
           WHERE d.state='Pendiente' AND d.kind='venta' AND d.shift=?""",(shift,))
    if pending:st.warning(f"Solicitudes de anulación pendientes · {len(pending)}")
    for s in pending:
        with st.expander(f"Venta #{s['id']} · {s['username']} · {money(s['total'])}",expanded=True):
            st.write(s["requested"].replace("T"," ")+" · "+s["method"])
            st.text("Motivo del vendedor · "+s["reason"])
            for x in db.rows("SELECT qty,label FROM sale_items WHERE sale_id=?",(s["id"],)):st.write(f'{x["qty"]} × {x["label"]}')
            process_sale(s,uid,run,"review_",True)
    if drafts:
        st.warning("Quedan pedidos suspendidos. Pide al vendedor que los revise antes de cerrar.")
        for d in drafts:
            with st.expander(d["username"]+" · "+d["label"]+" · Descartar"):
                discard(uid,d,run)
    return bool(pending or drafts)

def returns(uid,shift,run,money,number,table):
    st.subheader("Anulación o devolución al proveedor")
    st.caption("Selecciona una compra confirmada. Puedes devolver una parte, anular el saldo completo o preparar una compra corregida.")
    find=st.text_input("Buscar por número de compra, proveedor o comprobante",key="find_purchase").strip()
    query="%"+find+"%"
    options=db.rows("""SELECT p.id,p.invoice,p.net,p.paid,p.status,s.name FROM purchase_state p JOIN suppliers s ON p.supplier_id=s.id
        WHERE p.status!='Anulada' AND (CAST(p.id AS TEXT)=? OR p.invoice LIKE ? OR s.name LIKE ?) ORDER BY p.id DESC LIMIT 150""",(find,query,query))
    labels={p["id"]:f'#{p["id"]} · {p["name"]} · {p["invoice"] or "Sin referencia"} · {money(p["net"])} · '+("Pagada" if p["paid"] else "Por pagar") for p in options}
    if options:
        pid=st.selectbox("Compra a revisar",list(labels),index=None,placeholder="Selecciona una compra",format_func=labels.get,key="review_buy")
        if pid is not None:
            try: review(uid,shift,pid,run,money,number,table)
            except ValueError as e: st.warning(str(e))
    else: st.caption("No se encontraron compras vigentes.")
    st.subheader("Registro de devoluciones y anulaciones")
    rows=db.rows("""SELECT r.date AS Fecha,r.purchase_id AS Compra,r.kind AS Acción,r.amount/100.0 AS Importe,
        u.username AS Responsable,r.reason AS Motivo,r.drawer AS Caja,r.variance/100.0 AS Diferencia
        FROM purchase_returns r JOIN users u ON r.user_id=u.id ORDER BY r.id DESC LIMIT 300""")
    if rows:table(rows)
    else:st.caption("Todavía no hay correcciones.")

def review(uid,shift,pid,run,money,number,table):
    with closing(db.connect()) as c:p,lines,_=control.receipt(c,pid)
    st.caption(f"Compra #{pid} · {p['date'].replace('T',' ')} · Saldo de la compra {money(p['net'])}")
    table([{"Insumo":x["name"],"Disponible para devolver":x["remaining"],"Unidad":ux.unit_text(x["unit"]),
            "Existencias":x["stock"],"Importe vigente":x["balance"]/100} for x in lines])
    actions={"Anular compra":"Anulación","Devolver una parte":"Devolución","Anular y preparar corrección":"Corrección"}
    choice=st.radio("Acción",list(actions),index=None,key="choice_"+str(pid))
    if not choice:return
    kind=actions[choice]; quantities={}
    if kind=="Devolución":
        st.caption("Escribe solo lo que sale del local. Deja el resto en cero.")
        for l in lines:
            if l["pack_size"]:st.caption(f'{l["pack_name"]} de {l["pack_size"]:g} {ux.unit_text(l["unit"])}')
            q=number(f'{l["name"]} · devolver ({ux.unit_text(l["unit"])}) · línea {l["id"]}',key=f'ret_{l["id"]}_{l["remaining"]}',integer=l["unit"]=="u")
            if not math.isfinite(q):return
            if q:quantities[l["id"]]=q
        if not quantities:return
    if kind=="Corrección":
        st.info("Se anulará el saldo de la compra original. Recibirás un borrador en Nueva compra para editar proveedor, líneas y precios. Confirma la nueva recepción por separado.")
    with closing(db.connect()) as c: x=control.plan(c,pid,quantities,kind)
    amount=x["amount"]; payments=x["payments"]; parts={};drawer=None
    a,b=st.columns(2)
    a.metric("Importe a revertir",money(amount))
    b.metric("Compra después del cambio",money(p["net"]-amount))
    if x["variance"]:
        st.caption("Ya hubo consumo o cambios de costo. Se respetan las ventas anteriores. Ajuste al resultado · "+money(x["variance"]))
    if p["paid"] and amount:
        if len(payments)==1: parts={next(iter(payments)):amount}
        elif set(payments)=={"Efectivo","Transferencia"}:
            if amount==sum(payments.values()): parts=payments
            else:
                lo=max(0,amount-payments["Transferencia"]);hi=min(amount,payments["Efectivo"])
                raw=number(f"Efectivo reintegrado entre {money(lo)} y {money(hi)}",value=lo/100,key=f"refund_{pid}_{amount}")
                if not math.isfinite(raw) or not lo<=db.cents(raw)<=hi:st.warning("Revisa las partes del reintegro.");return
                cash=db.cents(raw)
                parts={k:v for k,v in (("Efectivo",cash),("Transferencia",amount-cash)) if v}
        else:st.error("No se pudo conciliar el pago original.");return
        st.write("Reintegro · "+" · ".join(k+" "+money(v) for k,v in parts.items()))
        if parts.get("Efectivo"):
            if shift:
                where=st.radio("¿Dónde quedó el efectivo?",["En la caja abierta","Fuera de la caja de ventas"],index=None,key=f"where_{pid}_{amount}")
                if where is None:return
                if where=="En la caja abierta": drawer=shift["id"]
            else:st.caption("Sin caja abierta, el reintegro se registra fuera de caja.")
        warning="Confirmo que el pago se revirtió o que recibí el reembolso indicado."
        st.caption("El programa solo registra el reintegro. Verifica primero el dinero recibido. Los cierres anteriores se conservan.")
    else:
        warning="Confirmo la devolución y el ajuste del importe pendiente." if not p["paid"] else "Confirmo la reversión del inventario."
        st.caption("Esta operación no generará movimientos de dinero.")
    sig=hashlib.sha256(repr((x,parts,drawer,kind)).encode()).hexdigest()[:16]
    with st.form("return_"+sig,clear_on_submit=True):
        reason=st.text_input("Motivo de la corrección",max_chars=350,key="reason_"+sig)
        checked=st.checkbox(warning,key="checked_"+sig)
        pwd=st.text_input("Contraseña de administrador",type="password",key="pw_"+sig)
        if st.form_submit_button("Confirmar · "+choice):
            if not checked:st.error("Revisa y confirma el efecto de la operación.");return
            msg="Movimiento registrado." if kind!="Corrección" else "Compra anulada. Retoma el borrador en Nueva compra para ingresar la corrección."
            if run(control.reverse,uid,pwd,pid,kind,quantities,reason,x,parts,drawer,msg=msg)[0]:
                cleanup("review_buy","find_purchase","choice_"+str(pid))
                st.rerun()

def edit_line(cart,index,currency,number):
    """Editar una línea todavía sin confirmar. Los totales se calculan de nuevo al aplicar."""
    x=cart[index];pack=x.get("container")
    label=pack["name"] if pack else ux.rate_text(x["unit"])
    signature=hashlib.sha256(repr(x).encode()).hexdigest()[:12]
    stem=f"line_{index}_{signature}"
    with st.expander("Editar cantidad o precio · "+x["name"]):
        with st.form(stem):
            a,b=st.columns(2)
            with a:
                q=number("Contenedores" if pack else "Cantidad ("+ux.unit_text(x["unit"])+")",
                        value=pack["count"] if pack else x["qty"],integer=bool(pack) or x["unit"]=="u",key=stem+"_qty")
            with b:
                price=number("Costo por "+label+" ("+currency+")",value=pack["price"] if pack else x["price"],key=stem+"_cost")
            if st.form_submit_button("Actualizar línea"):
                if not (math.isfinite(q) and math.isfinite(price) and q>0 and price>=0):
                    st.error("Revisa la cantidad y el costo.");return
                if pack:
                    pack["count"]=int(q);pack["price"]=price
                    x["qty"]=q*pack["content"]*db.UNITS[pack["unit"]][1]/db.UNITS[x["unit"]][1]
                    x["price"]=price*db.UNITS[x["unit"]][1]/(pack["content"]*db.UNITS[pack["unit"]][1])
                else:x["qty"]=q;x["price"]=price
                st.rerun()
