# Small Business ERP | Gestión operativa para pequeños negocios

[English version](README.en.md)

## Contexto y objetivo

Este proyecto surgió al analizar el funcionamiento de un pequeño negocio que comercializa productos preparados a partir de distintos insumos. Al registrar por separado las ventas, las compras y las existencias, resulta difícil conocer cuánto cuesta realmente cada producto, cuánto inventario queda disponible y qué sucede cuando varias personas atienden al mismo tiempo. A esto se suma la necesidad de identificar quién realizó cada operación, sin exponer datos financieros a todo el equipo.

Con ello, busqué desarrollar un sistema que centralice esas operaciones en una computadora principal y permita a los vendedores trabajar desde sus teléfonos por la red local. Mi objetivo fue reducir tareas repetitivas y errores de registro, relacionar cada venta con su consumo de materiales y proporcionar al administrador información útil para tomar decisiones. La aplicación también contempla correcciones posteriores al cobro de manera trazable, sin modificar silenciosamente los registros originales.

Esta es una versión genérica de portafolio. No contiene la identidad del negocio original, su catálogo real, datos financieros o personales, archivos privados, credenciales de despliegue ni bases de datos.

## Funcionalidades

| Módulo | Qué permite hacer |
|---|---|
| Punto de venta | Catálogo por producto y presentación, cantidades, carritos suspendidos, descuentos, cobros simples o mixtos y cola de preparación. |
| Inventario | Insumos en unidades, masa o volumen; existencias y alertas de mínimos; compras en recipientes cerrados y control de diferencias mediante conteos. |
| Productos y composición | Asociar materiales y cantidades a cada presentación, estimar costos y descontar automáticamente los insumos al confirmar ventas. |
| Compras y proveedores | Registrar recepciones, comprobantes, estados de pago, pagos pendientes, anulaciones, devoluciones parciales y borradores de corrección. |
| Producción y planificación | Registrar producción de productos intermedios y consumos; estimar necesidades de reposición a partir del histórico. |
| Jornadas y personal | Abrir caja con fondo inicial, emitir acceso temporal al equipo, registrar asistencia, consultar horas y ventas y corregir marcas con autorización. |
| Caja y resultados | Conciliar efectivo esperado y contado; consultar ingresos, costo de venta, gastos y mermas; exportar informes. |
| Control y privacidad | Autenticación, separación de permisos, confirmación de operaciones sensibles mediante contraseña, importes de inventario enmascarados, auditoría y respaldos. |

## Enfoque de ingeniería

La parte que más me interesaba era integrar las funcionalidades sin perder la coherencia de los datos. Por ejemplo, una venta debe confirmar su pago, descontar materiales y guardar su costo como una sola operación. Si un celular pierde conexión después de confirmar el cobro, el reintento no debe duplicarlo. De igual forma, una anulación requiere revisar si el producto ya se preparó y registrar el motivo de la decisión.

El programa utiliza una única base de datos SQLite y dos interfaces sobre la misma capa de lógica:

```mermaid
flowchart LR
  A[Administrador en PC] --> B[Streamlit · 127.0.0.1:8501]
  C[Vendedor en teléfono · LAN] --> D[Flask / Waitress · 8502]
  B --> E[Servicios y operaciones]
  D --> E
  E --> F[(SQLite)]
  F --> G[Respaldos y reportes]
```

- **Python / SQLite:** persistencia relacional, transacciones, claves foráneas, cantidades en unidades base y cálculo de importes en centésimos.
- **Streamlit:** panel administrativo local, formularios, indicadores y reportes.
- **Flask / Waitress:** API y punto de venta móvil en HTML, CSS y JavaScript.
- **Seguridad:** contraseñas con PBKDF2-HMAC-SHA256 y sal aleatoria, sesiones locales, restricciones de subred, reautenticación y auditoría; los importes sensibles no se revelan en las vistas de inventario por defecto.
- **Herramientas:** Pandas, OpenPyXL, ReportLab, Pillow y QRCode para datos, exportación y presentación.

`app.py` contiene el panel; `db.py` conserva la persistencia y transacciones. Los servicios especializados están en `business_erp/` y la interfaz móvil en `movil/`. El lanzador `iniciar.py` inicia ambos servicios. `tests/` contiene pruebas de dominio, contrato de API y de interfaz.

## Puesta en marcha

Requiere Python 3.12 y acceso a Internet únicamente para instalar dependencias. En Linux/macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python iniciar.py --practica
```

En Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe iniciar.py --practica
```

Abre http://127.0.0.1:8501 en la computadora principal. El asistente permite configurar el nombre, la moneda, el aspecto y crear su primera cuenta administradora (no hay credenciales predeterminadas). Con Ctrl+C puedes detener ambos servicios.

- `--practica`: utiliza `practica/ensayo.db`, separado del modo normal.
- `python iniciar.py`: utiliza `data/erp.db` por defecto.
- `ERP_TIMEZONE`: zona horaria IANA para las marcas de tiempo y el corte diario (por defecto UTC; por ejemplo, Europe/Vienna o America/Santiago).
- `ERP_DB`: ruta alternativa para una base de datos local en el modo normal.
- `ERP_SIN_NAVEGADOR=1`: evita abrir automáticamente el navegador.

## Ensayo con datos ficticios

1. En el modo práctica, crea una cuenta administrativa y usa el nombre **Negocio de demostración**.
2. Registra un material base: 1.5 L a $3.00/L. Registra 20 envases a $0.40 por unidad.
3. Define una presentación de **Producto de ejemplo** que use 150 ml de material y 1 envase. Asigna un precio de $4.50. El costo de sus materiales sería $0.85.
4. Genera una cuenta de vendedor con un correo ficticio (dominio `example.test`) y una contraseña que elijas para el ensayo.
5. Desde Inicio, abre la jornada con $10 de fondo y selecciona **Prueba en esta PC**. Abre el enlace del equipo en otra pestaña del navegador.
6. Marca la entrada, registra un pedido de una unidad y cobra $2.00 en efectivo + $2.50 por transferencia. La operación esperada es $4.50 de ingreso, $12.00 de efectivo en caja y 1.35 L + 19 envases restantes.
7. Registra salida, revisa el cierre y consulta los movimientos. Observa cómo el valor del inventario se mantiene oculto hasta autorizar temporalmente su consulta.

Estos valores son únicamente un escenario ilustrativo creado para reproducir el flujo; no corresponden a datos de ningún negocio.

## Validación

Las pruebas automatizadas se ejecutan de forma aislada y crean bases temporales con credenciales sintéticas generadas durante cada ejecución. Para ejecutarlas:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
python tests/welcome_ui.py
python tests/inventory_privacy_ui.py
```

**Validación de esta edición (Python 3.12 / Linux):** 51 pruebas automatizadas de dominio y contrato, 10 scripts de interfaz AppTest y una prueba del lanzador real con el panel y la API móvil local devolviendo HTTP 200. Falta validar la experiencia en una red física y en Windows.

Hay casos de prueba para las operaciones de inventario y caja, pagos mixtos, anulación, concurrencia, reintentos, roles y control de importes privados. Los archivos `*_ui.py` prueban vistas específicas mediante Streamlit AppTest. 

## Alcance y límites

Es un prototipo funcional local para fines de demostración y estudio, no un servicio SaaS ni un sistema contable/fiscal certificado. Registra pagos verificados por el operador; no procesa transacciones ni emite documentos fiscales. El costo de existencias se calcula por insumo y promedio ponderado, sin trazabilidad física automática por lotes.

El panel administrativo escucha únicamente en localhost. El portal de vendedores utiliza HTTP en la red local; **no debe exponerse a Internet ni instalarse en una red pública**. Una implementación real requiere HTTPS, segmentación de red, revisión de seguridad, políticas de acceso, respaldos externos y validación en el entorno operativo. El control de importes protege la interfaz de inventario, no cifra la base de datos ni los archivos exportados. Mantén las bases, exportaciones, respaldos y logos privados fuera del repositorio.

Los escenarios de prueba y la documentación no representan una certificación de seguridad, disponibilidad ni ahorro económico.

