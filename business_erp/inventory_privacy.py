"""Consulta temporal de importes. El permiso solo existe en la sesión del administrador."""
from decimal import Decimal, ROUND_HALF_UP
from html import escape
import math
import sqlite3
import time
import streamlit as st
import db

SECONDS = 60
MASK = "****"
GRANT = "_stock_grant"
REQUEST = "_stock_request"
PASSWORD = "stock_view_password"
TOTAL = "total"
ALL = "all"
CLOSING = "closing"


def lock():
    """Descarta cualquier autorización o diálogo pendiente en esta sesión."""
    st.session_state.pop(GRANT, None)
    st.session_state.pop(REQUEST, None)


def request(uid, area, target, description):
    lock()
    st.session_state[REQUEST] = (uid, area, target, description, "")


def current(grant, uid, area, now):
    if (grant and grant["uid"] == uid and grant["area"] == area
            and now < grant["until"]):
        return grant["target"]
    return None


def check_admin(user, password):
    """Reutiliza la verificación de la cuenta activa y el límite de intentos de acceso."""
    if not password or user.get("role") != "Admin":
        return False
    found = db.login(user["username"], password)
    return bool(found and found["id"] == user["id"] and found["role"] == "Admin")


@st.dialog("Ver importes privados", icon=":material/lock:", on_dismiss=lock)
def _prompt(user, area):
    req = st.session_state.get(REQUEST)
    if not req or req[0:2] != (user["id"], area):
        lock()
        st.rerun()
    uid, _, target, description, error = req
    st.text(description)
    st.caption(f"Confirma tu contraseña de administrador. Los importes se ocultarán en {SECONDS} segundos o al salir de esta vista.")
    if error:
        st.error(error)
    with st.form("verify_stock_values", clear_on_submit=True, border=False):
        pwd = st.text_input("Contraseña de administrador", type="password",
                            key=PASSWORD, autocomplete="current-password")
        show = st.form_submit_button("Mostrar importes", key="stock_view_submit", type="primary", width="stretch")
    if show:
        # No se conserva la contraseña como permiso de lectura, ni se reutiliza para editar.
        st.session_state.setdefault("_clear_passwords", []).append(PASSWORD)
        lock()
        try:
            ok = check_admin(user, pwd)
            failure = ("Escribe tu contraseña." if not pwd else
                       "No se pudo verificar la contraseña. Tras cinco fallos, espera cinco minutos.")
        except sqlite3.Error:
            ok = False
            failure = "No se pudo verificar la cuenta. Vuelve a intentarlo."
        if ok:
            st.session_state[GRANT] = dict(uid=uid, area=area, target=target,
                                           until=time.monotonic() + SECONDS)
        else:
            st.session_state[REQUEST] = (uid, area, target, description, failure)
        st.rerun()
    st.button("Cancelar", key="stock_view_cancel", width="stretch", on_click=lock)


@st.fragment(run_every=1)
def _countdown(uid, area):
    grant = st.session_state.get(GRANT)
    now = time.monotonic()
    if not current(grant, uid, area, now):
        lock()
        st.rerun()
    remaining = math.ceil(grant["until"] - now)
    st.caption(f":material/timer: Los importes volverán a ocultarse en {remaining} s.")


def guard(user, area):
    """Una autorización no se traslada a otro usuario, pantalla ni ficha de edición."""
    uid = user["id"]
    req = st.session_state.get(REQUEST)
    if req:
        if req[:2] == (uid, area):
            _prompt(user, area)
        else:
            lock()
    grant = st.session_state.get(GRANT)
    target = current(grant, uid, area, time.monotonic())
    if not target:
        st.session_state.pop(GRANT, None)
    return target


def controls(user, area, target, *, closing=False):
    if target:
        status, hide = st.columns([3, 1.35], vertical_alignment="center")
        with status:
            _countdown(user["id"], area)
        hide.button("Ocultar importes", key="stock_hide", icon=":material/visibility_off:",
                    on_click=lock, width="stretch")
        return
    if closing:
        info, action = st.columns([3, 1.25], vertical_alignment="center")
        info.caption(":material/lock: Los costos del cierre y el historial están ocultos.")
        action.button("Ver costos", key="stock_reveal_closing", icon=":material/visibility:",
                      width="stretch", on_click=request,
                      args=(user["id"], area, CLOSING, "Costos de consumo y movimientos de inventario"))
    else:
        info, total, both = st.columns([2.6, 1, 1], vertical_alignment="center")
        info.caption(":material/lock: El total incluye todos los insumos activos, incluso con filtros.")
        total.button("Ver total", key="stock_reveal_total", icon=":material/visibility:",
                     width="stretch", on_click=request,
                     args=(user["id"], area, TOTAL, "Solo el valor total del inventario"))
        both.button("Ver todo", key="stock_reveal_all", icon=":material/visibility:",
                    width="stretch", on_click=request,
                    args=(user["id"], area, ALL, "Total, valor por insumo y costos unitarios"))


def amount(rows):
    """Multiplica cantidades y costos de la misma unidad base. Redondea al final."""
    value = sum((Decimal(str(x["stock"])) * Decimal(str(x["avg_cost"])) for x in rows), Decimal(0))
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def item_display(user, area, target, item, quantity, cost_description, money, currency):
    """Nunca entrega al navegador el importe oculto en HTML, ayudas o atributos."""
    visible = target in (ALL, item["id"])
    value = money(amount([item])) if visible else currency + " " + MASK
    cost = cost_description(item) if visible else currency + " " + MASK
    color = "var(--business_erp-fg)" if visible else "var(--business_erp-muted)"
    st.html(f"""
        <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px;
         padding:12px 0;border-top:1px solid var(--business_erp-border);font-variant-numeric:tabular-nums">
          <div><div style="font-size:.8rem;color:var(--business_erp-muted)">Disponible</div>
            <strong style="font-size:1.18rem">{escape(quantity)}</strong></div>
          <div><div style="font-size:.8rem;color:var(--business_erp-muted)">Valor en stock</div>
            <strong style="font-size:1.18rem;color:{color}">{escape(value)}</strong></div>
        </div>
        <div style="font-size:.84rem;line-height:1.45;color:var(--business_erp-muted)">
          Costo promedio · {escape(cost)}
        </div>""")
    if target == ALL:
        return
    if visible:
        st.button("Ocultar valor", icon=":material/visibility_off:", key=f"stock_hide_{item['id']}",
                  width="stretch", on_click=lock)
    else:
        st.button("Ver valor", icon=":material/visibility:", key=f"stock_reveal_{item['id']}",
                  width="stretch", on_click=request,
                  args=(user["id"], area, item["id"], "Valor y costo promedio de " + item["name"]))
