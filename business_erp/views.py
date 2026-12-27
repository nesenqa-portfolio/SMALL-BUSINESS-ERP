"""Vistas independientes para jornadas, preparación y análisis."""
import streamlit as st
import pandas as pd
from datetime import date,timedelta,datetime
import math
import db
from business_erp import operations as op, ux
def production(uid,ingredients,number,pick,run,refresh,password_for,clear_auth,money):
    st.caption("Registra una preparación real. Consume materias primas y añade el producto intermedio al inventario sin crear ingresos.")
    output=pick("Insumo elaborado",ingredients,"prod_out")
    if not output: st.info("Crea primero el insumo que recibirás al elaborar."); return
    st.info("Ejemplo: registra un producto intermedio como insumo, y usa los materiales necesarios para producirlo.")
    saved={x["ingredient_id"]:x["qty"] for x in db.rows("SELECT * FROM production_recipes WHERE output_id=?",(output["id"],))}
    y=db.one("SELECT qty FROM production_recipe_yields WHERE output_id=?",(output["id"],))
    q=number(f"Cantidad final ({ux.unit_text(output['unit'])})",value=y["qty"] if y else 0,key=f"yield_{output['id']}")
    available={x["id"]:x for x in ingredients if x["id"]!=output["id"]}
    chosen=st.multiselect("Materias primas utilizadas",list(available),default=[i for i in saved if i in available],format_func=lambda i:available[i]["name"],key=f"prod_inputs_{output['id']}")
    inputs={}
    for i in chosen:
        r=available[i]
        default=saved.get(i,0)*(q/y["qty"]) if y and math.isfinite(q) else saved.get(i,0)
        inputs[i]=number(f"{r['name']} ({ux.unit_text(r['unit'])})",value=default,key=f"prod_amount_{output['id']}_{i}")
        st.caption(f"Stock: {r['stock']:g} {ux.unit_text(r['unit'])}")
    if inputs and all(math.isfinite(v) for v in inputs.values()):
        st.metric("Costo total estimado",money(db.cents(sum(available[i]["avg_cost"]*v for i,v in inputs.items()))))
    expiry=st.date_input("Vencimiento",value=None)
    note=st.text_input("Observaciones")
    if st.button("REGISTRAR PRODUCCIÓN",type="primary",disabled=not inputs or not math.isfinite(q) or q<=0):
        if run(op.produce,output["id"],q,inputs,str(expiry) if expiry else None,note,uid)[0]: refresh()
    with st.expander("Guardar esta fórmula para futuras preparaciones"):
        with st.form("prod_formula"):
            auth=password_for("prod_formula")
            if st.form_submit_button("Guardar fórmula"):
                if run(op.save_production_recipe,output["id"],q,inputs,uid,auth[1])[0]: clear_auth(auth); refresh()
    st.subheader("Lotes de elaboración")
    st.dataframe(pd.DataFrame(db.rows("SELECT b.id,b.date,i.name,b.qty,i.unit,b.cost/100.0 AS costo,b.expiry,b.note FROM production_batches b JOIN ingredients i ON i.id=b.output_id ORDER BY b.id DESC LIMIT 100")),hide_index=True,width="stretch")
def planning(ingredients,number,download_excel,money):
    a,b=st.columns(2)
    with a: days=number("Días de historial",value=30,min_value=1,integer=True,key="forecast_days")
    with b: lead=number("Días de reposición",value=3,min_value=0,integer=True,key="forecast_lead")
    if not math.isfinite(days) or not math.isfinite(lead): return
    data=[]
    for r in op.forecast(days,lead):
        use=r["uso_diario"]; suggested=max(0,r["min_stock"]+use*lead-r["stock"])
        data.append({"Insumo":r["name"],"Unidad":ux.unit_text(r["unit"]),"Stock":round(r["stock"],3),"Consumo diario":round(use,3),"Días restantes":round(r["stock"]/use,1) if use else None,"Reponer":round(suggested,3)})
    st.caption("Estimación estadística por consumo registrado; no es una predicción garantizada.")
    st.dataframe(ux.display_table(pd.DataFrame(data)),hide_index=True,width="stretch")
    download_excel("Descargar lista de reposición",{"Reposición":pd.DataFrame(data)},"reposicion")
    st.subheader("Comparador de proveedores")
    prices=db.rows("""SELECT i.name,s.name AS proveedor,i.unit,pi.unit_cost,p.date FROM purchase_items pi JOIN purchases p ON p.id=pi.purchase_id JOIN suppliers s ON s.id=p.supplier_id JOIN ingredients i ON i.id=pi.ingredient_id WHERE pi.id=(SELECT pi2.id FROM purchase_items pi2 JOIN purchases p2 ON p2.id=pi2.purchase_id WHERE pi2.ingredient_id=pi.ingredient_id AND p2.supplier_id=p.supplier_id ORDER BY p2.id DESC,pi2.id DESC LIMIT 1) ORDER BY i.name,pi.unit_cost""")
    st.dataframe(ux.display_table(pd.DataFrame(prices)),hide_index=True,width="stretch")
    st.subheader("Vencimientos registrados")
    st.caption("Fechas informativas de compras y producción; el saldo por lote aún no se calcula.")
    st.dataframe(pd.DataFrame(db.rows("SELECT i.name,pi.expiry,pi.qty,i.unit FROM purchase_items pi JOIN ingredients i ON i.id=pi.ingredient_id WHERE pi.expiry IS NOT NULL ORDER BY pi.expiry LIMIT 100")),hide_index=True,width="stretch")
def clients(uid,execute,run,refresh):
    with st.form("customer"):
        n=st.text_input("Nombre"); phone=st.text_input("Teléfono (opcional)"); consent=st.checkbox("El cliente autoriza registrar sus datos")
        if st.form_submit_button("Registrar cliente"):
            if not consent or not n.strip(): st.error("Se necesita nombre y autorización.")
            elif run(execute,"INSERT INTO customers(name,phone) VALUES(?,?)",(n.strip(),phone.strip() or None),action="Alta cliente")[0]: refresh()
    st.caption("1 punto por sol entero de venta vigente. No se descuentan automáticamente del precio.")
    st.dataframe(pd.DataFrame(db.rows("""SELECT cu.id,cu.name,cu.phone,COALESCE(SUM(CASE WHEN s.status='OK' THEN cp.points ELSE 0 END),0) AS puntos,COUNT(CASE WHEN s.status='OK' THEN s.id END) AS ventas FROM customers cu LEFT JOIN customer_points cp ON cp.customer_id=cu.id LEFT JOIN sales s ON s.id=cp.sale_id GROUP BY cu.id""")),hide_index=True,width="stretch")
