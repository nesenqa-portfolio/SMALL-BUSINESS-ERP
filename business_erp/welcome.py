"""Asistente inicial: los borradores viven en la sesión; nada se guarda hasta finalizar."""
import html
import re
import streamlit as st
from business_erp import operations as op
import db

def business_fields(defaults, prefix):
    """Mismos campos para alta inicial y edición posterior."""
    name=st.text_input("Nombre comercial del negocio *",defaults.get("name","Negocio de demostración"),key=prefix+"_name")
    a,b=st.columns(2)
    branch=a.text_input("Nombre del local",defaults.get("branch_name",""),placeholder="Ej. Local principal",key=prefix+"_branch")
    currency=b.text_input("Símbolo de moneda *",defaults.get("currency","$"),key=prefix+"_currency",help="Elige el símbolo adecuado para tu negocio. Solo modifica la presentación, no los valores.")
    with st.expander("Más datos del negocio (opcionales)",expanded=True):
        legal=st.text_input("Razón social",defaults.get("legal_name",""),key=prefix+"_legal")
        a,b=st.columns(2)
        tax=a.text_input("Identificación tributaria",defaults.get("tax_id",""),key=prefix+"_tax")
        contact=b.text_input("Teléfono / WhatsApp",defaults.get("phone",""),key=prefix+"_phone")
        address=st.text_input("Dirección del local",defaults.get("address",""),key=prefix+"_address")
        email=st.text_input("Correo del negocio",defaults.get("business_email",""),key=prefix+"_email")
    return {"name":name,"currency":currency,"branch_name":branch,"legal_name":legal,"tax_id":tax,"phone":contact,"address":address,"business_email":email}

def validate_business(data):
    if not data["name"].strip(): raise ValueError("Escribe el nombre comercial del negocio.")
    if not data["currency"].strip(): raise ValueError("Indica el símbolo de moneda, por ejemplo $.")
    if data.get("business_email") and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",data["business_email"].strip()):
        raise ValueError("Revisa el correo del negocio o déjalo vacío.")
    if any(len(v)>250 for v in data.values()): raise ValueError("Los datos del negocio deben tener como máximo 250 caracteres por campo.")

def show(brand,aesthetic_fields,logo_image,contrast,run):
    st.title("¡Bienvenido a tu negocio!")
    st.caption("Antes de empezar, configura el negocio y crea tu cuenta de administrador. No necesitas conocimientos técnicos.")
    step=st.session_state.setdefault("_welcome_step",1)
    draft=st.session_state.setdefault("_welcome_business",{})
    style=st.session_state.setdefault("_welcome_style",{"font":brand["font"],"background":brand["background"],"accent":brand["accent"],"logo":None})
    st.progress(step/3,text=f"Paso {step} de 3 · "+["Tu negocio","Aspecto de la aplicación","Cuenta administradora"][step-1])
    if step==1:
        with st.form("welcome_business"):
            st.subheader("Datos de tu negocio")
            info=business_fields(draft,"welcome_b")
            st.caption("Solo el nombre y la moneda son obligatorios. Puedes completar el resto más adelante.")
            if st.form_submit_button("Continuar a la apariencia",type="primary",width="stretch"):
                try:
                    validate_business(info)
                    st.session_state["_welcome_business"]=info
                    st.session_state["_welcome_step"]=2; st.rerun()
                except ValueError as e: st.error(str(e))
    elif step==2:
        st.subheader("Dale tu identidad a la aplicación")
        st.caption("Elige colores, letra y logo. Todos son opcionales y podrán cambiarse después.")
        font,bg,accent,uploaded=aesthetic_fields("welcome_style",style)
        logo=style["logo"]
        valid=True
        if uploaded:
            try: logo=logo_image(uploaded)
            except ValueError as e: st.error(str(e)); valid=False
        if logo and st.checkbox("Usar sin logo",key="welcome_remove_logo"): logo=None
        if logo: st.image(logo,width=120)
        # Los colores son hex validados y el nombre se escapa antes de mostrar.
        op.validate_brand(font,bg,accent)
        st.markdown(f'<div style="background:{bg};color:{contrast(bg)};font-family:{op.FONTS[font]};border:1px solid #9ca3af;border-radius:16px;padding:24px"><strong style="font-size:23px">{html.escape(draft["name"])}</strong><p style="margin:8px 0 16px">Vista previa del punto de venta</p><span style="display:inline-block;background:{accent};color:{contrast(accent)};padding:10px 20px;border-radius:9px">Añadir al carrito</span></div>',unsafe_allow_html=True)
        st.caption("Vista previa de los colores seleccionados.")
        a,b=st.columns(2)
        if a.button("Volver a datos del negocio",width="stretch"):
            if valid: st.session_state["_welcome_style"]={"font":font,"background":bg,"accent":accent,"logo":logo}
            st.session_state["_welcome_step"]=1; st.rerun()
        if b.button("Continuar a la cuenta",type="primary",width="stretch",disabled=not valid):
            st.session_state["_welcome_style"]={"font":font,"background":bg,"accent":accent,"logo":logo}
            st.session_state["_welcome_step"]=3; st.rerun()
    else:
        st.subheader("Crea tu cuenta administradora")
        st.info("Esta cuenta podrá ver y modificar todo el negocio. Los vendedores tendrán cuentas separadas.")
        with st.container(border=True):
            st.text(draft["name"])
            st.caption("Moneda: "+draft["currency"]+" · Local: "+(draft.get("branch_name") or "Principal"))
        with st.form("welcome_admin"):
            person=st.text_input("Tu nombre",placeholder="Ej. Persona de ejemplo")
            username=st.text_input("Correo o nombre de usuario *",placeholder="Ej. admin@example.test",help="Lo usarás cada vez que inicies sesión. No se envían correos.")
            password=st.text_input("Crea una contraseña *",type="password",help="Mínimo 8 caracteres. Guárdala en un lugar seguro.")
            confirm=st.text_input("Repite la contraseña *",type="password")
            st.caption("No habrá contraseña predeterminada. Una vez creado el negocio, solo el administrador podrá generar vendedores.")
            if st.form_submit_button("Crear mi negocio y empezar",type="primary",width="stretch"):
                try:
                    validate_business(draft)
                    if not username.strip() or any(c.isspace() for c in username.strip()): raise ValueError("Escribe un usuario sin espacios o un correo.")
                    if "@" in username and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",username.strip()): raise ValueError("Revisa el correo de administrador.")
                    if len(password)<8: raise ValueError("La contraseña debe tener al menos 8 caracteres.")
                    if password!=confirm: raise ValueError("Las contraseñas no coinciden.")
                    details={**draft,"admin_name":person}
                    ok,account_id=run(db.setup,draft["name"],draft["currency"],username,password,(style["font"],style["background"],style["accent"],style["logo"]),details,msg="Tu negocio está listo. Comienza registrando los insumos.")
                    if ok:
                        st.session_state.clear()
                        st.session_state["user"]={"id":account_id}
                        st.session_state["flash"]="¡Negocio creado correctamente! Empieza con el inventario."
                        import time
                        st.session_state["last_activity"]=time.time()
                        st.rerun()
                except ValueError as e: st.error(str(e))
        if st.button("Volver a apariencia"):
            st.session_state["_welcome_step"]=2; st.rerun()
    st.stop()
