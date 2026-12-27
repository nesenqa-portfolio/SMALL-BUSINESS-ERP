"""Migraciones incrementales, transaccionales y compatibles con V1.0/V1.1."""
def migrate(c):
    c.execute("BEGIN IMMEDIATE")
    try:
        c.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied TEXT DEFAULT CURRENT_TIMESTAMP)")
        if not c.execute("SELECT 1 FROM schema_migrations WHERE version=1").fetchone():
            statements=[
                "CREATE TABLE IF NOT EXISTS branches(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE)",
                "INSERT OR IGNORE INTO branches(id,name) VALUES(1,'Principal')",
                "CREATE TABLE IF NOT EXISTS branding(id INTEGER PRIMARY KEY CHECK(id=1),logo BLOB,font TEXT NOT NULL DEFAULT 'Sans serif',background TEXT NOT NULL DEFAULT '#F8FAFC',accent TEXT NOT NULL DEFAULT '#2563EB')",
                "INSERT OR IGNORE INTO branding(id) VALUES(1)",
                "CREATE TABLE IF NOT EXISTS sale_payments(id INTEGER PRIMARY KEY,sale_id INTEGER NOT NULL REFERENCES sales(id),method TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>=0),UNIQUE(sale_id,method))",
                "INSERT OR IGNORE INTO sale_payments(sale_id,method,amount) SELECT id,method,total FROM sales",
                "CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,phone TEXT UNIQUE,active INTEGER NOT NULL DEFAULT 1)",
                "CREATE TABLE IF NOT EXISTS customer_points(id INTEGER PRIMARY KEY,customer_id INTEGER REFERENCES customers(id),sale_id INTEGER UNIQUE REFERENCES sales(id),points INTEGER NOT NULL)",
                "CREATE TABLE IF NOT EXISTS production_batches(id INTEGER PRIMARY KEY,date TEXT NOT NULL,output_id INTEGER REFERENCES ingredients(id),qty REAL NOT NULL,cost INTEGER NOT NULL,expiry TEXT,user_id INTEGER REFERENCES users(id),note TEXT,branch_id INTEGER NOT NULL DEFAULT 1 REFERENCES branches(id))",
                "CREATE TABLE IF NOT EXISTS production_inputs(batch_id INTEGER REFERENCES production_batches(id),ingredient_id INTEGER REFERENCES ingredients(id),qty REAL NOT NULL,unit_cost REAL NOT NULL,PRIMARY KEY(batch_id,ingredient_id))",
                "CREATE TABLE IF NOT EXISTS production_recipes(output_id INTEGER REFERENCES ingredients(id),ingredient_id INTEGER REFERENCES ingredients(id),qty REAL NOT NULL,PRIMARY KEY(output_id,ingredient_id))",
                "CREATE TABLE IF NOT EXISTS production_recipe_yields(output_id INTEGER PRIMARY KEY REFERENCES ingredients(id),qty REAL NOT NULL)",
                "CREATE TABLE IF NOT EXISTS purchase_attachments(purchase_id INTEGER PRIMARY KEY REFERENCES purchases(id),filename TEXT NOT NULL,mime TEXT NOT NULL,data BLOB NOT NULL)",
                "CREATE TABLE IF NOT EXISTS login_attempts(username TEXT PRIMARY KEY COLLATE NOCASE,failures INTEGER NOT NULL,locked_until REAL NOT NULL DEFAULT 0)",
            ]
            for sql in statements: c.execute(sql)
            alters={"sales":{"discount":"INTEGER NOT NULL DEFAULT 0","customer_id":"INTEGER REFERENCES customers(id)","branch_id":"INTEGER NOT NULL DEFAULT 1","order_status":"TEXT NOT NULL DEFAULT 'Entregado'"},
                    "sale_items":{"discount":"INTEGER NOT NULL DEFAULT 0"},
                    "users":{"branch_id":"INTEGER NOT NULL DEFAULT 1"},
                    "shifts":{"branch_id":"INTEGER NOT NULL DEFAULT 1"},
                    "ingredients":{"kind":"TEXT NOT NULL DEFAULT 'Materia prima'"},
                    "purchases":{"branch_id":"INTEGER NOT NULL DEFAULT 1"},
                    "movements":{"branch_id":"INTEGER NOT NULL DEFAULT 1"}}
            for table,cols in alters.items():
                existing={r[1] for r in c.execute(f"PRAGMA table_info({table})")}
                for name,definition in cols.items():
                    if name not in existing: c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            for sql in [
                "CREATE INDEX IF NOT EXISTS sales_date_status ON sales(date,status)",
                "CREATE INDEX IF NOT EXISTS sales_user_date ON sales(user_id,date)",
                "CREATE INDEX IF NOT EXISTS sales_shift_status ON sales(shift_id,status)",
                "CREATE INDEX IF NOT EXISTS sale_items_sale ON sale_items(sale_id)",
                "CREATE INDEX IF NOT EXISTS consumption_item ON consumption(sale_item_id)",
                "CREATE INDEX IF NOT EXISTS movements_ing_date ON movements(ingredient_id,date)",
                "CREATE INDEX IF NOT EXISTS purchases_supplier_date ON purchases(supplier_id,date)",
                "CREATE INDEX IF NOT EXISTS purchase_items_ingredient ON purchase_items(ingredient_id,purchase_id)",
                "CREATE INDEX IF NOT EXISTS purchase_payments_date ON purchase_payments(date)",
                "CREATE INDEX IF NOT EXISTS expenses_date ON expenses(date)",
                "CREATE INDEX IF NOT EXISTS attendance_employee_date ON attendance(employee_id,started)",
                "CREATE INDEX IF NOT EXISTS sale_payments_sale ON sale_payments(sale_id)",
            ]: c.execute(sql)
            c.execute("INSERT INTO schema_migrations(version) VALUES(1)")
        if not c.execute("SELECT 1 FROM schema_migrations WHERE version=2").fetchone():
            # Presentación de compra: opcional. El stock y las recetas conservan g/ml/u.
            for table,cols in {"ingredients":{"pack_name":"TEXT","pack_size":"REAL"},
                               "purchase_items":{"pack_name":"TEXT","pack_size":"REAL","pack_count":"INTEGER","pack_price":"REAL"}}.items():
                existing={r[1] for r in c.execute(f"PRAGMA table_info({table})")}
                for name,definition in cols.items():
                    if name not in existing: c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            c.execute("INSERT INTO schema_migrations(version) VALUES(2)")
        if not c.execute("SELECT 1 FROM schema_migrations WHERE version=3").fetchone():
            # Un pago por compra, con varios componentes; conserva montos históricos.
            c.execute("""CREATE TABLE IF NOT EXISTS purchase_payment_parts(
                payment_id INTEGER NOT NULL REFERENCES purchase_payments(id),
                method TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>=0),
                PRIMARY KEY(payment_id,method))""")
            c.execute("INSERT OR IGNORE INTO purchase_payment_parts SELECT id,method,amount FROM purchase_payments")
            c.execute("""CREATE TABLE IF NOT EXISTS expense_payment_parts(
                expense_id INTEGER NOT NULL REFERENCES expenses(id),
                method TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>=0),
                PRIMARY KEY(expense_id,method))""")
            c.execute("INSERT OR IGNORE INTO expense_payment_parts SELECT id,method,amount FROM expenses WHERE method!='Sin salida de caja'")
            c.execute("INSERT INTO schema_migrations(version) VALUES(3)")
        c.commit()
    except: c.rollback(); raise
