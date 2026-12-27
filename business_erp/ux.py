"""Etiquetas y guías compartidas. La unidad interna nunca cambia."""
import streamlit as st

UNIT_NAMES = {"L":"Litros (L)", "ml":"Mililitros (ml)", "kg":"Kilogramos (kg)", "g":"Gramos (g)", "u":"Unidades (envases, piezas, tapas, etc.)"}
def unit_text(u):
    return "unidades" if u=="u" else u
def rate_text(u):
    return "unidad" if u=="u" else u
def net_text(base, qty):
    if base=="ml": return f"{qty/1000:g} L ({qty:g} ml)"
    if base=="g": return f"{qty/1000:g} kg ({qty:g} g)"
    return f"{qty:g} unidades"

GUIDES = {
    "Insumos": ("Registra primero lo que compras o utilizas: ingredientes y empaques.", "Para piezas o envases elige Unidades. Para materiales en recipientes cerrados elige Contenedores. Las compras suman stock; las correcciones físicas requieren contraseña."),
    "Productos y recetas": ("Define qué vendes y cuánto consume cada presentación.", "Escribe el nombre, tamaños y variantes. Elige cada insumo, incluso el envase o componente, e indica la cantidad que consume UNA porción. El costo se calcula automáticamente."),
    "Compras": ("Registra lo recibido del proveedor; el inventario se actualizará al confirmar.", "Selecciona proveedor e insumo, escribe cantidad y revisa el precio sugerido. Si compras tarros o botellas, usa Contenedores. Añade cada línea y confirma la recepción una sola vez."),
    "Proveedores": ("Guarda los proveedores antes de registrar sus compras.", "Usa un nombre fácil de identificar. Podrás consultar los precios anteriores al registrar compras."),
    "Empleados y usuarios": ("Crea vendedores y revisa el desempeño desde la cuenta administradora.", "Genera el acceso con correo y contraseña. El vendedor solo opera ventas y jornada; únicamente el administrador ve horas e historial."),
    "Caja y ventas": ("Consulta las ventas registradas y administra la caja.", "Revisa el efectivo, comprueba el detalle de ventas y cierra caja después del conteo físico."),
    "Cierre de inventario": ("Compara existencias calculadas con el conteo físico.", "Las ventas ya descuentan las recetas. Registra únicamente las diferencias reales (merma o corrección); no vuelvas a restar el consumo."),
    "Finanzas": ("Registra gastos y revisa los ingresos y egresos.", "Las compras de inventario y el costo de los insumos consumidos son conceptos distintos. Evita registrar una compra también como gasto."),
    "Resumen del negocio": ("Consulta los resultados del negocio por período.", "Selecciona fechas y revisa ingresos, costo de ventas, gastos y margen."),
    "Reportes": ("Consulta y exporta resultados por fechas.", "Selecciona el período que necesitas y exporta los datos para analizarlos."),
    "Producción": ("Transforma materias primas en un insumo elaborado.", "Crea el insumo de salida en Inventario, registra cuánto produces y qué cantidades consumes."),
    "Planificación": ("Anticipa necesidades de reposición.", "Ajusta los días de historial y entrega. Verifica las sugerencias con el conteo real."),
    "Clientes": ("Registra clientes con su autorización.", "El cliente es opcional al cobrar una venta."),
    "Pedidos": ("Controla las preparaciones pendientes.", "Marca entregado después de servir; el stock se descontó al confirmar la venta."),
    "Configuración": ("Personaliza Small Business ERP y protege sus datos.", "Mantén respaldos fuera del equipo y conserva tu contraseña de administrador."),
}
def guide(page):
    if page in GUIDES:
        intro,details=GUIDES[page]
        st.caption(intro)
        with st.expander("Cómo usar esta sección"):
            st.write(details)
def paginate(items,key,limit=24):
    """Renderiza una sola página de tarjetas (imágenes consultadas después)."""
    if len(items)<=limit: return items
    total=(len(items)+limit-1)//limit
    # El tamaño forma parte de la clave para evitar páginas fuera del rango.
    page=st.selectbox("Página del catálogo",list(range(1,total+1)),key=f"{key}_{total}",format_func=lambda n:f"{n} de {total}")
    st.caption(f"Mostrando {(page-1)*limit+1}–{min(page*limit,len(items))} de {len(items)}")
    return items[(page-1)*limit:page*limit]

def friendly_error(exc):
    """Evita exponer nombres de tablas y mensajes técnicos a operadores."""
    import sqlite3
    if isinstance(exc,sqlite3.IntegrityError):
        if "UNIQUE" in str(exc): return "Ya existe un registro con esos datos. Revisa el nombre o el correo."
        return "No se pudo guardar porque hay datos incompletos o relacionados con otros registros. Revisa la información."
    if isinstance(exc,sqlite3.Error):
        return "No se pudo guardar en este momento. Inténtalo nuevamente; si continúa, avisa al administrador."
    if isinstance(exc,OverflowError): return "El número ingresado es demasiado grande. Revisa la cantidad."
    return str(exc)

# Los nombres de columnas internos no son parte del vocabulario de los usuarios.
COLUMN_NAMES={
    "id":"N.º", "date":"Fecha", "name":"Nombre", "username":"Usuario",
    "category":"Categoría", "description":"Descripción", "contact":"Contacto",
    "notes":"Notas", "note":"Observación", "role":"Rol", "active":"Activo",
    "salary":"Sueldo de referencia", "shift":"Turno", "started":"Hora de entrada",
    "ended":"Hora de salida", "size":"Tamaño", "flavor":"Variante", "label":"Producto",
    "unit":"Unidad", "qty":"Cantidad", "unit_price":"Precio unitario",
    "unit_cost":"Costo unitario", "cost":"Costo", "price":"Precio", "total":"Total",
    "amount":"Importe", "stock":"Existencia", "avg_cost":"Costo promedio",
    "min_stock":"Stock mínimo", "method":"Medio de pago", "status":"Estado",
    "paid":"Pagado", "invoice":"Comprobante", "expiry":"Vencimiento",
    "opened":"Apertura de caja", "closed":"Cierre de caja", "opening":"Fondo inicial",
    "expected":"Efectivo esperado", "counted":"Efectivo contado",
    "kind":"Tipo de movimiento", "ref":"Referencia",
    "user_id":"N.º de usuario", "employee_id":"N.º de empleado",
    "sale_id":"N.º de venta", "purchase_id":"N.º de compra", "supplier_id":"N.º de proveedor",
    "shift_id":"N.º de caja", "branch_id":"N.º de local",
    "discount":"Descuento", "void_date":"Fecha de anulación", "void_reason":"Motivo de anulación",
    "order_status":"Estado del pedido","action":"Acción","details":"Detalle",
}
def display_table(data):
    """Cambia etiquetas, no modifica los valores guardados ni la unidad interna."""
    result=data.copy()
    for col in ("unit","Unidad"):
        if col in result: result[col]=result[col].replace({"u":"unidades"})
    names={k:v for k,v in COLUMN_NAMES.items() if k in result and v not in result.columns}
    return result.rename(columns=names)
