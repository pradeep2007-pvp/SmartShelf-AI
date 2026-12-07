-- SmartShelf AI Relational SQLite3 Schema
-- Source of truth for Users, Suppliers, Products, Batches, Sales, Sale_Items,
-- Stock_Movements, Alerts, Marketing_Campaigns, and AI_Recommendations.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS Users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(trim(name)) >= 2),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    auth_provider TEXT NOT NULL DEFAULT 'email' CHECK (auth_provider IN ('email', 'google')),
    role TEXT NOT NULL DEFAULT 'manager',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS Suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) >= 2),
    contact_name TEXT,
    email TEXT,
    phone TEXT,
    lead_time_days INTEGER NOT NULL DEFAULT 3 CHECK (lead_time_days >= 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS Products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL CHECK (length(trim(name)) >= 2),
    barcode TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL CHECK (length(trim(category)) >= 1),
    description TEXT NOT NULL DEFAULT '',
    aisle TEXT NOT NULL DEFAULT 'Unassigned',
    supplier_id INTEGER,
    purchase_cost REAL NOT NULL CHECK (purchase_cost > 0),
    selling_price REAL NOT NULL CHECK (selling_price > 0),
    low_stock_threshold INTEGER NOT NULL DEFAULT 15 CHECK (low_stock_threshold >= 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (supplier_id) REFERENCES Suppliers(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS Batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_number TEXT NOT NULL UNIQUE,
    product_id INTEGER NOT NULL,
    supplier_id INTEGER,
    manufacturing_date TEXT NOT NULL,
    expiry_date TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    purchase_cost REAL NOT NULL CHECK (purchase_cost > 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (expiry_date > manufacturing_date),
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
    FOREIGN KEY (supplier_id) REFERENCES Suppliers(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS Sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_number TEXT NOT NULL UNIQUE,
    user_id INTEGER,
    channel TEXT NOT NULL DEFAULT 'In-Store POS',
    total_amount REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    total_cost REAL NOT NULL DEFAULT 0 CHECK (total_cost >= 0),
    sold_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS Sale_Items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    batch_id INTEGER,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL CHECK (unit_price > 0),
    purchase_cost REAL NOT NULL CHECK (purchase_cost >= 0),
    line_total REAL NOT NULL CHECK (line_total >= 0),
    FOREIGN KEY (sale_id) REFERENCES Sales(id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE RESTRICT,
    FOREIGN KEY (batch_id) REFERENCES Batches(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS Stock_Movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    batch_id INTEGER,
    user_id INTEGER,
    movement_type TEXT NOT NULL CHECK (
        movement_type IN ('IN', 'OUT', 'ADJUSTMENT', 'QUARANTINE', 'EXPIRED_DISPOSAL')
    ),
    quantity_change INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES Batches(id) ON DELETE SET NULL,
    FOREIGN KEY (user_id) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS Alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    batch_id INTEGER,
    category TEXT NOT NULL CHECK (
        category IN ('expired', 'critical_expiry', 'high_risk', 'low_stock')
    ),
    severity TEXT NOT NULL CHECK (
        severity IN ('red', 'critical', 'orange', 'yellow', 'green')
    ),
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES Batches(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Marketing_Campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL CHECK (length(trim(title)) >= 2),
    channel TEXT NOT NULL,
    target_product_id INTEGER,
    related_product_id INTEGER,
    discount_pct REAL NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    expected_uplift TEXT,
    approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (
        approval_status IN ('pending', 'approved', 'rejected')
    ),
    campaign_status TEXT NOT NULL DEFAULT 'draft' CHECK (
        campaign_status IN ('draft', 'active', 'paused', 'completed')
    ),
    approved_by INTEGER,
    approved_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (target_product_id) REFERENCES Products(id) ON DELETE SET NULL,
    FOREIGN KEY (related_product_id) REFERENCES Products(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS AI_Recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    batch_id INTEGER,
    recommendation_type TEXT NOT NULL,
    recommended_action TEXT NOT NULL,
    rationale TEXT NOT NULL,
    discount_pct REAL NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    confidence_score REAL NOT NULL DEFAULT 0.85 CHECK (confidence_score >= 0 AND confidence_score <= 1),
    projected_impact TEXT,
    approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (
        approval_status IN ('pending', 'approved', 'rejected')
    ),
    approved_by INTEGER,
    approved_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES Batches(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_products_category ON Products(category);
CREATE INDEX IF NOT EXISTS idx_batches_product_expiry ON Batches(product_id, expiry_date);
CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON Sale_Items(sale_id);
CREATE INDEX IF NOT EXISTS idx_alerts_category_read ON Alerts(category, is_read);
CREATE INDEX IF NOT EXISTS idx_ai_rec_status ON AI_Recommendations(approval_status);

CREATE TABLE IF NOT EXISTS Daily_Inventory_Summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    summary_date TEXT NOT NULL UNIQUE,
    total_products INTEGER NOT NULL DEFAULT 0,
    total_batches INTEGER NOT NULL DEFAULT 0,
    total_sellable_units INTEGER NOT NULL DEFAULT 0,
    total_expired_units INTEGER NOT NULL DEFAULT 0,
    expired_alerts_count INTEGER NOT NULL DEFAULT 0,
    critical_alerts_count INTEGER NOT NULL DEFAULT 0,
    high_risk_alerts_count INTEGER NOT NULL DEFAULT 0,
    low_stock_alerts_count INTEGER NOT NULL DEFAULT 0,
    active_alerts_count INTEGER NOT NULL DEFAULT 0,
    summary_text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS Stock_Rotation_History (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    recommended_batch_id INTEGER NOT NULL,
    batch_number TEXT NOT NULL,
    remaining_quantity INTEGER NOT NULL,
    expiry_date TEXT NOT NULL,
    priority_level TEXT NOT NULL CHECK (
        priority_level IN ('immediate_attention', 'standard_fefo')
    ),
    action_taken TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
    FOREIGN KEY (recommended_batch_id) REFERENCES Batches(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Prevention_Strategy_Items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recommendation_id INTEGER NOT NULL UNIQUE,
    dedup_key TEXT NOT NULL UNIQUE,
    strategy_key TEXT NOT NULL CHECK (
        strategy_key IN (
            'fefo_rotation',
            'smart_discount',
            'combo_offer',
            'demand_forecast',
            'stock_redistribution',
            'smart_purchasing',
            'shelf_priority',
            'wastage_analysis'
        )
    ),
    risk_level TEXT NOT NULL,
    problem_identified TEXT NOT NULL,
    expected_benefit TEXT NOT NULL,
    estimated_financial_impact TEXT NOT NULL,
    FOREIGN KEY (recommendation_id) REFERENCES AI_Recommendations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Semantic_Vector_Links (
    vector_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_table TEXT NOT NULL CHECK (
        source_table IN (
            'Products',
            'Sales',
            'Daily_Inventory_Summaries',
            'Marketing_Campaigns',
            'AI_Recommendations'
        )
    ),
    source_id INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    indexed_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (source_table, source_id)
);

CREATE INDEX IF NOT EXISTS idx_semantic_links_source ON Semantic_Vector_Links(source_table, source_id);

CREATE TABLE IF NOT EXISTS Workflow_Execution_Logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uuid TEXT NOT NULL UNIQUE,
    trigger TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL CHECK (
        status IN ('running', 'completed', 'completed_with_warnings', 'failed')
    ),
    include_ai INTEGER NOT NULL DEFAULT 1 CHECK (include_ai IN (0, 1)),
    create_draft_campaigns INTEGER NOT NULL DEFAULT 1 CHECK (create_draft_campaigns IN (0, 1)),
    total_duration_ms REAL NOT NULL DEFAULT 0,
    stages_completed INTEGER NOT NULL DEFAULT 0,
    stages_failed INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS Workflow_Stage_Logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_run_id INTEGER NOT NULL,
    step_order INTEGER NOT NULL,
    stage_key TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('completed', 'degraded', 'failed', 'skipped')
    ),
    duration_ms REAL NOT NULL DEFAULT 0,
    metrics_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (workflow_run_id) REFERENCES Workflow_Execution_Logs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_workflow_stages_run ON Workflow_Stage_Logs(workflow_run_id, step_order);
