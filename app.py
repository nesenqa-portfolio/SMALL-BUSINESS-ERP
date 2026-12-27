from contextlib import closing
import io, uuid, sqlite3, tempfile, zipfile, os, math, logging, time
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
import streamlit as st
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from logging.handlers import RotatingFileHandler
import db
from business_erp import inventory_privacy as privacy
from business_erp import operations as op, views, backups, ux, welcome, design, jornada, panel, control_ui as ctl

st.set_page_config(page_title="Small Business ERP · Gestión de operaciones",page_icon="🛒",layout="wide")
@st.cache_resource
def initialize(path):
    db.init()
initialize(str(db.DB))
logger=logging.getLogger("business_erp")
if not logger.handlers:
    try:
        handler=RotatingFileHandler(db.DB.parent/"business_erp.log",maxBytes=500000,backupCount=3,encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler); logger.setLevel(logging.INFO)
    except OSError: pass
brand=op.branding()
settings={r["key"]:r["value"] for r in db.rows("SELECT * FROM settings")}
# Lista cerrada de tipografías y colores hex validados: no CSS arbitrario.
def contrast(hexcolor):
    rgb=[int(hexcolor[i:i+2],16)/255 for i in (1,3,5)]
    lin=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    lum=sum(a*b for a,b in zip(lin,(.2126,.7152,.0722)))
    # Choose the stronger contrast between dark and light text.
    return "#111827" if (lum+.05)/(.009+.05) >= (.95+.05)/(lum+.05) else "#F9FAFB"
op.validate_brand(brand["font"],brand["background"],brand["accent"])
foreground=contrast(brand["background"])
for k in st.session_state.pop("_clear_passwords",[]):
    st.session_state.pop(k,None)
design.apply(brand,contrast)
if os.environ.get("ERP_PRACTICA"):
    st.warning("PRÁCTICA · Los cambios se guardan solo en la base de ensayo. Antes de atender, cierra el servidor y ejecuta python iniciar.py.")
def aesthetic_fields(prefix,existing):
    font=st.selectbox("Tipografía",list(op.FONTS),index=list(op.FONTS).index(existing["font"]),key=prefix+"_font")
    a,b=st.columns(2)
    bg=a.color_picker("Color del fondo",existing["background"],key=prefix+"_bg")
    accent=b.color_picker("Color principal",existing["accent"],key=prefix+"_accent")
    logo=st.file_uploader("Logo de la empresa (JPG o PNG)",type=["jpg","jpeg","png"],key=prefix+"_logo")
    return font,bg,accent,logo
def run(fn, *args, msg="Guardado correctamente.", **kwargs):
    try:
        result=fn(*args,**kwargs); st.session_state.flash=msg; return True,result
    except (ValueError,sqlite3.Error,OverflowError) as e:
        logger.warning("Operación %s: %s",getattr(fn,"__name__","acción"),type(e).__name__)
        st.error(ux.friendly_error(e)); return False,None
def execute(sql,args=(),action="Edición",auth=None):
    with db.tx() as c:
        if auth is not None: authenticate(c,auth)
        c.execute(sql,args); db.audit(c,uid,action)
    if auth is not None: clear_auth(auth)
def password_for(key):
    key=f"verify_{key}"
    return key,st.text_input("🔒 Tu contraseña para confirmar",type="password",key=key,help="Se solicita en cada modificación de registros existentes.")
def authenticate(c,auth):
    key,password=auth
    db.require_password(c,uid,password)
def protected_call(fn,auth,*args):
    key,password=auth
    with db.tx() as c: db.require_password(c,uid,password)
    result=fn(*args)
    st.session_state.setdefault("_clear_passwords",[]).append(key)
    return result
def number(label,min_value=0.,value=0.,step=None,format=None,key=None,integer=False):
    """Campos de teclado, sin botones +/-; admite coma o punto decimal."""
    display=f"{value:.12g}"
    if key=="sale_discount":
        st.session_state.setdefault(key,display)
        raw=st.text_input(label,key=key,placeholder="Escribe un número")
    else:
        raw=st.text_input(label,display,key=key,placeholder="Escribe un número")
    try:
        n=float(raw.strip().replace(",","."))
        if not math.isfinite(n) or n<min_value or (integer and n!=int(n)): raise ValueError
        return int(n) if integer else n
    except (ValueError,OverflowError):
        st.caption("⚠️ Escribe un número válido"+(" entero." if integer else "."))
        return float("nan")
def split_cash_transfer(total,key):
    """Escribe el efectivo y calcula la transferencia exacta en céntimos."""
    if not isinstance(total,int) or total<2:
        st.caption("Añade un importe suficiente para dividir el pago entre ambos medios.")
        return None,False
    with st.container(border=True):
        st.markdown("**Distribución del pago**")
        a,b=st.columns(2)
        with a: cash=number(f"Efectivo ({currency})",value=(total//2)/100,key=f"mix_{key}_{total}")
        valid=math.isfinite(cash) and 0<db.cents(cash)<total
        remainder=total-db.cents(cash) if valid else None
        b.metric("Transferencia",money(remainder) if valid else "—")
        if valid: st.caption(f"Total verificado: {money(total)} · La transferencia se calcula automáticamente.")
        else: st.warning("El efectivo debe ser mayor que cero y menor que el total.")
        return ({"Efectivo":db.cents(cash),"Transferencia":remainder} if valid else None),valid

def unit_options(base):
    return {"ml":["L","ml"],"g":["kg","g"],"u":["u"]}[base]
def human_stock(x):
    unit=x["unit"]
    preferred=unit_options(unit)[0] if x["stock"]>=1000 else unit
    f=db.UNITS[preferred][1]
    return f"{format_qty(x['stock']/f)} {ux.unit_text(preferred)}"
def format_qty(q): return f"{q:,.6f}".rstrip("0").rstrip(".")
def unit_cost(x,unit):
    return f"{currency} {format_qty(x['avg_cost']*db.UNITS[unit][1])} por {ux.rate_text(unit)}"
def cost_description(x):
    return " · ".join(unit_cost(x,u) for u in unit_options(x["unit"]))
def clear_auth(auth):
    st.session_state.setdefault("_clear_passwords",[]).append(auth[0])
def refresh(): st.rerun()
def rerun_if(ok):
    if ok: refresh()
def image(file):
    if file is None: return None
    try:
        im=Image.open(file); im.thumbnail((600,600)); im=im.convert("RGB")
        b=io.BytesIO(); im.save(b,format="JPEG",quality=85); return b.getvalue()
    except Exception: raise ValueError("Imagen inválida. Usa JPG o PNG.")
def logo_image(file):
    if file is None: return None
    try:
        im=Image.open(file); im.thumbnail((600,600))
        buffer=io.BytesIO(); im.convert("RGBA").save(buffer,format="PNG"); return buffer.getvalue()
    except Exception: raise ValueError("Logo inválido. Usa JPG o PNG.")
def image_preview(blob):
    if blob: st.image(blob,width=100)
def df(q,args=()): return pd.DataFrame(db.rows(q,args))
def table(data):
    if isinstance(data,list): data=pd.DataFrame(data)
    st.dataframe(ux.display_table(data),width="stretch",hide_index=True)
def pick(label,items,key=None,format_func=lambda r:r["name"]):
    if not items: return None
    by_id={r["id"]:r for r in items}
    selected=st.selectbox(label,list(by_id),format_func=lambda i:format_func(by_id[i]),key=key)
    return by_id[selected]
def money(n): return f"{currency} {n/100:,.2f}"
def cash_columns(data,cols):
    data=data.copy()
    for col in cols:
        if col in data: data[col]=data[col]/100
    return data
def excel(sheets):
    out=io.BytesIO()
    with pd.ExcelWriter(out,engine="openpyxl") as writer:
        for n,d in sheets.items():
            d.to_excel(writer,sheet_name=n[:31],index=False)
            sheet=writer.sheets[n[:31]]
            sheet.freeze_panes="A2"
            for column in sheet.columns:
                for cell in column:
                    if cell.data_type=="f": cell.data_type="s"
                sheet.column_dimensions[column[0].column_letter].width=min(50,max(13,max(len(str(cell.value or "")) for cell in column)+3))
    return out.getvalue()
def download_excel(label,sheets,key):
    st.download_button(label,excel(sheets),file_name=key+".xlsx",mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",key=key)
def pdf_ticket(s):
    sale=db.one("SELECT * FROM sales WHERE id=?",(s,))
    items=db.rows("SELECT * FROM sale_items WHERE sale_id=?",(s,))
    b=io.BytesIO(); height=195+24*len(items)+(50 if brand["logo"] else 0); p=canvas.Canvas(b,pagesize=(260,height))
    y=height-24
    if brand["logo"]:
        p.drawImage(ImageReader(io.BytesIO(brand["logo"])),10,y-40,width=90,height=40,preserveAspectRatio=True,anchor="c",mask="auto"); y-=48
    p.setFont("Helvetica-Bold",13); p.drawString(12,y,business[:32]); y-=17
    p.setFont("Helvetica",9); p.drawString(12,y,f"COMPROBANTE INTERNO #{s:06d}"); y-=14
    p.drawString(12,y,sale["date"]); y-=14
    for i in items:
        p.drawString(12,y,i["label"][:45]); y-=12
        p.drawString(12,y,f'{i["qty"]} x {money(i["unit_price"])}'); p.drawRightString(248,y,money(i["qty"]*i["unit_price"])); y-=12
    if sale.get("discount"): p.drawString(12,y,f"Descuento: {money(sale['discount'])}"); y-=12
    y-=6; p.setFont("Helvetica-Bold",11); p.drawString(12,y,"TOTAL"); p.drawRightString(248,y,money(sale["total"])); y-=16
    p.setFont("Helvetica",9); p.drawString(12,y,sale["method"]+" / "+sale["status"]); y-=14; p.drawString(12,y,"No es un documento tributario."); p.save(); return b.getvalue()
if not db.one("SELECT id FROM users"):
    design.welcome_width()
    welcome.show(brand,aesthetic_fields,logo_image,contrast,run)
if "user" not in st.session_state:
    privacy.lock()
    design.compact_login()
    if brand["logo"]: st.image(brand["logo"],width=160)
    st.title(settings.get("name","Small Business ERP"))
    st.caption("Administración del local · Los vendedores acceden por el enlace de la jornada.")
    with st.form("login"):
        u=st.text_input("Correo o usuario"); p=st.text_input("Contraseña",type="password")
        if st.form_submit_button("Iniciar sesión",type="primary"):
            user=db.login(u,p)
            if user and user["role"]=="Admin": st.session_state.user=user; st.session_state["last_activity"]=time.time(); refresh()
            else: st.error("Credenciales incorrectas o acceso temporalmente bloqueado.")
    st.caption("¿No puedes acceder? Solicita ayuda al administrador del negocio.")
    st.stop()
if time.time()-st.session_state.get("last_activity",time.time())>3600:
    st.session_state.clear(); refresh()
st.session_state["last_activity"]=time.time()
user=db.one("SELECT id,username,role,active,employee_id FROM users WHERE id=?",(st.session_state.user["id"],))
if not user or not user["active"] or user["role"]!="Admin":
    st.session_state.clear(); refresh()
uid=user["id"]; role=user["role"]; admin=role=="Admin"; manager=admin
settings={r["key"]:r["value"] for r in db.rows("SELECT * FROM settings")}
currency=settings.get("currency","$"); business=settings.get("name","Negocio de demostración")
if brand["logo"]: st.sidebar.image(brand["logo"],width=140)
st.sidebar.title(business)
st.sidebar.caption(f'{user["username"]} · '+('Administrador' if admin else 'Vendedor'))
if settings.get('branch_name'): st.sidebar.caption(settings['branch_name'])
pages=["Inicio","Punto de venta","Caja y ventas","Pedidos","Empleados y usuarios","Insumos","Productos y recetas","Compras","Proveedores","Producción","Planificación","Cierre de inventario","Resumen del negocio","Finanzas","Reportes","Clientes","Configuración"]
if st.session_state.get("nav_page") not in pages: st.session_state["nav_page"]=pages[0]
page=st.sidebar.radio("Navegación",pages,label_visibility="collapsed",key="nav_page")
def go_to(target,subview=None):
    if target in pages:
        st.session_state["nav_page"]=target
        if subview and target=="Insumos": st.session_state["inventory_view"]=subview
        if subview and target=="Productos y recetas": st.session_state["recipe_view"]=subview
def shortcut(label,target,key,subview=None):
    st.button(label,key=key,on_click=go_to,args=(target,subview),width="stretch")
if page not in pages or not admin: st.stop()
if page not in ("Insumos","Cierre de inventario"): privacy.lock()
with st.sidebar.expander("¿Necesitas ayuda?"):
    st.caption("En Inicio abre la jornada y comparte el enlace. El equipo marca entrada y salida desde el celular. Revisa la asistencia y cierra en Caja y ventas.")
if st.sidebar.button("Cerrar sesión",width="stretch"):
    if st.session_state.get("cart"):
        st.session_state["logout_confirm"]=True
    else: st.session_state.clear(); refresh()
if st.session_state.get("logout_confirm"):
    privacy.lock()
    st.warning("Hay una venta sin confirmar en el carrito. Si cierras sesión se perderá ese pedido.")
    a,b=st.columns(2)
    if a.button("Continuar trabajando"): st.session_state.pop("logout_confirm",None); refresh()
    if b.button("Salir sin guardar el carrito"): st.session_state.clear(); refresh()
    st.stop()
if page!="Inicio": st.title(page)
ux.guide(page)
if flash:=st.session_state.pop("flash",None): st.success(flash)
# No cargar BLOB ni catálogos en páginas donde no se usan.
ingredients=db.rows("SELECT "+("id,name,category,unit,stock,avg_cost,min_stock,active,kind,pack_name,pack_size")+" FROM ingredients WHERE active=1 ORDER BY name") if page in ("Insumos","Productos y recetas","Compras","Cierre de inventario","Producción","Resumen del negocio","Reportes") else []
products=db.rows("SELECT "+("*" if page=="Productos y recetas" else "id,name,category,active")+" FROM products ORDER BY name") if page in ("Punto de venta","Productos y recetas") else []
shift=jornada.active()
if page=="Inicio":
    panel.home(uid,settings,business,currency,number,run,shortcut)
elif page=="Punto de venta":
    st.caption("Elige producto, tamaño y variante. Revisa el carrito antes de confirmar el cobro.")
    if not shift or shift["deadline"]<=db.now():
        st.warning("Necesitas una jornada abierta para vender.")
        shortcut("Revisar jornada","Inicio","jump_home")
        st.stop()
    if st.session_state.get("pos_shift")!=shift["id"]:
        st.session_state["pos_shift"]=shift["id"]
        st.session_state.pop("cart",None)
        st.session_state.pop("token",None)
        st.session_state.pop("current_sale",None)
    if "cart" not in st.session_state: st.session_state.cart={}
    if "token" not in st.session_state: st.session_state.token=uuid.uuid4().hex
    ctl.list_pauses(uid,"venta",shift["id"],run)
    cart=st.session_state.cart
    if not cart and st.session_state.get("current_sale"):
        if st.button("Salir del borrador y conservar la copia en pausa"): ctl.reset_sale(); refresh()
    left,right=st.columns([3,2])
    with left:
        st.subheader("1. Elige un producto")
        active=[p for p in products if p["active"]]
        cats=["Todas"]+sorted({p["category"] for p in active})
        cat=st.selectbox("Categoría",cats)
        query=st.text_input("Buscar producto",placeholder="Nombre del producto")
        visible=[p for p in active if (cat=="Todas" or p["category"]==cat) and query.casefold() in p["name"].casefold()]
        if not visible:
            st.info("No encontramos productos con esa búsqueda." if active else ("Primero registra productos y recetas." if admin else "No hay productos disponibles. Avisa al administrador."))
            if admin and not active: shortcut("Crear producto y receta","Productos y recetas","empty_pos_recipe","Ingresar receta")
        shown=ux.paginate(visible,"pos_cards")
        for start in range(0,len(shown),3):
            for col,p in zip(st.columns(3),shown[start:start+3]):
                with col:
                    with st.container(border=True):
                        image_preview(db.one("SELECT image FROM products WHERE id=?",(p["id"],))["image"])
                        if st.button(p["name"],key=f"product{p['id']}",width="stretch"): st.session_state.selected=p["id"]
        chosen=next((p for p in visible if p["id"]==st.session_state.get("selected")),None)
        if chosen:
            v=db.rows("SELECT * FROM variants WHERE product_id=? AND active=1 ORDER BY size,flavor",(chosen["id"],))
            if v:
                st.subheader("2. "+chosen["name"])
                a,b=st.columns(2)
                size=a.radio("Tamaño",list(dict.fromkeys(x["size"] for x in v)),horizontal=True,key=f"size{chosen['id']}")
                flavors=[x["flavor"] for x in v if x["size"]==size]
                flavor=b.radio("Variante",flavors,horizontal=True,key=f"flavor{chosen['id']}{size}")
                variant=next(x for x in v if x["size"]==size and x["flavor"]==flavor)
                av=db.available(variant["id"]); st.caption((f"Disponibles según receta: {av}" if admin else ("Disponible" if av>0 else "Agotado"))+" · "+money(variant["price"]))
                qty=number("Cantidad (unidades)",min_value=1,value=1,key="posqty",integer=True)
                if st.button("Añadir al carrito",type="primary",disabled=not math.isfinite(qty) or av<qty+cart.get(variant["id"],0)):
                    cart[variant["id"]]=cart.get(variant["id"],0)+qty; refresh()
            else: st.info("Este producto no tiene variantes activas.")
    with right:
        st.subheader("3. Carrito y cobro")
        if not cart: st.caption("Añade un producto para comenzar.")
        if admin and not cart and not st.session_state.get("current_sale"):
            previous=db.one("SELECT id FROM sales WHERE user_id=? AND status='OK' ORDER BY id DESC LIMIT 1",(uid,))
            if previous and st.button("Repetir última venta"):
                lines=db.rows("SELECT variant_id,qty FROM sale_items WHERE sale_id=?",(previous["id"],))
                st.session_state.cart={x["variant_id"]:x["qty"] for x in lines}
                refresh()
        total=0; invalid=False
        for v,q in list(cart.items()):
            x=db.one("SELECT v.*,p.name,p.active AS product_active FROM variants v JOIN products p ON p.id=v.product_id WHERE v.id=?",(v,))
            if not x: invalid=True; continue
            if not x["active"] or not x["product_active"]: invalid=True
            a,b,c=st.columns([4,1,1]); a.write(f"**{x['name']}** · {x['size']} · {x['flavor']} × {q}"); a.caption(money(x["price"]*q))
            if b.button("−",key=f"minus{v}"):
                if q==1: del cart[v]
                else: cart[v]-=1
                refresh()
            if c.button("×",key=f"remove{v}"): del cart[v]; refresh()
            total+=x["price"]*q
        if cart:
            with st.expander("Opciones del pedido · descuento y cliente"):
                discount=number(f"Descuento ({currency})",value=0,key="sale_discount")
                customers=[{"id":None,"name":"Sin cliente"}]+db.rows("SELECT id,name FROM customers WHERE active=1 ORDER BY name")
                customer=pick("Cliente (opcional)",customers,"pos_customer")
                pending=st.checkbox("Pedido pendiente de entregar",key="pos_pending")
            ctl.pause_sale(uid,shift["id"],cart,discount,customer["id"],pending,run)
            valid_discount=math.isfinite(discount) and db.cents(discount)<=total
            payable=total-db.cents(discount) if valid_discount else total
            st.metric("TOTAL A COBRAR",money(payable))
            if not valid_discount: st.warning("El descuento no puede superar el total del carrito.")
            method=st.radio("Medio de pago",list(db.PAY_OPTIONS)+["Mixto"],horizontal=True)
            payments=None; payment_ok=True
            if method==db.CASH_TRANSFER:
                payments,payment_ok=split_cash_transfer(payable,"sale")
            elif method=="Mixto":
                selected=st.multiselect("Medios utilizados",list(db.PAY),default=["Efectivo","Billetera digital"])
                payments={}
                for m in selected:
                    val=number(f"{m} ({currency})",key=f"split_{m}")
                    if not math.isfinite(val): payment_ok=False
                    elif val>0: payments[m]=db.cents(val)
                payment_ok=payment_ok and bool(payments) and sum(payments.values())==payable
                st.caption("Los pagos deben sumar "+money(payable))
            elif method=="Efectivo":
                tender=number(f"Efectivo recibido ({currency})",value=payable/100,key=f"cash_received_{payable}")
                payment_ok=math.isfinite(tender) and db.cents(tender)>=payable
                st.caption("Vuelto: "+money(db.cents(tender)-payable) if payment_ok else "El efectivo recibido es insuficiente.")
            if method not in ("Efectivo","Mixto"): st.caption("Comprueba que el cliente realizó el pago antes de confirmar.")
            if st.button("CONFIRMAR VENTA",type="primary",width="stretch",disabled=not cart or invalid or not valid_discount or not payment_ok):
                ok,s=run(db.sale,cart,method,uid,st.session_state.token,discount,payments,customer["id"],pending,total,draft=st.session_state.get("current_sale"),expected_shift=shift["id"],msg="Venta registrada correctamente. Ya puedes atender al siguiente cliente.")
                if ok:
                    ctl.reset_sale();st.session_state.last_sale=s
                    refresh()
            if st.button("Vaciar carrito",disabled=not cart):
                ctl.reset_sale();refresh()
            if st.session_state.get("current_sale"): st.caption("Vaciar deja la copia original en pausa. Descártala en la lista si ya no se necesita.")
        if admin and st.session_state.get("last_sale"):
            s=st.session_state.last_sale; st.success(f"Última venta: #{s:06d}"); st.download_button("Comprobante PDF",pdf_ticket(s),f"venta_{s:06d}.pdf","application/pdf")
elif page=="Insumos":
    view=st.radio("Acción",["Ver inventario","Ingresar insumo","Editar / ajustar","Importar Excel"],horizontal=True,label_visibility="collapsed",key="inventory_view")
    if view not in ("Ver inventario","Editar / ajustar"): privacy.lock()
    if view=="Ver inventario":
        access=privacy.guard(user,"inventory")
        a,b,c=st.columns(3)
        a.metric("Insumos activos",len(ingredients))
        b.metric("Stock bajo",sum(x["stock"]<=x["min_stock"] for x in ingredients))
        total_visible=access in (privacy.ALL,privacy.TOTAL)
        c.metric("Valor total del inventario",money(privacy.amount(ingredients)) if total_visible else currency+" "+privacy.MASK)
        privacy.controls(user,"inventory",access)
        query=st.text_input("Buscar insumo",placeholder="Ej. Material base")
        visible=[x for x in ingredients if query.casefold() in (x["name"]+" "+(x["category"] or "")).casefold()]
        only_low=st.checkbox("Mostrar solo insumos con stock bajo")
        if only_low: visible=[x for x in visible if x["stock"]<=x["min_stock"]]
        shown=ux.paginate(visible,"inventory_cards")
        for start in range(0,len(shown),3):
            for col,x in zip(st.columns(3),shown[start:start+3]):
                with col:
                    with st.container(border=True):
                        image_preview(db.one("SELECT image FROM ingredients WHERE id=?",(x["id"],))["image"])
                        st.subheader(x["name"],anchor=False)
                        privacy.item_display(user,"inventory",access,x,human_stock(x),cost_description,money,currency)
                        if x["pack_size"]: st.caption(f"Presentación: {x['pack_name']} de {ux.net_text(x['unit'],x['pack_size'])}")
                        if x["stock"]<=x["min_stock"]: st.warning("Stock bajo")
        if not visible:
            st.info("No encontramos insumos con esa búsqueda." if ingredients else "Tu inventario está vacío. Añade primero los insumos que ya tienes.")
            if not ingredients:
                shortcut("Registrar primer insumo","Insumos","empty_ingredient_add","Ingresar insumo")
    elif view=="Ingresar insumo":
        st.subheader("Nuevo insumo")
        st.caption("Si ya tienes existencias, escribe la cantidad que realmente hay. Si aún no tienes, escribe 0.")
        st.caption("Escribe los valores con el teclado. Se admite coma o punto decimal.")
        kind=st.selectbox("Tipo de insumo",["Materia prima","Semielaborado","Producto terminado","Empaque"],key="new_kind")
        mode=st.radio("Forma de medir la compra",["Cantidad directa","Contenedores"],horizontal=True,key="new_mode",help="Contenedores: tarros, botellas o bolsas con contenido medido en volumen o peso.")
        is_pack=mode=="Contenedores"
        opts=["L","ml","kg","g"] if is_pack else ["u","L","ml","kg","g"] if kind=="Empaque" else ["L","ml","kg","g","u"]
        unit=st.selectbox("Unidad del contenido" if is_pack else "Unidad de compra",opts,format_func=lambda u:ux.UNIT_NAMES[u],key="new_ingredient_unit_"+kind+"_"+mode)
        n=st.text_input("Nombre del insumo",key="new_name",placeholder="Ej. Material base o envase estándar")
        cat=st.text_input("Categoría",key="new_category",placeholder="Ej. Lácteos o Empaques")
        pack=None
        if is_pack:
            pack_name=st.text_input("Nombre del contenedor",value="Tarro",key="new_pack_name",placeholder="Ej. Tarro, botella o bolsa")
            a,b=st.columns(2)
            with a: q=number("Número de contenedores",key="new_pack_count",integer=True)
            with b: content=number(f"Contenido por contenedor ({ux.unit_text(unit)})",key=f"new_pack_size_{unit}")
            cost=number(f"Costo por contenedor ({currency})",key="new_pack_price")
            minimum=number("Alerta mínima (equivalente en contenedores)",key="new_pack_min")
            pack={"name":pack_name,"content":content}
            try:
                base,net,base_cost,_,_=db.container_values(q,content,unit,cost,minimum)
                st.success(f"Contenido neto: {ux.net_text(base,net)} · Valor inicial: {currency} {q*cost:.2f}")
                st.caption(f"Costo neto: {currency} {base_cost*1000:.6g} por {'L' if base=='ml' else 'kg'} · {currency} {base_cost:.6g} por {base}. Las recetas usarán el contenido, no el envase.")
            except ValueError: st.caption("Indica cuánto contiene cada contenedor para calcular el total.")
        else:
            a,b=st.columns(2)
            with a: q=number(f"Cantidad inicial ({ux.unit_text(unit)})",key=f"new_q_{unit}")
            with b: cost=number(f"Costo unitario ({currency} por {ux.rate_text(unit)})",key=f"new_cost_{unit}")
            minimum=number(f"Alerta de stock mínimo ({ux.unit_text(unit)})",key=f"new_min_{unit}")
            st.caption("Ejemplo: 100 envases a $ 0,35 cada uno: selecciona Unidades, cantidad 100 y costo 0,35.")
        f=st.file_uploader("Imagen (opcional)",type=["png","jpg","jpeg"],key="new_i_image")
        if st.button("INGRESAR INSUMO",type="primary"):
            try:
                ok,_=run(db.add_ingredient,n,cat,unit,q,cost,minimum,image(f),uid,kind,pack,msg="Insumo registrado. Puedes ingresar otro o volver al inventario.")
                if ok:
                    st.session_state.setdefault("_clear_passwords",[]).extend(["new_name","new_category","new_i_image",f"new_q_{unit}",f"new_cost_{unit}",f"new_min_{unit}","new_pack_count","new_pack_price","new_pack_min"])
                    refresh()
            except ValueError as e: st.error(str(e))
    elif view=="Editar / ajustar":
        all_i=db.rows("SELECT * FROM ingredients ORDER BY name")
        i=pick("Seleccionar insumo",all_i,"edit_i",lambda r:f"{r['name']}"+("" if r["active"] else " (archivado)"))
        if i:
            edit_area=f"edit:{i['id']}"
            access=privacy.guard(user,edit_area)
            if access: privacy.controls(user,edit_area,access)
            with st.container(border=True):
                privacy.item_display(user,edit_area,access,i,human_stock(i),cost_description,money,currency)
            action=st.radio("Qué deseas modificar",["Cantidad en stock","Datos y costo"],horizontal=True,key="ingredient_edit_action")
            unit=st.selectbox("Unidad para editar",unit_options(i["unit"]),format_func=lambda u:ux.UNIT_NAMES[u],key=f"edit_unit_{i['id']}")
            factor=db.UNITS[unit][1]
            if action=="Cantidad en stock":
                st.info("Escribe la cantidad total que queda físicamente, no la cantidad que quieres sumar. Si compraste insumos, registra una compra.")
                snapkey=f"stock_snapshot_{i['id']}_{unit}"
                old=st.session_state.setdefault(snapkey,i["stock"])
                if abs(old-i["stock"])>1e-6:
                    st.warning("El inventario cambió desde que abriste el formulario. Actualiza antes de continuar.")
                    if st.button("Actualizar conteo"):
                        st.session_state.pop(snapkey,None)
                        st.session_state.setdefault("_clear_passwords",[]).append(f"actual_{i['id']}_{unit}")
                        refresh()
                with st.form(f"adjust_{i['id']}_{unit}"):
                    st.caption(f"Stock al abrir: {old/factor:g} {ux.unit_text(unit)}")
                    actual=number(f"Nuevo stock físico ({ux.unit_text(unit)})",value=old/factor,key=f"actual_{i['id']}_{unit}")
                    reason=st.text_input("Motivo obligatorio",placeholder="Ej. corrección de conteo, merma")
                    auth=password_for(f"stock_{i['id']}_{unit}")
                    if st.form_submit_button("Confirmar ajuste",type="primary"):
                        ok,_=run(db.adjust_stock_authenticated,i["id"],actual,old,unit,reason,uid,auth[1])
                        if ok:
                            privacy.lock();clear_auth(auth); st.session_state.pop(snapkey,None)
                            st.session_state.setdefault("_clear_passwords",[]).append(f"actual_{i['id']}_{unit}")
                            refresh()
            else:
                correction=st.checkbox("Corregir costo unitario (no registra compra)",key=f"correct_cost_{i['id']}")
                with st.form(f"edit_i_{i['id']}_{unit}_{correction}"):
                    n=st.text_input("Nombre",i["name"]); cat=st.text_input("Categoría",i["category"] or "")
                    kinds=["Materia prima","Semielaborado","Producto terminado","Empaque"]
                    kind=st.selectbox("Tipo",kinds,index=kinds.index(i["kind"]) if i["kind"] in kinds else 0)
                    m=number(f"Alerta de stock mínimo ({ux.unit_text(unit)})",value=i["min_stock"]/factor)
                    active=st.checkbox("Activo",bool(i["active"])); f=st.file_uploader("Reemplazar imagen",type=["jpg","png","jpeg"])
                    # No se precarga el precio guardado en un campo editable, ni siquiera oculto.
                    price_key=f"replacement_cost_{i['id']}_{unit}"
                    raw_price=st.text_input(f"Nuevo costo ({currency} por {ux.rate_text(unit)})",placeholder="Escribe el costo nuevo",key=price_key) if correction else ""
                    price=None
                    reason=st.text_input("Motivo de corrección de costo") if correction else ""
                    auth=password_for(f"ingredient_{i['id']}_{unit}")
                    if st.form_submit_button("Guardar cambios",type="primary"):
                        try:
                            if correction:
                                try: price=db.nonnegative(raw_price.strip().replace(",","."))
                                except (ValueError,OverflowError): raise ValueError("Escribe un costo válido mayor o igual a cero.")
                            ok,_=run(db.edit_ingredient_authenticated,i["id"],n,cat,m,unit,active,image(f) if f else i["image"],price,reason,uid,auth[1],kind)
                            if ok:
                                privacy.lock();clear_auth(auth)
                                st.session_state.setdefault("_clear_passwords",[]).append(price_key)
                                refresh()
                        except ValueError as e: st.error(str(e))
        else:
            privacy.lock()
            st.info("Primero registra un insumo.")
    else:
        example=pd.DataFrame([{"nombre":"Material base","categoria":"Materiales","unidad":"L","cantidad":20,"costo_unitario":4,"minimo":5},{"nombre":"Envase estándar","categoria":"Empaques","unidad":"unidades","cantidad":100,"costo_unitario":0.35,"minimo":20}])
        download_excel("Descargar plantilla",{"Insumos":example},"plantilla_insumos")
        f=st.file_uploader("Importar plantilla (filas nuevas)",type=["xlsx"])
        if f and st.button("Importar insumos"):
            try:
                data=pd.read_excel(f).fillna(""); staged=[]
                for _,r in data.iterrows():
                    base,factor=db.UNITS[db.normalize_unit(r["unidad"])]; staged.append((db.required(r["nombre"]),str(r["categoria"]),base,db.nonnegative(r["cantidad"])*factor,db.nonnegative(r["costo_unitario"])/factor,db.nonnegative(r["minimo"])*factor))
                with db.tx() as c:
                    for n,cat,base,q,cost,m in staged:
                        i=c.execute("INSERT INTO ingredients(name,category,unit,stock,avg_cost,min_stock) VALUES(?,?,?,?,?,?)",(n,cat,base,q,cost,m)).lastrowid
                        if q: db.movement(c,i,q,cost,"Inicial","Importación",uid)
                    db.audit(c,uid,"Importación insumos",len(staged))
                st.success("Importados."); refresh()
            except Exception as e: st.error(f"No se importó ninguna fila: {e}")
elif page=="Productos y recetas":
    if not ingredients:
        st.info("Antes de crear una receta, registra los ingredientes y empaques que utilizarás.")
        shortcut("Registrar primer insumo","Insumos","empty_recipe_ing","Ingresar insumo")
        st.stop()
    view=st.radio("Acción",["Ingresar receta","Editar producto / receta","Importar recetas"],horizontal=True,label_visibility="collapsed",key="recipe_view")
    labels={i["id"]:f"{i['name']} ({ux.unit_text(i['unit'])})" for i in ingredients}
    costs={i["id"]:i["avg_cost"] for i in ingredients}
    def recipe_editor(key,initial=None):
        initial=initial or {}
        selected=st.multiselect("Insumos utilizados",list(labels),default=[i for i in initial if i in labels],format_func=lambda i:labels[i],key=f"select_{key}",placeholder="Selecciona los insumos de esta receta")
        result={}
        for i in selected:
            obj=next(x for x in ingredients if x["id"]==i)
            a,b,c=st.columns([2,1,2])
            with a: st.write(f"**{obj['name']}**"); st.caption(cost_description(obj))
            with b: u=st.selectbox("Unidad",unit_options(obj["unit"]),format_func=lambda u:ux.UNIT_NAMES[u],index=unit_options(obj["unit"]).index(obj["unit"]),key=f"unit_{key}_{i}")
            f=db.UNITS[u][1]
            with c: q=number(f"Cantidad ({ux.unit_text(u)})",value=initial.get(i,0)/f,key=f"qty_{key}_{i}_{u}")
            if not math.isfinite(q) or q>0: result[i]=q*f
        total=sum(costs[i]*q for i,q in result.items())
        st.caption(f"Costo de preparación: {currency} {total:.4f}" if math.isfinite(total) else "Corrige las cantidades.")
        return result
    if view=="Ingresar receta":
        st.subheader("1. Producto")
        a,b=st.columns(2)
        name=a.text_input("Nombre principal",placeholder="Ej. Producto preparado"); category=b.text_input("Categoría","Productos")
        with st.expander("Imagen y descripción (opcional)"):
            desc=st.text_area("Descripción"); f=st.file_uploader("Imagen del producto",type=["jpg","jpeg","png"])
        st.subheader("2. Tamaños y variantes")
        st.caption("Escribe varios separados por coma, por ejemplo: Pequeño, Estándar. Si no tiene tamaños o variantes, escribe Único o Clásico.")
        a,b=st.columns(2)
        sizes_raw=a.text_input("Tamaños (separados por coma)","Estándar")
        flavors_raw=b.text_input("Variantes (separadas por coma)","Variante A")
        sizes=list(dict.fromkeys(x.strip() for x in sizes_raw.split(",") if x.strip()))
        flavors=list(dict.fromkeys(x.strip() for x in flavors_raw.split(",") if x.strip()))
        if len(sizes)*len(flavors)>100: st.error("Máximo 100 combinaciones por operación."); st.stop()
        st.subheader("3. Recetas y precios")
        st.caption("Para cada combinación indica el precio que paga el cliente y la cantidad de cada insumo necesaria para preparar UNA porción.")
        mode=st.radio("Cómo configurar",["Receta por combinación","Base común por tamaño + variantes"],horizontal=True)
        variants=[]
        if mode=="Receta por combinación":
            for size in sizes:
                for flavor in flavors:
                    with st.expander(f"{size} · {flavor}",expanded=True if len(sizes)*len(flavors)==1 else False):
                        price=number(f"Precio de venta ({currency})",key=f"price_direct_{size}_{flavor}")
                        recipe=recipe_editor(f"direct_{size}_{flavor}")
                        variants.append((size,flavor,price,recipe))
        else:
            st.caption("La receta base se utiliza en todas las variantes del mismo tamaño. Los extras se suman a esa base.")
            base={}; extra={}; prices={}; surcharge={}
            for size in sizes:
                with st.expander(f"Base · {size}",expanded=len(sizes)==1):
                    prices[size]=number(f"Precio base ({currency})",key=f"price_{size}")
                    base[size]=recipe_editor(f"base_{size}")
            for flavor in flavors:
                with st.expander(f"Variante · {flavor}"):
                    surcharge[flavor]=number(f"Recargo ({currency})",key=f"extra_{flavor}")
                    for size in sizes:
                        st.caption(size); extra[size,flavor]=recipe_editor(f"fl_{size}_{flavor}")
            for size in sizes:
                for flavor in flavors:
                    r=base[size].copy()
                    for i,q in extra[size,flavor].items(): r[i]=r.get(i,0)+q
                    variants.append((size,flavor,prices[size]+surcharge[flavor],r))
        if variants:
            st.subheader("4. Revisa antes de guardar")
            table([{"Tamaño":size,"Variante":fl,"Precio "+currency:price,"Costo "+currency:round(sum(costs[i]*q for i,q in r.items()),4),"Insumos":len(r)} for size,fl,price,r in variants])
        if st.button("INGRESAR RECETA",type="primary",disabled=not variants):
            try: rerun_if(run(db.create_product,name,category,desc,image(f),variants,uid)[0])
            except ValueError as e: st.error(str(e))
    elif view=="Editar producto / receta":
        p=pick("Elegir producto",products,"editp")
        if p:
            with st.form(f"product_{p['id']}"):
                n=st.text_input("Nombre",p["name"]); cat=st.text_input("Categoría",p["category"]); desc=st.text_area("Descripción",p["description"] or ""); active=st.checkbox("Activo",bool(p["active"])); f2=st.file_uploader("Nueva imagen",type=["jpg","jpeg","png"])
                auth=password_for(f"product_{p['id']}")
                if st.form_submit_button("Actualizar producto"):
                    try: rerun_if(run(execute,"UPDATE products SET name=?,category=?,description=?,active=?,image=? WHERE id=?",(db.required(n),db.required(cat),desc,int(active),image(f2) if f2 else p["image"],p["id"]),action="Editar producto",auth=auth)[0])
                    except ValueError as e: st.error(str(e))
            vs=db.rows("SELECT * FROM variants WHERE product_id=?",(p["id"],))
            v=pick("Variante a editar o copiar",vs,"editv",lambda x:f"{x['size']} / {x['flavor']} ({'activa' if x['active'] else 'archivada'})")
            initial={x["ingredient_id"]:x["qty"] for x in db.rows("SELECT * FROM recipes WHERE variant_id=?",(v["id"],))} if v else {}
            if any(i not in labels for i in initial): st.warning("La receta contiene insumos archivados; reactívalos antes de editar.")
            mode=st.radio("Acción",["Editar existente","Nueva variante / copia"],horizontal=True)
            with st.container(border=True):
                tag=f"{p['id']}_{v['id'] if v else 0}_{mode}"
                s=st.text_input("Tamaño",v["size"] if v else "",key=f"edit_size_{tag}")
                fl=st.text_input("Variante",v["flavor"] if v else "",key=f"edit_flavor_{tag}")
                price=number(f"Precio de venta ({currency})",value=v["price"]/100 if v else 0.,key=f"edit_price_{tag}")
                rec=recipe_editor(f"edit_rec_{tag}",initial)
                with st.form(f"variant_auth_{tag}"):
                    auth=password_for(f"variant_{tag}")
                    if st.form_submit_button("Guardar variante",type="primary"):
                        try:
                            with db.tx() as c:
                                authenticate(c,auth)
                                if mode=="Editar existente" and v:
                                    if (s.strip(),fl.strip())!=(v["size"],v["flavor"]): raise ValueError("Para renombrar, crea una variante nueva y archiva la anterior.")
                                    if any(i not in labels for i in initial): raise ValueError("Reactiva los insumos archivados antes de guardar.")
                                elif any((x["size"],x["flavor"])==(s.strip(),fl.strip()) for x in vs): raise ValueError("La combinación ya existe.")
                                db.save_variant(c,p["id"],s,fl,price,rec); db.audit(c,uid,"Editar receta",p["name"])
                            clear_auth(auth); refresh()
                        except (ValueError,sqlite3.Error) as e: st.error(ux.friendly_error(e))
            if v:
                with st.form(f"archive_variant_{v['id']}"):
                    auth=password_for(f"archive_{v['id']}")
                    if st.form_submit_button("Archivar / reactivar variante"): rerun_if(run(execute,"UPDATE variants SET active=? WHERE id=?",(1-int(v["active"]),v["id"]),action="Estado variante",auth=auth)[0])
    else:
        st.caption("Una fila por insumo y combinación. La cantidad se expresa en la unidad base de inventario (g, ml o unidades). Los productos deben ser nuevos.")
        template=pd.DataFrame([{"producto":"Ejemplo","categoria":"Productos","tamano":"Estándar","variante":"Variante A","precio":10,"insumo":ingredients[0]["name"],"cantidad_base":100}])
        download_excel("Descargar plantilla de recetas",{"Recetas":template},"plantilla_recetas")
        f3=st.file_uploader("Archivo de recetas",type=["xlsx"],key="recipe_excel")
        if f3 and st.button("Importar productos y recetas"):
            try:
                frame=pd.read_excel(f3).fillna("")
                names={i["name"].casefold():i["id"] for i in ingredients}
                grouped={}
                for _,r in frame.iterrows():
                    n=db.required(r["producto"]); cat=db.required(r["categoria"]); size=db.required(r["tamano"]); flavor=db.required(r["variante"])
                    price=db.nonnegative(r["precio"]); i=names.get(str(r["insumo"]).strip().casefold())
                    if i is None: raise ValueError(f"Insumo no encontrado: {r['insumo']}")
                    product=grouped.setdefault(n,(cat,{}))
                    if product[0]!=cat: raise ValueError("Categoría incoherente.")
                    variant=product[1].setdefault((size,flavor),(price,{}))
                    if variant[0]!=price: raise ValueError("Precio incoherente para una variante.")
                    variant[1][i]=variant[1].get(i,0)+db.positive(r["cantidad_base"])
                if not grouped: raise ValueError("Archivo vacío.")
                with db.tx() as c:
                    for n,(cat,vs) in grouped.items():
                        p=c.execute("INSERT INTO products(name,category,description) VALUES(?,?,?)",(n,cat,"Importado")).lastrowid
                        for (size,flavor),(price,rec) in vs.items(): db.save_variant(c,p,size,flavor,price,rec)
                    db.audit(c,uid,"Importar productos",len(grouped))
                refresh()
            except Exception as e: st.error(f"No se importó ningún producto: {e}")
elif page=="Proveedores":
    with st.form("supplier"):
        name=st.text_input("Nombre"); contact=st.text_input("Contacto"); notes=st.text_area("Notas")
        if st.form_submit_button("Ingresar proveedor"): 
            try: rerun_if(run(execute,"INSERT INTO suppliers(name,contact,notes) VALUES(?,?,?)",(db.required(name),contact,notes),action="Alta proveedor")[0])
            except ValueError as e: st.error(str(e))
    suppliers=db.rows("SELECT * FROM suppliers ORDER BY name"); table(suppliers)
    sup=pick("Editar proveedor",suppliers)
    if sup:
        with st.form(f"sup_{sup['id']}"):
            n=st.text_input("Nombre",sup["name"]); contact=st.text_input("Contacto",sup["contact"] or ""); notes=st.text_area("Notas",sup["notes"] or "")
            auth=password_for(f"supplier_{sup['id']}")
            if st.form_submit_button("Actualizar proveedor"):
                try: rerun_if(run(execute,"UPDATE suppliers SET name=?,contact=?,notes=? WHERE id=?",(db.required(n),contact,notes,sup["id"]),action="Editar proveedor",auth=auth)[0])
                except ValueError as e: st.error(str(e))
elif page=="Compras":
    new,hist,changes=st.tabs(["Nueva compra","Historial","Anular o devolver"])
    with new:
        ctl.list_pauses(uid,"compra",None,run)
        st.session_state.setdefault("purchase_token",uuid.uuid4().hex)
        sup=pick("Proveedor",db.rows("SELECT * FROM suppliers ORDER BY name"),key="supplier_buy")
        if not sup:
            st.info("Para registrar una compra, primero añade el proveedor que te entregó los insumos.")
            shortcut("Registrar proveedor","Proveedores","empty_buy_supplier")
        if not ingredients:
            st.info("Primero registra los insumos que compras.")
            shortcut("Registrar insumo","Insumos","empty_buy_ing","Ingresar insumo")
        if "purchase_cart" not in st.session_state: st.session_state.purchase_cart=[]
        pc=st.session_state.purchase_cart
        previous=db.one("SELECT id FROM purchase_state WHERE supplier_id=? AND status='Vigente' ORDER BY id DESC LIMIT 1",(sup["id"],)) if sup else None
        if previous and not pc and not st.session_state.get("current_purchase") and st.button("Repetir última compra de este proveedor"):
            last=db.rows("SELECT i.id,i.name,i.unit,pi.qty,pi.pack_name,pi.pack_size,pi.pack_count FROM purchase_items pi JOIN ingredients i ON i.id=pi.ingredient_id WHERE pi.purchase_id=? AND i.active=1",(previous["id"],))
            for line in last:
                unit=unit_options(line["unit"])[0]; f=db.UNITS[unit][1]
                ref,_=op.purchase_reference(line["id"],sup["id"])
                pack=None
                if line["pack_size"]:
                    pack={"name":line["pack_name"],"count":line["pack_count"],"content":line["pack_size"],"unit":line["unit"],"price":ref*line["pack_size"]}
                pc.append({"id":line["id"],"name":line["name"],"unit":unit,"qty":line["qty"]/f,"price":ref*f,"expiry":None,"container":pack})
            refresh()
        i=pick("Insumo",ingredients,key="buyi")
        if i:
            recent=db.one("SELECT pi.pack_name,pi.pack_size FROM remaining_lines pi JOIN purchases p ON p.id=pi.purchase_id WHERE pi.remaining>0.000001 AND pi.ingredient_id=? AND p.supplier_id=? ORDER BY p.id DESC,pi.id DESC LIMIT 1",(i["id"],sup["id"])) if sup else None
            preferred=recent if recent else i
            modes=["Cantidad directa","Contenedores"] if i["unit"]!="u" else ["Cantidad directa"]
            mode=st.radio("Forma de compra",modes,index=1 if preferred["pack_size"] and len(modes)>1 else 0,horizontal=True,key=f"buy_mode_{i['id']}_{sup['id'] if sup else 0}")
            is_pack=mode=="Contenedores"
            opts=unit_options(i["unit"])
            unit=st.selectbox("Unidad del contenido" if is_pack else "Unidad",opts,index=opts.index(i["unit"]) if is_pack else 0,format_func=lambda u:ux.UNIT_NAMES[u],key=f"buy_unit_{i['id']}_{mode}")
            factor=db.UNITS[unit][1]
            base_price,origin=op.purchase_reference(i["id"],sup["id"] if sup else None)
            pack=None; valid=True
            if is_pack:
                pname=st.text_input("Nombre del contenedor",value=preferred["pack_name"] or "Tarro",key=f"buy_pack_name_{i['id']}")
                a,b=st.columns(2)
                with a: count=number("Número de contenedores",key=f"buy_count_{i['id']}",integer=True)
                with b: content=number(f"Contenido por contenedor ({ux.unit_text(unit)})",value=(preferred["pack_size"] or 0)/factor,key=f"buy_content_{i['id']}_{unit}")
                valid=math.isfinite(content) and content>0 and math.isfinite(count) and count>0 and bool(pname.strip())
                ref=base_price*factor*content if math.isfinite(content) and content>0 else 0
                st.metric(f"Costo sugerido por contenedor ({currency})",f"{ref:.6g}")
                st.caption(origin+" · convertido al contenido indicado.")
                changed=st.checkbox("El proveedor cambió el precio",key=f"new_pack_price_{i['id']}_{unit}_{sup['id'] if sup else 0}")
                price_pack=number(f"Nuevo costo por contenedor ({currency})",value=ref,key=f"buy_pack_cost_{i['id']}_{unit}_{sup['id'] if sup else 0}_{ref}") if changed else ref
                q=count*content
                price=price_pack/content if math.isfinite(content) and content>0 else float("nan")
                pack={"name":pname,"count":count,"content":content,"unit":unit,"price":price_pack}
                if valid and math.isfinite(price_pack): st.success(f"Contenido neto: {ux.net_text(i['unit'],q*factor)} · Subtotal: {currency} {count*price_pack:.2f}")
            else:
                a,b=st.columns(2)
                with a: q=number(f"Cantidad ({ux.unit_text(unit)})",key=f"buy_qty_{i['id']}_{unit}")
                ref=base_price*factor
                with b:
                    st.metric(f"Costo sugerido ({currency} por {ux.rate_text(unit)})",f"{ref:.6g}")
                    st.caption(origin)
                changed=st.checkbox("El proveedor cambió el precio",key=f"new_price_{i['id']}_{unit}_{sup['id'] if sup else 0}")
                price=number(f"Nuevo precio ({currency} por {ux.rate_text(unit)})",value=ref,key=f"buy_cost_{i['id']}_{unit}_{sup['id'] if sup else 0}_{ref}") if changed else ref
            st.caption(cost_description(i))
            if math.isfinite(q) and math.isfinite(price): st.caption(f"Subtotal: {money(db.cents(q*price))}")
            expiry=st.date_input("Vencimiento (opcional)",value=None)
            if st.button("Añadir insumo a compra",disabled=not valid or not math.isfinite(q) or not math.isfinite(price) or q<=0):
                pc.append({"id":i["id"],"name":i["name"],"unit":unit,"qty":q,"price":price,"expiry":str(expiry) if expiry else None,"container":pack}); refresh()
        for idx,x in enumerate(pc):
            a,b=st.columns([5,1])
            pack=x.get("container")
            if pack: a.write(f"{x['name']} — {pack['count']} × {pack['name']} de {pack['content']:g} {pack['unit']} · {ux.net_text(db.UNITS[x['unit']][0],x['qty']*db.UNITS[x['unit']][1])} · {currency} {pack['price']:g} por contenedor")
            else: a.write(f"{x['name']} — {x['qty']:g} {ux.unit_text(x['unit'])} × {currency} {x['price']:g} por {ux.rate_text(x['unit'])}")
            if b.button("Quitar",key=f"purchase_{idx}"): pc.pop(idx); refresh()
            ctl.edit_line(pc,idx,currency,number)
        purchase_total=sum(db.purchase_line_total(x) for x in pc)
        st.metric("Total compra",money(purchase_total))
        invoice=st.text_input("Comprobante / referencia",key="purchase_ref")
        doc=st.file_uploader("Adjuntar factura o comprobante (opcional)",type=["pdf","jpg","jpeg","png"],key="purchase_doc")
        attached=(doc.name,doc.type,doc.getvalue()) if doc else st.session_state.get("document")
        if attached and not doc:
            st.caption("Se conservará el adjunto del borrador · "+attached[0])
            if st.checkbox("Quitar el adjunto al guardar",key="drop_document"): attached=None
        if pc or st.session_state.get("current_purchase"):
            ctl.pause_buy(uid,sup,invoice,pc,attached,run)
            if st.button("Limpiar formulario",help="Las copias en pausa se conservan."):
                ctl.reset_purchase();refresh()
        st.caption("Si usaste dinero de la caja, márcalo aquí. Evita volver a ingresar la compra en Finanzas.")
        if "buy_paid" not in st.session_state:st.session_state.buy_paid=not bool(st.session_state.get("current_purchase"))
        paid=st.checkbox("Compra pagada",key="buy_paid")
        method=st.selectbox("Medio de pago de compra",db.PAY_OPTIONS,key="buy_payment_method",disabled=not paid)
        parts,valid=(split_cash_transfer(purchase_total,"purchase") if paid and method==db.CASH_TRANSFER else (None,True))
        drawer=shift["id"] if shift and paid and method in ("Efectivo",db.CASH_TRANSFER) and st.checkbox("El efectivo salió de la caja de ventas",key="cash_purchase") else None
        if not paid: st.caption("El medio definitivo se indicará al liquidar la compra.")
        with closing(db.connect()) as c:
            duplicate=db.previous_invoice(c,sup["id"] if sup else None,invoice)
        if duplicate:
            st.warning(f"Este proveedor ya tiene una compra con esa referencia · #{duplicate}. Comprueba el historial para evitar duplicarla.")
            allow=st.checkbox("Verifiqué que es otra recepción",key=f"allow_{duplicate}")
            valid=valid and allow
        if st.button("Confirmar recepción",type="primary",width="stretch",disabled=not sup or not pc or not valid,key="receive_"+st.session_state.purchase_token):
            ok,p=run(db.purchase,sup["id"],invoice,pc,paid,method if paid else "Otro",uid,attached,parts,drawer,st.session_state.get("current_purchase"),st.session_state.purchase_token,duplicate,msg="Compra registrada. Inventario actualizado.")
            if ok:
                ctl.reset_purchase()
                refresh()
    with changes:
        ctl.returns(uid,shift,run,money,number,table)
    with hist:
        d=df("SELECT p.id,p.date,s.name AS proveedor,p.invoice,p.total,p.net AS Vigente,p.status AS Estado,p.paid,p.method FROM purchase_state p LEFT JOIN suppliers s ON s.id=p.supplier_id ORDER BY p.id DESC LIMIT 200")
        table(cash_columns(d,["total","Vigente"]))
        details=df("SELECT pi.purchase_id,i.name,pi.qty,pi.remaining AS Cantidad_vigente,i.unit,pi.unit_cost,pi.total,pi.balance AS Vigente,pi.expiry,pi.pack_name AS contenedor,pi.pack_count AS contenedores,pi.pack_size AS contenido_base,pi.pack_price AS precio_contenedor FROM remaining_lines pi JOIN ingredients i ON i.id=pi.ingredient_id ORDER BY pi.id DESC LIMIT 500")
        table(cash_columns(details,["total","Vigente"]))
        st.subheader("Pagos y reintegros de compras")
        st.caption("Los importes negativos son reintegros recibidos. El historial conserva el importe original y el vigente.")
        purchase_parts=cash_columns(df("SELECT purchase_id,date,method,amount,action FROM supplier_flow WHERE purchase_id IN (SELECT id FROM purchases ORDER BY id DESC LIMIT 200) ORDER BY date DESC,method"),["amount"])
        table(purchase_parts)
        download_excel("Exportar compras",{"Compras":cash_columns(d,["total","Vigente"]),"Detalle":cash_columns(details,["total","Vigente"]),"Pagos":purchase_parts},"compras")
        attachments=db.rows("SELECT purchase_id AS id,filename AS name FROM purchase_attachments ORDER BY purchase_id DESC LIMIT 100")
        att=pick("Comprobante adjunto",attachments,"purchase_attachment")
        if att:
            doc=db.one("SELECT * FROM purchase_attachments WHERE purchase_id=?",(att["id"],))
            st.download_button("Descargar comprobante",doc["data"],doc["filename"],mime=doc["mime"])
        pending=db.rows("SELECT id,invoice,net AS total FROM purchase_state WHERE paid=0 AND status!='Anulada' ORDER BY id")
        due=pick("Compra pendiente de pago",pending,key="pending",format_func=lambda r:f"#{r['id']} · {r['invoice']} · {money(r['total'])}")
        if due:
            method=st.selectbox("Medio de liquidación",db.PAY_OPTIONS,key="settle_method")
            parts,valid=split_cash_transfer(due["total"],f"settle_{due['id']}") if method==db.CASH_TRANSFER else (None,True)
            draw=shift["id"] if shift and method in ("Efectivo",db.CASH_TRANSFER) and st.checkbox("Retirar el efectivo de caja para este pago",key="due_cash_"+str(due["id"])) else None
            with st.form(f"payment_{due['id']}"):
                auth=password_for(f"payment_{due['id']}")
                if st.form_submit_button("Registrar pago completo",disabled=not valid): rerun_if(run(protected_call,db.pay_purchase,auth,due["id"],method,uid,parts,draw,due["total"],msg="Compra liquidada correctamente.")[0])
        st.caption("Al pagar una compra pendiente, se liquida el saldo vigente después de las devoluciones.")
elif page=="Caja y ventas":
    if shift:
        blocked=ctl.before_close(uid,shift["id"],run,money)
        team=panel.present(shift["id"])
        c=db.connect()
        try:
            opening,received,spent,bought=db.drawer_parts(c,shift["id"])
            expected=opening+received-spent-bought
        finally: c.close()
        if team:
            st.warning("Antes del cierre faltan las salidas de "+", ".join(x["name"] for x in team)+".")
            shortcut("Revisar asistencia","Empleados y usuarios","check_team")
        a,b,d=st.columns(3)
        a.metric("Efectivo esperado",money(expected))
        with b: counted=number(f"Efectivo contado ({currency})",key=f'cash_{shift["id"]}')
        d.metric("Diferencia",money(db.cents(counted)-expected) if math.isfinite(counted) else "—")
        st.caption(f"Fondo {money(opening)}  +  ventas en efectivo {money(received)}  −  gastos {money(spent)}  {('−  compras netas ' if bought>=0 else '+  reintegros netos ')}{money(abs(bought))}" )
        with st.expander("Revisar cobros de la jornada por medio de pago"):
            table(cash_columns(df("""SELECT p.method AS Medio,SUM(p.amount) AS Cobrado FROM sale_payments p
                JOIN sales s ON s.id=p.sale_id WHERE s.shift_id=? AND s.status='OK' GROUP BY p.method""",(shift["id"],)),["Cobrado"]))
        note=st.text_input("Observación del cierre")
        if st.session_state.get("cart"):
            st.warning("Finaliza o vacía el carrito antes de cerrar la caja.")
            if shift["deadline"]<=db.now() and st.button("Vaciar el carrito local vencido"): ctl.reset_sale();refresh()
        ok=st.checkbox("He contado el efectivo y quiero desactivar el enlace del equipo.",key=f'end_{shift["id"]}')
        if st.button("Confirmar cierre de caja",type="primary",disabled=blocked or bool(team) or not ok or bool(st.session_state.get("cart")) or not math.isfinite(counted)):
            if run(db.close_shift,uid,counted,note,shift["id"],expected,msg="Jornada cerrada. El acceso móvil quedó desactivado.")[0]:
                try: backups.snapshot("close")
                except Exception: st.session_state.backup_warning="No se pudo crear el respaldo de cierre. Revisa el espacio libre."
                refresh()
    else:
        shortcut("Ir a Inicio para abrir la jornada","Inicio","open_from_cash")
    cond="" if manager else " WHERE user_id=?"; args=() if manager else (uid,)
    pg=number("Página de ventas (100 por página)",value=1,min_value=1,integer=True,key="sales_page")
    ss=db.rows("SELECT s.*,u.username AS Cuenta FROM sales s JOIN users u ON u.id=s.user_id"+cond+" ORDER BY s.id DESC LIMIT 100 OFFSET ?",(*args,(pg-1)*100 if math.isfinite(pg) else 0))
    st.subheader("Historial de ventas")
    table(cash_columns(pd.DataFrame(ss).drop(columns=["token"] if manager else ["token","cost"],errors="ignore"),["total","cost","discount"]))
    s=pick("Consultar venta",ss,"historysale",lambda x:f"#{x['id']:06d} · {money(x['total'])} · {x['status']}")
    if s:
        table(cash_columns(df("SELECT label,qty,unit_price"+(",cost" if manager else "")+" FROM sale_items WHERE sale_id=?",(s["id"],)),["unit_price","cost"]))
        table(cash_columns(df("SELECT method AS Medio,amount AS Cobrado FROM sale_payments WHERE sale_id=?",(s["id"],)),["Cobrado"]))
        st.download_button("Comprobante interno",pdf_ticket(s["id"]),f"venta_{s['id']}.pdf","application/pdf")
        if s["status"]=="OK" and shift and s["shift_id"]==shift["id"]:
            with st.expander("Anular esta venta"):
                st.caption("La anulación es definitiva. El sistema registra el ajuste y no transfiere dinero.")
                ctl.process_sale(s,uid,run,"void_")
        elif s["status"]=="OK":st.caption("Esta venta pertenece a una caja cerrada.")
    with st.expander("Historial de solicitudes y decisiones"):
        table(df("""SELECT r.sale AS Venta, r.requested AS Fecha,r.reason AS Solicitud,r.state AS Estado,
                 r.resolved AS Resolución,u.username AS Administrador,r.response AS Detalle
                 FROM sale_requests r LEFT JOIN users u ON u.id=r.admin ORDER BY r.requested DESC LIMIT 250"""))
    st.subheader("Cierres")
    table(cash_columns(df("SELECT * FROM shifts"+cond+" ORDER BY id DESC LIMIT 100",args),["opening","counted","expected"]))
elif page=="Cierre de inventario":
    access=privacy.guard(user,"closing")
    privacy.controls(user,"closing",access,closing=True)
    show_costs=access==privacy.CLOSING
    st.info("Cada cobro descuenta las cantidades de la receta. Al contar, registra solo las diferencias físicas.")
    with st.expander("Consumo por jornada",expanded=True):
        days=db.rows("SELECT id,opened,closed FROM shifts ORDER BY id DESC LIMIT 90")
        selected_day=pick("Jornada",days,"usage_day",lambda r:f'#{r["id"]} · {r["opened"].replace("T"," ")} · '+("Cerrada" if r["closed"] else "Abierta"))
        if selected_day:
            cost_sql="ROUND(SUM(c.qty*c.unit_cost),4)" if show_costs else "'****'"
            used=df(f"""SELECT i.name AS Insumo,ROUND(SUM(c.qty),4) AS Consumido,i.unit AS Unidad,
                {cost_sql} AS Costo,i.stock AS Actual FROM consumption c
                JOIN sale_items si ON si.id=c.sale_item_id JOIN sales s ON s.id=si.sale_id JOIN ingredients i ON i.id=c.ingredient_id
                WHERE s.shift_id=? AND s.status='OK' GROUP BY i.id ORDER BY i.name""",(selected_day["id"],))
            if not used.empty:
                st.caption("Ventas vigentes de la jornada y existencias actuales. Las mermas se registran por separado.")
                table(used)
                if show_costs:
                    st.caption("El archivo con costos seguirá mostrando los importes después de descargarlo.")
                    download_excel("Descargar consumo con costos",{"Consumo":used},"consumo_"+str(selected_day["id"]))
                else:
                    download_excel("Descargar cantidades sin costos",{"Consumo":used.drop(columns=["Costo"])},"cantidades_"+str(selected_day["id"]))
            else: st.caption("Aún no hay ventas vigentes en esta jornada.")
        else: st.caption("Aquí aparecerá el consumo de cada jornada.")
    selection=st.multiselect("Insumos que deseas conciliar",[i["id"] for i in ingredients],format_func=lambda id:next(x["name"] for x in ingredients if x["id"]==id))
    key="reconcile_snapshot"
    snapshots=st.session_state.setdefault(key,{})
    for i in list(snapshots):
        if i not in selection: snapshots.pop(i,None)
    for i in selection:
        obj=next(x for x in ingredients if x["id"]==i); snapshots.setdefault(i,obj["stock"])
    if selection:
        if st.button("Actualizar valores teóricos"):
            st.session_state.pop(key,None)
            st.session_state.setdefault("_clear_passwords",[]).extend(f"reconcile_val_{i}" for i in selection)
            refresh()
        with st.form("reconcile"):
            values=[]
            for i in selection:
                obj=next(x for x in ingredients if x["id"]==i)
                a,b=st.columns(2)
                a.write(f"**{obj['name']}**"); a.caption(f"Esperado: {snapshots[i]:g} {ux.unit_text(obj['unit'])}")
                with b: actual=number(f"Real ({ux.unit_text(obj['unit'])}) · {obj['name']}",value=snapshots[i],key=f"reconcile_val_{i}")
                values.append((i,snapshots[i],actual))
            reason=st.text_input("Motivo obligatorio")
            auth=password_for("reconciliation")
            if st.form_submit_button("Confirmar conciliación",type="primary"):
                try:
                    with db.tx() as c:
                        authenticate(c,auth); db.required(reason)
                        for i,expected,actual in values:
                            r=db.ingredient(c,i)
                            if abs(r["stock"]-expected)>1e-6: raise ValueError("Cambió el stock mientras editabas. Actualiza valores teóricos.")
                            q=db.nonnegative(actual)-r["stock"]
                            if abs(q)>1e-9: db.stock_delta(c,i,q,r["avg_cost"],"Ajuste",reason,uid)
                        db.audit(c,uid,"Conciliación física",reason)
                    clear_auth(auth)
                    st.session_state.pop(key,None)
                    st.session_state.setdefault("_clear_passwords",[]).extend(f"reconcile_val_{i}" for i in selection)
                    refresh()
                except (ValueError,sqlite3.Error) as e: st.error(ux.friendly_error(e))
    st.subheader("Historial de movimientos")
    pg=number("Página de movimientos (200 por página)",value=1,min_value=1,integer=True,key="movement_page")
    movement_cost="m.unit_cost" if show_costs else "'****'"
    table(df(f"SELECT m.date,i.name,m.qty,i.unit,{movement_cost} AS unit_cost,m.kind,m.ref FROM movements m JOIN ingredients i ON i.id=m.ingredient_id ORDER BY m.id DESC LIMIT 200 OFFSET ?",((pg-1)*200 if math.isfinite(pg) else 0,)))
elif page=="Finanzas":
    st.subheader("Registrar un gasto")
    with st.container(border=True):
        cat=st.selectbox("Categoría",["Arriendo","Servicios","Sueldos","Bonos","Adelantos","Transporte","Mantenimiento","Marketing","Otros"])
        desc=st.text_input("Descripción",key="expense_desc",placeholder="Ej. Pago de electricidad")
        a,b=st.columns(2)
        with a: amount=number(f"Monto ({currency})",min_value=0.0,key="expense_amount")
        with b: method=st.selectbox("Medio de pago del gasto",db.PAY_OPTIONS,key="expense_method")
        total=db.cents(amount) if math.isfinite(amount) else 0
        parts,valid=split_cash_transfer(total,"expense") if method==db.CASH_TRANSFER else (None,True)
        drawer=st.checkbox("La parte en efectivo sale de mi caja abierta",disabled=not shift or method not in ("Efectivo",db.CASH_TRANSFER),key="expense_drawer")
        if st.button("Registrar gasto",type="primary",disabled=not valid or total<=0 or not desc.strip()):
            ok,_=run(db.record_expense,cat,desc,amount,method,uid,shift["id"] if drawer and shift and method in ("Efectivo",db.CASH_TRANSFER) else None,parts,msg="Gasto registrado correctamente.")
            if ok:
                st.session_state.setdefault("_clear_passwords",[]).extend(["expense_desc","expense_amount","expense_drawer"]+[k for k in st.session_state if str(k).startswith("mix_expense_")])
                refresh()
    pg=number("Página de gastos (200 por página)",value=1,min_value=1,integer=True,key="expense_page")
    expenses=cash_columns(df("SELECT * FROM expenses ORDER BY id DESC LIMIT 200 OFFSET ?",((pg-1)*200 if math.isfinite(pg) else 0,)),["amount"]); table(expenses)
    st.subheader("Medios utilizados en los gastos")
    ep=cash_columns(df("SELECT e.id AS gasto,e.date,e.description,p.method,p.amount FROM expense_payment_parts p JOIN expenses e ON e.id=p.expense_id WHERE e.id IN (SELECT id FROM expenses ORDER BY id DESC LIMIT 200 OFFSET ?) ORDER BY e.id DESC,p.method",((pg-1)*200 if math.isfinite(pg) else 0,)),["amount"])
    table(ep)
    download_excel("Exportar esta página de gastos",{"Gastos":expenses,"Pagos":ep},"gastos")
elif page in ("Resumen del negocio","Reportes"):
    a,b=st.columns(2); start=a.date_input("Desde",db.today()-timedelta(days=6)); end=b.date_input("Hasta",db.today())
    if start>end: st.error("Rango inválido."); st.stop()
    dates=(str(start),str(end+timedelta(days=1)))
    # Estado de resultados de gestión: las ventas anuladas se excluyen del período original;
    # ajustes negativos valorizados son pérdidas de inventario del período.
    sales_summary=db.one("SELECT COUNT(*) AS n,COALESCE(SUM(total),0) AS revenue,COALESCE(SUM(cost),0) AS cost FROM sales WHERE status='OK' AND date>=? AND date<?",dates)
    expense_summary=db.one("SELECT COALESCE(SUM(amount),0) AS total,COALESCE(SUM(CASE WHEN method!='Sin salida de caja' THEN amount ELSE 0 END),0) AS cash FROM expenses WHERE date>=? AND date<?",dates)
    losses=db.one("SELECT COALESCE(SUM(-qty*unit_cost),0) AS amount FROM movements WHERE kind='Ajuste' AND qty<0 AND date>=? AND date<?",dates)
    revenue=sales_summary["revenue"]; cogs=sales_summary["cost"]; operating=expense_summary["total"]+db.cents(losses["amount"])
    paid_purchases=db.one("SELECT COALESCE(SUM(amount),0) AS total FROM supplier_flow WHERE date>=? AND date<?",dates)["total"]
    variance=db.one("SELECT COALESCE(SUM(variance),0) AS total FROM purchase_returns WHERE date>=? AND date<?",dates)["total"]
    operating-=variance
    if variance: st.caption("Ajuste de costo por devoluciones incluido en el resultado · "+money(variance))
    cashout=paid_purchases+expense_summary["cash"]
    a,b,c,d=st.columns(4); a.metric("Ingresos",money(revenue)); b.metric("Costo de ventas",money(cogs)); c.metric("Gastos y mermas",money(operating)); d.metric("Resultado operativo",money(revenue-cogs-operating))
    a,b,c=st.columns(3); a.metric("Ventas",sales_summary["n"]); b.metric("Ticket promedio",money(round(revenue/sales_summary["n"]) if sales_summary["n"] else 0)); c.metric("Flujo registrado",money(revenue-cashout))
    st.caption("Flujo: cobros de ventas menos compras pagadas y gastos monetarios registrados. No incluye saldos iniciales, impuestos ni cuentas pendientes.")
    daily=cash_columns(df("SELECT substr(date,1,10) AS dia,SUM(total) AS ingresos,SUM(cost) AS costo FROM sales WHERE status='OK' AND date>=? AND date<? GROUP BY dia ORDER BY dia",dates),["ingresos","costo"])
    if not daily.empty: st.bar_chart(daily.set_index("dia"))
    byprod=cash_columns(df("SELECT si.label AS producto,SUM(si.qty) AS unidades,SUM(si.qty*si.unit_price-si.discount) AS ingresos,SUM(si.cost) AS costo,SUM(si.qty*si.unit_price-si.discount-si.cost) AS margen FROM sale_items si JOIN sales s ON s.id=si.sale_id WHERE s.status='OK' AND s.date>=? AND s.date<? GROUP BY si.label ORDER BY unidades DESC",dates),["ingresos","costo","margen"])
    st.subheader("Productos")
    if not byprod.empty:
        byprod["Margen %"]=(100*byprod["margen"]/byprod["ingresos"].replace(0,float("nan"))).round(1)
    table(byprod)
    with st.expander("Punto de equilibrio estimado"):
        fixed=number(f"Gasto fijo del período ({currency})",value=operating/100,key="breakeven_fixed")
        ratio=(revenue-cogs)/revenue if revenue else 0
        if ratio>0 and math.isfinite(fixed): st.metric("Ingresos de equilibrio",money(db.cents(fixed/ratio)))
        else: st.caption("Requiere ventas con margen positivo.")
        st.caption("Supone margen bruto estable y costos fijos introducidos por el usuario.")
    byhour=df("SELECT substr(date,12,2) AS hora,COUNT(*) AS ventas FROM sales WHERE status='OK' AND date>=? AND date<? GROUP BY hora ORDER BY hora",dates)
    if not byhour.empty: st.bar_chart(byhour.set_index("hora"))
    bypay=cash_columns(df("SELECT p.method AS medio,SUM(p.amount) AS monto FROM sale_payments p JOIN sales s ON s.id=p.sale_id WHERE s.status='OK' AND s.date>=? AND s.date<? GROUP BY p.method",dates),["monto"]); table(bypay)
    st.subheader("Salidas de dinero por medio de pago")
    outgoing=cash_columns(df("""SELECT method AS medio,SUM(compras) AS compras,SUM(gastos) AS gastos,SUM(compras+gastos) AS total FROM (
       SELECT method,amount compras,0 gastos FROM supplier_flow WHERE date>=? AND date<?
       UNION ALL SELECT p.method,0,p.amount FROM expense_payment_parts p JOIN expenses e ON e.id=p.expense_id WHERE e.date>=? AND e.date<?
       ) GROUP BY method ORDER BY method""",(*dates,*dates)),["compras","gastos","total"])
    table(outgoing)
    byemployee=cash_columns(df("SELECT u.username AS usuario,COUNT(*) AS ventas,SUM(s.total) AS ingresos FROM sales s JOIN users u ON u.id=s.user_id WHERE s.status='OK' AND s.date>=? AND s.date<? GROUP BY u.username",dates),["ingresos"]); table(byemployee)
    with st.expander("Costos actuales y alerta de margen"):
        target=number("Margen bruto objetivo (%)",value=60,key="target_margin")
        catalog=db.rows("""SELECT p.name AS producto,v.size,v.flavor,v.price/100.0 AS precio,SUM(r.qty*i.avg_cost) AS costo FROM variants v JOIN products p ON p.id=v.product_id JOIN recipes r ON r.variant_id=v.id JOIN ingredients i ON i.id=r.ingredient_id WHERE v.active=1 AND p.active=1 GROUP BY v.id""")
        for x in catalog:
            x["margen_pct"]=round(100*(x["precio"]-x["costo"])/x["precio"],1) if x["precio"] else None
            x["precio_objetivo"]=round(x["costo"]/(1-target/100),2) if math.isfinite(target) and 0<=target<100 else None
            x["alerta"]="Revisar" if x["margen_pct"] is None or (math.isfinite(target) and x["margen_pct"]<target) else "OK"
        table(catalog)
        st.caption("Estimación con costos promedio actuales; no modifica automáticamente precios ni ventas históricas.")
    st.subheader("Consumo de insumos")
    consumed=df("SELECT i.name AS insumo,i.unit,SUM(co.qty) AS cantidad,SUM(co.qty*co.unit_cost) AS costo FROM consumption co JOIN ingredients i ON i.id=co.ingredient_id JOIN sale_items si ON si.id=co.sale_item_id JOIN sales s ON s.id=si.sale_id WHERE s.status='OK' AND s.date>=? AND s.date<? GROUP BY i.id",dates); table(consumed)
    alerts=[{"Insumo":i["name"],"Stock":i["stock"],"Unidad":i["unit"]} for i in ingredients if i["stock"]<=i["min_stock"]]
    st.subheader("Alertas de inventario"); table(alerts)
    if page=="Reportes":
        if (end-start).days>366 or sales_summary["n"]>100000:
            st.warning("El resumen es completo. Para exportar detalle selecciona hasta 366 días y 100.000 ventas."); st.stop()
        sales=db.rows("SELECT * FROM sales WHERE status='OK' AND date>=? AND date<?",dates)
        expenses=db.rows("SELECT * FROM expenses WHERE date>=? AND date<?",dates)
        purchases=db.rows("SELECT * FROM purchase_state WHERE date>=? AND date<?",dates)
        pay_purchase=cash_columns(df("SELECT purchase_id,date,method,amount,action FROM supplier_flow WHERE date>=? AND date<? ORDER BY date",dates),["amount"])
        pay_expense=cash_columns(df("SELECT e.id AS gasto,e.date,p.method,p.amount FROM expense_payment_parts p JOIN expenses e ON e.id=p.expense_id WHERE e.date>=? AND e.date<? ORDER BY e.id",dates),["amount"])
        summary=pd.DataFrame([{"Ingresos":revenue/100,"Costo ventas":cogs/100,"Gastos y mermas":operating/100,"Resultado operativo":(revenue-cogs-operating)/100,"Flujo registrado":(revenue-cashout)/100}])
        download_excel("Exportar reporte completo",{"Resumen":summary,"Ventas":cash_columns(pd.DataFrame(sales).drop(columns=["token"],errors="ignore"),["total","cost","discount"]),"Productos":byprod,"Consumo":consumed,"Medios de venta":bypay,"Salidas por medio":outgoing,"Empleados":byemployee,"Gastos":cash_columns(pd.DataFrame(expenses),["amount"]),"Compras":cash_columns(pd.DataFrame(purchases),["total","net"]),"Devoluciones":cash_columns(df("SELECT purchase_id,date,kind,reason,amount,variance,drawer FROM purchase_returns WHERE date>=? AND date<?",dates),["amount","variance"]),"Pagos compras":pay_purchase,"Pagos gastos":pay_expense},"reporte")
elif page=="Pedidos":
    cond="" if manager else " AND user_id=?"; args=() if manager else (uid,)
    orders=db.rows("SELECT id,date,total,order_status FROM sales WHERE status='OK' AND order_status='Pendiente'"+cond+" ORDER BY id",args)
    for order in orders:
        with st.container(border=True):
            st.write(f"**Pedido #{order['id']:06d}** · "+money(order["total"]))
            st.table(df("SELECT label,qty FROM sale_items WHERE sale_id=?",(order["id"],)))
            if st.button("Marcar entregado",key=f"deliver_{order['id']}"):
                rerun_if(run(execute,"UPDATE sales SET order_status='Entregado' WHERE id=? AND status='OK'",(order["id"],),action="Pedido entregado")[0])
    if not orders: st.info("No hay pedidos pendientes.")
elif page=="Producción":
    views.production(uid,ingredients,number,pick,run,refresh,password_for,clear_auth,money)
elif page=="Planificación":
    views.planning(ingredients,number,download_excel,money)
elif page=="Clientes":
    views.clients(uid,execute,run,refresh)
elif page=="Empleados y usuarios":
    panel.staff(uid,run,table,download_excel,currency)
elif page=="Configuración":
    st.subheader("Apariencia")
    if brand["logo"]: st.image(brand["logo"],width=120)
    with st.form("appearance"):
        font,bg,accent,logo=aesthetic_fields("edit_brand",brand)
        remove=st.checkbox("Eliminar logo")
        auth=password_for("branding")
        if st.form_submit_button("Guardar apariencia",type="primary"):
            try:
                with db.tx() as c:
                    authenticate(c,auth); op.save_brand(c,font,bg,accent,logo_image(logo),remove)
                    db.audit(c,uid,"Cambiar apariencia")
                clear_auth(auth); refresh()
            except (ValueError,sqlite3.Error) as e: st.error(ux.friendly_error(e))
    st.subheader("Datos del negocio")
    with st.form("settings"):
        info=welcome.business_fields(settings,"edit_business")
        info["admin_name"]=st.text_input("Nombre del administrador",settings.get("admin_name",""),key="edit_admin_name")
        st.caption("Cambiar el símbolo de moneda no convierte importes históricos.")
        auth=password_for("settings")
        if st.form_submit_button("Guardar datos del negocio",type="primary"):
            try:
                welcome.validate_business(info)
                with db.tx() as c:
                    authenticate(c,auth)
                    c.execute("UPDATE settings SET value=? WHERE key='name'",(db.required(info["name"]),))
                    c.execute("UPDATE settings SET value=? WHERE key='currency'",(db.required(info["currency"]),))
                    db.save_business_details(c,info); db.audit(c,uid,"Configuración")
                clear_auth(auth); refresh()
            except ValueError as e: st.error(str(e))
    with st.expander("Cambiar mi contraseña"):
        with st.form("change_admin",clear_on_submit=True):
            old=st.text_input("Contraseña actual",type="password")
            pwd=st.text_input("Nueva contraseña",type="password")
            rpt=st.text_input("Confirmar contraseña",type="password")
            if st.form_submit_button("Actualizar contraseña"):
                if rpt!=pwd: st.error("Las contraseñas no coinciden.")
                else:
                    def update_admin():
                        with db.tx() as c:
                            db.require_password(c,uid,old,roles=("Admin",))
                            c.execute("UPDATE users SET password=? WHERE id=?",(db.hash_password(pwd),uid))
                            db.audit(c,uid,"Cambio de contraseña")
                    if run(update_admin)[0]: st.session_state.clear(); refresh()
    st.subheader("Respaldo")
    st.caption("Incluye toda la base de datos, imágenes, inventario y credenciales protegidas. Guárdalo en un lugar seguro.")
    if st.button("Preparar respaldo",help="Genera una copia de seguridad de todos los datos."):
        with tempfile.TemporaryDirectory() as tmp:
            fp=Path(tmp)/"erp.db"; db.backup(fp); st.session_state.backup=fp.read_bytes()
    if st.session_state.get("backup"): st.download_button("Descargar respaldo SQLite",st.session_state.backup,"business_erp_respaldo.db")
    with st.expander("Información avanzada y registro de cambios"):
        st.caption("Esta sección sirve para soporte y revisión de operaciones.")
        st.metric("Tamaño de los datos",f"{db.DB.stat().st_size/1024**2:.2f} MB")
        table(df("SELECT a.date AS Fecha,u.username AS Usuario,a.action AS Acción,a.details AS Detalle FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 1000"))
# Respaldo consistente por hora de uso; alternativa programada: respaldo.py.
try:
    if not os.environ.get("ERP_PORTAL"): backups.scheduled()
except (OSError,sqlite3.Error,ValueError) as e: st.sidebar.warning("No se pudo crear la copia automática. Revisa el espacio disponible o avisa al administrador.")
if st.session_state.get("backup_warning"): st.sidebar.warning(st.session_state.pop("backup_warning"))
