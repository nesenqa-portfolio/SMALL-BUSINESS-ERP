# Small Business ERP | Operational management for small businesses

[Versión en español](README.md)

## Context and objective

This project began by looking at how a small business operates when it sells products assembled or prepared from different materials. When sales, purchases and inventory are recorded separately, it becomes difficult to understand the actual material cost of a product, the stock still available and what happens when several employees serve customers at the same time. Another challenge is identifying who performed each operation without exposing financial information to the entire team.

For this reason, I set out to develop a system that would centralize those operations on a main computer and allow sales staff to work from their phones over a local network. My objective was to reduce repetitive work and recording errors, relate sales to material consumption, and provide administrators with useful information to make decisions. The application also considers how to correct transactions after checkout in a traceable manner, without silently altering the original records.

This is a generic portfolio edition. It does not include the original business identity, actual product catalog, financial or personal data, private files, deployment credentials or databases.

## Features

| Module | Functionality |
|---|---|
| Point of sale | Product and variant catalog, quantities, paused carts, discounts, single or mixed payments, and a preparation queue. |
| Inventory | Consumable materials and packaging in units, mass or volume; stock thresholds, closed-container purchases and physical inventory adjustments. |
| Products and composition | Associate material quantities with each variant, estimate costs, and automatically deduct materials at checkout. |
| Purchasing and suppliers | Record deliveries, documents, payment status, outstanding payments, cancellations, partial returns and correction drafts. |
| Production and planning | Record intermediate-product batches and material consumption; estimate replenishment from historical withdrawals. |
| Shifts and personnel | Open a cash drawer with initial cash, issue temporary staff access, register attendance, review hours and sales, and correct attendance with authorization. |
| Cash and reporting | Reconcile expected and counted cash; review revenue, cost of sales, expenses and waste; export reports. |
| Control and privacy | Authentication, separated permissions, password confirmation for sensitive actions, masked inventory values, audit trails and backups. |

## Engineering approach

What interested me most was how to integrate the different functions while keeping the underlying data consistent. A sale, for example, must confirm payment, deduct materials and record its cost as one operation. If a phone loses its connection immediately after checkout, retrying should not record the sale twice. Similarly, cancelling a sale requires considering whether the product has already been prepared and recording the reason for that decision.

The program uses one SQLite database and two interfaces built over the same business logic:

```mermaid
flowchart LR
  A[Administrator PC] --> B[Streamlit · 127.0.0.1:8501]
  C[Sales staff phone · LAN] --> D[Flask / Waitress · 8502]
  B --> E[Business services and operations]
  D --> E
  E --> F[(SQLite)]
  F --> G[Backups and reports]
```

- **Python / SQLite:** relational persistence, transactions, foreign keys, material quantities in base units and monetary amounts in hundredths.
- **Streamlit:** local administrative dashboard, forms, indicators and reports.
- **Flask / Waitress:** API and mobile point of sale using HTML, CSS and JavaScript.
- **Security:** PBKDF2-HMAC-SHA256 password hashing with random salt, local sessions, network restrictions, re-authentication and auditing; sensitive inventory values are not displayed by default.
- **Tools:** Pandas, OpenPyXL, ReportLab, Pillow and QRCode for data, exports and presentation.

`app.py` contains the administration interface; `db.py` handles persistence and transactions. Specialized business services live in `business_erp/`, and the mobile interface in `movil/`. The `iniciar.py` launcher runs both services. The `tests/` directory contains domain, API-contract and interface tests.

## Getting started

Python 3.12 is required. Internet access is only required to install dependencies. On Linux/macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python iniciar.py --practica
```

On Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe iniciar.py --practica
```

Open http://127.0.0.1:8501 on the main computer. The setup wizard configures the business name, currency, appearance and first administrator account (there are no default credentials). Ctrl+C stops both services.

- `--practica`: uses `practica/ensayo.db`, independent from regular mode.
- `python iniciar.py`: uses `data/erp.db` by default.
- `ERP_TIMEZONE`: IANA time zone for timestamps and daily cut-off (UTC by default; for example, Europe/Vienna or America/Santiago).
- `ERP_DB`: alternative local database path in regular mode.
- `ERP_SIN_NAVEGADOR=1`: prevents automatic browser launch.

The application's current interface is in Spanish; there is one shared codebase.

## Synthetic demo walkthrough

1. In practice mode, create an administrator account and set the business name to **Negocio de demostración**.
2. Add a base material: 1.5 L at $3.00/L. Add 20 packages at $0.40 per unit.
3. Define one **Example product** variant that uses 150 ml of material and one package. Set its price to $4.50; the estimated material cost is $0.85.
4. Create a sales staff account using a fictional email (the `example.test` domain) and a password of your choice for this demo.
5. From "Inicio", open a shift with $10 in starting cash and select "Prueba en esta PC". Open the staff link in another browser tab.
6. Clock in, place an order for one unit and register $2.00 in cash plus $2.50 by transfer. Expected result: $4.50 revenue, $12.00 cash in the drawer, and 1.35 L plus 19 packages remaining.
7. Clock out, inspect the cash closing and review stock movements. Observe how inventory values remain hidden until temporarily authorized.

These are fictional example values intended to reproduce the workflow; they do not represent any business data.

## Validation

The automated tests run in isolation using temporary databases and synthetic credentials generated at runtime. To execute them:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
python tests/welcome_ui.py
python tests/inventory_privacy_ui.py
```

**Validation of this edition (Python 3.12 / Linux):** 51 automated domain and API-contract tests, 10 AppTest interface scripts, and a real-launcher smoke test returning HTTP 200 for the local dashboard and mobile API. Physical-network and Windows validation remains pending.

Test cases cover inventory and cash operations, mixed payments, cancellations, concurrency, retry behavior, roles and private inventory values. The `*_ui.py` files exercise specific views through Streamlit AppTest.

## Scope and limitations

This is a functional local prototype for demonstration and learning, not a hosted SaaS or certified accounting/tax system. It records operator-verified payments; it does not process transactions or issue tax documents. Stock costs are calculated per material using weighted averages, without automated physical batch traceability.

The administration dashboard listens only on localhost. The staff portal uses HTTP over the local network; **do not expose it to the Internet or deploy it on a public network**. An operational deployment requires HTTPS, network segmentation, security review, access policies, external backups and validation in the intended environment. Inventory value controls protect the interface; they do not encrypt the database or exported files. Keep databases, exports, backups and private logos outside the repository.

Test scenarios and this documentation do not certify security, availability or financial savings.

