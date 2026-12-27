"""Vista del administrador local. El portal de venta no importa este módulo."""
import html,io,math,os,time
from contextlib import closing
from datetime import datetime,timedelta
from urllib.parse import quote
import pandas as pd
import qrcode
import streamlit as st
import db
from business_erp import jornada,red,operations as op

def network(key):
    options=red.interfaces()
    selected=st.selectbox("Red del equipo",options,format_func=lambda x:f"{x[0]}  ·  {x[1]}",key=key)
    if selected==red.LOCAL: st.warning("Modo de prueba. El enlace solo abrirá en esta PC. Conecta la PC al Wi-Fi y actualiza la página para usar celulares.")
    else: st.caption("Selecciona la conexión que comparte la PC con los celulares. Evita las redes virtuales.")
    return selected[1:]

def present(sid):
    return db.rows("""SELECT e.name,u.username,a.started FROM duty d JOIN attendance a ON a.id=d.attendance_id
      JOIN users u ON d.user_id=u.id JOIN employees e ON e.id=a.employee_id
      WHERE d.shift=? AND a.ended IS NULL ORDER BY a.started""",(sid,))

@st.fragment(run_every=15)
def pulse(sid,currency):
    if time.time()-st.session_state.get("last_activity",0)>3600: st.rerun()
    s=jornada.active()
    if not s or s["id"]!=sid or s["deadline"]<=db.now(): st.rerun()
    with closing(db.connect()) as c:
        expected=db.expected(c,sid)
        stats=c.execute("SELECT COUNT(*) n,COALESCE(SUM(total),0) total FROM sales WHERE shift_id=? AND status='OK'",(sid,)).fetchone()
    active=present(sid)
    requests=db.one("""SELECT COUNT(*) n FROM sale_requests r JOIN sales s ON s.id=r.sale
                  WHERE r.state='Pendiente' AND s.shift_id=?""",(sid,))["n"]
    if requests: st.warning(f"Anulaciones por revisar en Caja y ventas · {requests}")
    a,b,c,d=st.columns(4)
    a.metric("Ingresos de la jornada",f'{currency} {stats["total"]/100:,.2f}')
    b.metric("Ventas",stats["n"])
    c.metric("Efectivo esperado",f"{currency} {expected/100:,.2f}")
    d.metric("En turno",len(active))
    st.caption(("En atención  ·  "+"   /   ".join(r["name"]+" desde "+r["started"][11:16] for r in active) if active else "Aún no hay vendedores en turno.")+"   ·   "+db.now()[11:19]+"   ·   Se actualiza cada 15 s")

def home(uid,settings,business,currency,number,run,shortcut):
    s=jornada.active()
    expired=bool(s and db.now()>=s["deadline"])
    day=db.today()
    status="Pendiente de cierre" if expired else "Jornada abierta" if s else "Caja cerrada"
    title=html.escape(settings.get("admin_name") or "administrador")
    st.markdown(f'<div class="day-card"><div><span>MI NEGOCIO &nbsp; / &nbsp; {day:%d.%m.%Y}</span><div class="greeting">Hola, {title}</div></div><b>{status}</b></div>',unsafe_allow_html=True)
    if not os.environ.get("ERP_PORTAL"):
        st.warning("Para habilitar los celulares, inicia el sistema completo con python iniciar.py.")
    if (db.DB.parent/"aviso_respaldo.txt").exists(): st.error("Falló la copia de seguridad. Revisa el espacio libre y descarga un respaldo en Configuración.")
    if expired:
        st.warning("El enlace venció a las 04:00. Revisa las salidas pendientes y el efectivo antes de abrir la siguiente jornada.")
        shortcut("Revisar salidas","Empleados y usuarios","review")
        shortcut("Cerrar la jornada anterior","Caja y ventas","expired_close")
    elif s:
        pulse(s["id"],currency)
        with st.container(border=True):
            url=red.url(s)
            left,right=st.columns([4,1],vertical_alignment="center")
            with left:
                st.subheader("Acceso del equipo")
                if s["host"]=="127.0.0.1": st.warning("Enlace de prueba para esta PC. Cambia la red para usar celulares.")
                if s["host"] not in [o[1] for o in red.interfaces()]: st.error("La dirección de la PC cambió. Genera otro enlace aquí abajo.")
                st.caption("Copia el enlace o elige el grupo en WhatsApp y pulsa Enviar. Cada vendedor usa su propia cuenta.")
                st.code(url,language=None)
                msg=f"{business} · Acceso del equipo\nConéctate al Wi-Fi del local, inicia sesión y marca tu entrada. Al terminar, registra tu salida.\n{url}"
                if s["host"]!="127.0.0.1": st.link_button("Compartir por WhatsApp","https://wa.me/?text="+quote(msg,safe=""),type="primary",width="stretch")
                st.caption("Válido hasta el cierre o hasta "+s["deadline"][:16].replace("T"," a las ")+" (hora configurada).")
            with right:
                qr=io.BytesIO();qrcode.make(url,box_size=6,border=3).save(qr,format="PNG")
                st.image(qr.getvalue(),width=160)
            with st.expander("Cambiar la red o reemplazar el enlace"):
                st.caption("Se cerrarán las sesiones móviles y se conservarán las entradas. Verifica los cobros pendientes antes de cambiarlo.")
                host,net=network("new_net")
                with st.form("renew",clear_on_submit=True):
                    pwd=st.text_input("Contraseña de administrador",type="password")
                    if st.form_submit_button("Generar otro enlace") and run(jornada.renew,uid,s["id"],pwd,host,net,msg="Enlace renovado. Comparte el nuevo acceso.")[0]: st.rerun()
    else:
        with st.container(border=True):
            st.subheader("Abrir la jornada")
            st.caption("Una sola caja para todo el equipo. El enlace será nuevo cada vez que abras la caja.")
            a,b=st.columns(2)
            with a:
                opening=number(f"Fondo inicial en efectivo ({currency})",key="opening")
                st.caption("Escribe el efectivo para dar vuelto o deja 0 si aún no hay dinero.")
            with b: host,net=network("open_net")
            if st.button("Abrir jornada y generar enlace",type="primary",disabled=not math.isfinite(opening),width="stretch"):
                if run(db.open_shift,uid,opening,host,net,msg="Jornada abierta. Ya puedes compartir el acceso.")[0]: st.rerun()
    steps=[("Insumos","Ingresar insumo","Añadir insumos","SELECT COUNT(*) n FROM ingredients WHERE active=1"),
           ("Productos y recetas","Ingresar receta","Crear receta","SELECT COUNT(*) n FROM variants v JOIN products p ON v.product_id=p.id WHERE v.active AND p.active"),
           ("Empleados y usuarios",None,"Generar vendedor","SELECT COUNT(*) n FROM users WHERE active AND role='Cajero'")]
    counts=[db.one(step[3])["n"] for step in steps]
    if not all(counts):
        st.subheader("Prepara tu primera venta")
        st.caption("Carga primero las existencias. Después define las recetas y crea las cuentas de quienes atenderán.")
        for n,col,(target,sub,action,_),count in zip(range(1,4),st.columns(3),steps,counts):
            with col:
                shortcut(("✓  " if count else f"{n}. ")+action,target,"home_"+target,sub)
    st.subheader("Accesos rápidos")
    for col,(label,page,key) in zip(st.columns(4),[("Vender","Punto de venta","pos"),("Equipo","Empleados y usuarios","staff"),("Caja y cierre","Caja y ventas","sales"),("Resultados","Resumen del negocio","report")]):
        with col: shortcut(label,page,"home_"+key)
    low=db.rows("SELECT name FROM ingredients WHERE active AND stock<=min_stock ORDER BY stock LIMIT 6")
    if low: st.warning("Revisa las existencias de "+", ".join(x["name"] for x in low)+".")
    pending=db.one("SELECT COUNT(*) n FROM sales WHERE status='OK' AND order_status='Pendiente'")["n"]
    if pending: shortcut(f"Pedidos pendientes de entregar · {pending}","Pedidos","home_orders")

def staff(uid,run,table,download,currency):
    people=db.rows("""SELECT u.id,u.username,u.active,e.name,e.salary,e.shift,e.contact FROM users u
                     JOIN employees e ON u.employee_id=e.id WHERE u.role='Cajero' ORDER BY e.name""")
    summary,new,attendance,edit=st.tabs(["Horas y ventas","Generar vendedor","Corregir asistencia","Cuentas"])
    with new:
        st.subheader("Crear acceso de vendedor")
        st.caption("Solo necesitará su correo y contraseña. Entrégaselos en privado.")
        with st.form("new_seller",clear_on_submit=True):
            a,b=st.columns(2)
            email=a.text_input("Correo del vendedor")
            pwd=b.text_input("Contraseña inicial",type="password",help="Mínimo 8 caracteres.")
            name=st.text_input("Nombre para el reporte (opcional)")
            if st.form_submit_button("Generar vendedor",type="primary") and run(op.seller,email,pwd,uid,None,name,msg="Cuenta creada. Ya puede entrar por el enlace del equipo.")[0]: st.rerun()
    if not people:
        with summary: st.info("Abre Generar vendedor para crear la primera cuenta.")
        return
    names={r["id"]:r["name"]+" · "+r["username"] for r in people}
    with summary:
        period=st.radio("Período",["Hoy","Esta semana","Este mes","Personalizado"],horizontal=True)
        day=db.today(); start=end=day
        if period=="Esta semana": start=day-timedelta(days=day.weekday())
        elif period=="Este mes": start=day.replace(day=1)
        elif period=="Personalizado":
            a,b=st.columns(2)
            start=a.date_input("Desde",day-timedelta(days=6));end=b.date_input("Hasta",day)
        selected=st.selectbox("Empleado",[None,*names],format_func=lambda k:names.get(k,"Todo el equipo"),key="staff_filter")
        if start>end: st.error("El inicio debe ser anterior al fin.")
        else:
            lo,hi=str(start),str(end+timedelta(days=1))
            totals,marks=jornada.detail(lo,hi,selected)
            bills=db.rows("""SELECT s.id AS Venta,e.name AS Empleado,u.username AS Cuenta,replace(s.date,'T',' ') AS Fecha,
                     s.method AS Pago,s.total/100.0 AS Importe,s.status AS Estado,
                     (SELECT group_concat(si.qty || ' × ' || si.label, ' / ') FROM sale_items si WHERE si.sale_id=s.id) AS Productos
                     FROM sales s JOIN users u ON u.id=s.user_id JOIN employees e ON e.id=u.employee_id
                     WHERE s.date>=? AND s.date<? AND u.role='Cajero' AND (? IS NULL OR u.id=?) ORDER BY s.id DESC""",(lo,hi,selected,selected))
            methods=db.rows("""SELECT u.username AS Cuenta,p.method AS Medio,COUNT(*) AS Operaciones,SUM(p.amount)/100.0 AS Importe
                  FROM sales s JOIN sale_payments p ON s.id=p.sale_id JOIN users u ON s.user_id=u.id
                  WHERE s.date>=? AND s.date<? AND u.role='Cajero' AND s.status='OK' AND (? IS NULL OR u.id=?)
                  GROUP BY u.id,p.method ORDER BY u.username,p.method""",(lo,hi,selected,selected))
            st.caption(f"{start:%d/%m/%Y} al {end:%d/%m/%Y} · Importes en {currency}. Las horas en curso son provisionales. Los ingresos excluyen anulaciones y ventas del administrador.")
            table(totals)
            with st.expander("Entradas y salidas",expanded=bool(selected)):
                if marks: table(marks)
                else: st.caption("Sin marcas en este período.")
            with st.expander("Detalle de ventas",expanded=bool(selected)):
                if bills: table(bills)
                else: st.caption("Sin ventas en este período.")
            if methods:
                with st.expander("Cobros por medio de pago"):
                    st.caption("En una venta mixta cada parte aparece en su medio de pago.")
                    table(methods)
            download("Descargar resumen en Excel",{"Equipo":pd.DataFrame(totals),"Cobros":pd.DataFrame(methods),"Asistencia":pd.DataFrame(marks),"Ventas":pd.DataFrame(bills)},"equipo_"+lo)
    with attendance:
        records=db.rows("""SELECT a.id,a.started,a.ended,e.name,l.deadline FROM attendance a JOIN employees e ON e.id=a.employee_id
                          JOIN duty d ON d.attendance_id=a.id JOIN day_links l ON d.shift=l.shift
                          ORDER BY a.ended IS NOT NULL,a.id DESC LIMIT 500""")
        if not records: st.caption("Todavía no hay entradas.")
        else:
            st.caption("Las salidas pendientes aparecen primero. Se muestran las 500 marcas más recientes. Revisa las horas con el vendedor.")
            marks_by_id={r["id"]:r for r in records}
            labels={r["id"]:r["name"]+" · "+r["started"].replace("T"," ")+" · "+("Pendiente" if not r["ended"] else "Cerrado") for r in records}
            rid=st.selectbox("Marca a corregir",list(labels),format_func=labels.get)
            row=marks_by_id[rid]
            a=datetime.fromisoformat(row["started"]);b=datetime.fromisoformat(row["ended"] or min(db.now(),row["deadline"]))
            with st.form(f"change_att_{rid}",clear_on_submit=True):
                left,right=st.columns(2)
                d1=left.date_input("Día de entrada",a.date());t1=left.time_input("Entrada",a.time(),step=timedelta(seconds=60))
                d2=right.date_input("Día de salida",b.date());t2=right.time_input("Salida",b.time(),step=timedelta(seconds=60))
                why=st.text_input("Motivo del cambio")
                pwd=st.text_input("Tu contraseña de administrador",type="password")
                if st.form_submit_button("Guardar asistencia y cerrar turno",type="primary"):
                    av=datetime.combine(d1,t1);bv=datetime.combine(d2,t2)
                    if av.replace(second=0)==a.replace(second=0): av=a
                    if bv.replace(second=0)==b.replace(second=0): bv=b
                    if run(jornada.correct,uid,pwd,rid,av.isoformat(),bv.isoformat(),why,(row["started"],row["ended"]),msg="Asistencia corregida y registrada.")[0]: st.rerun()
    with edit:
        choice=st.selectbox("Cuenta de vendedor",list(names),format_func=names.get,key="edit_person")
        p=next(x for x in people if x["id"]==choice)
        st.caption("Al guardar se cerrará la sesión del vendedor. Se conserva su historial.")
        with st.form(f"account_{choice}",clear_on_submit=True):
            name=st.text_input("Nombre",p["name"])
            contact=st.text_input("Contacto",p["contact"] or "")
            timing=st.text_input("Horario habitual",p["shift"] or "")
            salary=st.text_input("Sueldo de referencia ("+currency+")",f'{p["salary"]/100:.2f}')
            enabled=st.checkbox("Acceso activo",bool(p["active"]))
            new_pwd=st.text_input("Contraseña nueva del vendedor (opcional)",type="password")
            pwd=st.text_input("Tu contraseña de administrador",type="password")
            if st.form_submit_button("Guardar cambios") and run(jornada.staff_settings,uid,pwd,choice,name,enabled,new_pwd,(contact,timing,salary))[0]: st.rerun()
