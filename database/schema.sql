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
    unit TEXT NOT NULL DEFAULT 'Units',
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

-- ------------------------------------------------------------------
-- Expiry-Based Recipe Pairing & Combo Optimization Tables
-- ------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS Recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) >= 2),
    description TEXT NOT NULL DEFAULT '',
    preparation_instructions TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS Recipe_Ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    required_quantity REAL NOT NULL CHECK (required_quantity > 0),
    unit TEXT NOT NULL DEFAULT 'units',
    is_optional INTEGER NOT NULL DEFAULT 0 CHECK (is_optional IN (0, 1)),
    UNIQUE (recipe_id, product_id),
    FOREIGN KEY (recipe_id) REFERENCES Recipes(id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_recipe ON Recipe_Ingredients(recipe_id);
CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_product ON Recipe_Ingredients(product_id);

CREATE TABLE IF NOT EXISTS Recipe_Ingredient_Alternatives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_ingredient_id INTEGER NOT NULL,
    alternative_product_id INTEGER NOT NULL,
    approved INTEGER NOT NULL DEFAULT 1 CHECK (approved IN (0, 1)),
    UNIQUE (recipe_ingredient_id, alternative_product_id),
    FOREIGN KEY (recipe_ingredient_id) REFERENCES Recipe_Ingredients(id) ON DELETE CASCADE,
    FOREIGN KEY (alternative_product_id) REFERENCES Products(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_recipe_alts_ingredient ON Recipe_Ingredient_Alternatives(recipe_ingredient_id);

CREATE TABLE IF NOT EXISTS Recipe_Combos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id INTEGER NOT NULL,
    combo_name TEXT NOT NULL,
    total_cost REAL NOT NULL DEFAULT 0 CHECK (total_cost >= 0),
    normal_price REAL NOT NULL DEFAULT 0 CHECK (normal_price >= 0),
    suggested_price REAL NOT NULL DEFAULT 0 CHECK (suggested_price >= 0),
    discount_percentage REAL NOT NULL DEFAULT 0 CHECK (discount_percentage >= 0 AND discount_percentage <= 100),
    expected_combo_demand REAL NOT NULL DEFAULT 0 CHECK (expected_combo_demand >= 0),
    expected_revenue REAL NOT NULL DEFAULT 0,
    expected_profit REAL NOT NULL DEFAULT 0,
    expected_loss_avoided REAL NOT NULL DEFAULT 0,
    expected_unsold_quantity REAL NOT NULL DEFAULT 0,
    baseline_outcome REAL NOT NULL DEFAULT 0,
    combo_outcome REAL NOT NULL DEFAULT 0,
    incremental_benefit REAL NOT NULL DEFAULT 0,
    confidence_level TEXT NOT NULL DEFAULT 'low' CHECK (confidence_level IN ('high', 'medium', 'low')),
    recommendation_reason TEXT NOT NULL,
    ai_explanation TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Recommended' CHECK (
        status IN ('Recommended', 'Pending Approval', 'Approved', 'Active', 'Rejected', 'Expired')
    ),
    approved_by INTEGER,
    approved_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (recipe_id) REFERENCES Recipes(id) ON DELETE CASCADE,
    FOREIGN KEY (approved_by) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_recipe_combos_recipe ON Recipe_Combos(recipe_id);
CREATE INDEX IF NOT EXISTS idx_recipe_combos_status ON Recipe_Combos(status);

CREATE TABLE IF NOT EXISTS Recipe_Combo_Items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    combo_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    batch_id INTEGER,
    quantity REAL NOT NULL CHECK (quantity > 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    selling_price REAL NOT NULL CHECK (selling_price >= 0),
    expiry_date TEXT,
    is_at_risk INTEGER NOT NULL DEFAULT 0 CHECK (is_at_risk IN (0, 1)),
    FOREIGN KEY (combo_id) REFERENCES Recipe_Combos(id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES Batches(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_recipe_combo_items_combo ON Recipe_Combo_Items(combo_id);

-- ------------------------------------------------------------------
-- ML-Based Universal Document Learning & Product Import Tables
-- ------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS ML_Model_Versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_tag TEXT NOT NULL UNIQUE,
    algorithm TEXT NOT NULL DEFAULT 'hybrid-sbert-tfidf-sgd',
    training_examples_count INTEGER NOT NULL DEFAULT 0 CHECK (training_examples_count >= 0),
    verified_examples_count INTEGER NOT NULL DEFAULT 0 CHECK (verified_examples_count >= 0),
    validation_accuracy REAL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    notes TEXT NOT NULL DEFAULT '',
    trained_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS Document_Import_Jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    file_extension TEXT NOT NULL,
    detected_format TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (file_size_bytes >= 0),
    file_sha256 TEXT NOT NULL DEFAULT '',
    extraction_engine TEXT NOT NULL DEFAULT '',
    used_ocr INTEGER NOT NULL DEFAULT 0 CHECK (used_ocr IN (0, 1)),
    processing_status TEXT NOT NULL DEFAULT 'awaiting_confirmation' CHECK (
        processing_status IN ('processing', 'awaiting_confirmation', 'partially_imported', 'imported', 'failed')
    ),
    processing_stages_json TEXT NOT NULL DEFAULT '[]',
    detected_columns_json TEXT NOT NULL DEFAULT '[]',
    field_mappings_json TEXT NOT NULL DEFAULT '[]',
    total_rows_extracted INTEGER NOT NULL DEFAULT 0 CHECK (total_rows_extracted >= 0),
    valid_rows_count INTEGER NOT NULL DEFAULT 0 CHECK (valid_rows_count >= 0),
    invalid_rows_count INTEGER NOT NULL DEFAULT 0 CHECK (invalid_rows_count >= 0),
    imported_rows_count INTEGER NOT NULL DEFAULT 0 CHECK (imported_rows_count >= 0),
    rejected_rows_count INTEGER NOT NULL DEFAULT 0 CHECK (rejected_rows_count >= 0),
    model_version TEXT NOT NULL DEFAULT 'v1.0-base',
    error_message TEXT NOT NULL DEFAULT '',
    uploaded_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (uploaded_by) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_doc_import_jobs_status ON Document_Import_Jobs(processing_status);

CREATE TABLE IF NOT EXISTS Document_Field_Mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER,
    source_column TEXT NOT NULL,
    normalized_column TEXT NOT NULL,
    predicted_field TEXT NOT NULL DEFAULT 'ignore',
    target_field TEXT NOT NULL,
    confidence_score REAL NOT NULL DEFAULT 0.0 CHECK (confidence_score >= 0.0 AND confidence_score <= 1.0),
    confidence_tier TEXT NOT NULL DEFAULT 'low' CHECK (confidence_tier IN ('high', 'medium', 'low')),
    sample_values_json TEXT NOT NULL DEFAULT '[]',
    was_corrected INTEGER NOT NULL DEFAULT 0 CHECK (was_corrected IN (0, 1)),
    verified_by_manager INTEGER NOT NULL DEFAULT 0 CHECK (verified_by_manager IN (0, 1)),
    model_version TEXT NOT NULL DEFAULT 'v1.0-base',
    verified_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (job_id) REFERENCES Document_Import_Jobs(id) ON DELETE SET NULL,
    FOREIGN KEY (verified_by) REFERENCES Users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_doc_mappings_verified ON Document_Field_Mappings(verified_by_manager, normalized_column);

CREATE TABLE IF NOT EXISTS Product_Import_Rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    row_index INTEGER NOT NULL CHECK (row_index >= 0),
    original_row_json TEXT NOT NULL DEFAULT '{}',
    mapped_fields_json TEXT NOT NULL DEFAULT '{}',
    field_confidences_json TEXT NOT NULL DEFAULT '{}',
    validation_errors_json TEXT NOT NULL DEFAULT '[]',
    is_duplicate INTEGER NOT NULL DEFAULT 0 CHECK (is_duplicate IN (0, 1)),
    duplicate_reason TEXT NOT NULL DEFAULT '',
    row_status TEXT NOT NULL DEFAULT 'pending' CHECK (
        row_status IN ('pending', 'valid', 'invalid', 'imported', 'rejected', 'removed')
    ),
    imported_product_id INTEGER,
    imported_batch_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (job_id) REFERENCES Document_Import_Jobs(id) ON DELETE CASCADE,
    FOREIGN KEY (imported_product_id) REFERENCES Products(id) ON DELETE SET NULL,
    FOREIGN KEY (imported_batch_id) REFERENCES Batches(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_import_rows_job ON Product_Import_Rows(job_id);

-- ------------------------------------------------------------------
-- Asynchronous Background Workflow Job Tracking Tables
-- ------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS Workflow_Jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'completed', 'partially_completed', 'failed', 'cancelled')
    ),
    trigger TEXT NOT NULL DEFAULT 'manual',
    include_ai INTEGER NOT NULL DEFAULT 1 CHECK (include_ai IN (0, 1)),
    create_draft_campaigns INTEGER NOT NULL DEFAULT 1 CHECK (create_draft_campaigns IN (0, 1)),
    total_stages INTEGER NOT NULL DEFAULT 10 CHECK (total_stages >= 1),
    completed_stages INTEGER NOT NULL DEFAULT 0 CHECK (completed_stages >= 0),
    failed_stages INTEGER NOT NULL DEFAULT 0 CHECK (failed_stages >= 0),
    current_stage TEXT NOT NULL DEFAULT '',
    progress_percentage INTEGER NOT NULL DEFAULT 0 CHECK (progress_percentage >= 0 AND progress_percentage <= 100),
    params_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    module_outputs_json TEXT NOT NULL DEFAULT '{}',
    workflow_run_id INTEGER,
    started_at TEXT,
    completed_at TEXT,
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (workflow_run_id) REFERENCES Workflow_Execution_Logs(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_workflow_jobs_status ON Workflow_Jobs(status);

CREATE TABLE IF NOT EXISTS Workflow_Job_Stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    stage_number INTEGER NOT NULL CHECK (stage_number >= 1),
    stage_key TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'running', 'completed', 'failed', 'skipped')
    ),
    started_at TEXT,
    completed_at TEXT,
    execution_time REAL NOT NULL DEFAULT 0.0,
    result_summary TEXT NOT NULL DEFAULT '',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT NOT NULL DEFAULT '',
    UNIQUE (job_id, stage_number),
    FOREIGN KEY (job_id) REFERENCES Workflow_Jobs(job_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_workflow_job_stages_job ON Workflow_Job_Stages(job_id, stage_number);
