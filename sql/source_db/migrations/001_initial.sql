-- Migration: 001_initial
-- Creates the source DWH simulation schema in pricing_source_db.
-- Mirrors the real masked_input_dataset.csv export: ~234,354 transaction rows
-- across the 30 columns the source DWH actually produces (the CSV is the
-- source of truth). All writes use TRUNCATE + INSERT for idempotency.

-- Migration tracking table (must exist before anything else)
IF NOT EXISTS (SELECT 1 FROM sys.tables WHERE name = '_migration_log')
CREATE TABLE _migration_log (
    migration_id   INT          IDENTITY(1,1) PRIMARY KEY,
    script_name    VARCHAR(200) NOT NULL UNIQUE,
    applied_at     DATETIME2    NOT NULL DEFAULT SYSUTCDATETIME()
);

IF EXISTS (SELECT 1 FROM _migration_log WHERE script_name = '001_initial') RETURN;

-- ── pricing_transactions ─────────────────────────────────────────────────────
-- One row per transaction (invoice line). The natural grain is NOT unique on
-- (kpn, vpareadescription, distysegment, dateperiod) — there are many rows per
-- product/period — so idempotency is TRUNCATE + INSERT, not MERGE.
-- Column names and nullability mirror masked_input_dataset.csv exactly,
-- including `hier_lev1` (note: not hier_level1) and the hdi_* elasticity bounds.
CREATE TABLE pricing_transactions (
    id                          BIGINT IDENTITY(1,1) PRIMARY KEY,

    -- Grain / keys
    dateperiod                  INT             NOT NULL,  -- YYYYMM
    [date]                      DATE            NULL,
    kpn                         VARCHAR(50)     NOT NULL,
    invoicenumber               VARCHAR(50)     NULL,
    vpareadescription           VARCHAR(100)    NOT NULL,
    distysegment                VARCHAR(50)     NOT NULL,

    -- Price and volume
    rslpriceusd                 FLOAT           NULL,
    quantity                    FLOAT           NULL,
    into_stock_price            FLOAT           NULL,
    is_discounted               BIT             NOT NULL DEFAULT 0,

    -- Cost columns — structural nulls expected (see CLAUDE.md §7):
    --   current_cost_orders ~49% null, current_cost_orders_added ~31% null,
    --   current_cost_master <1% null.
    current_cost_master         FLOAT           NULL,
    current_cost_orders         FLOAT           NULL,
    current_cost_orders_added   FLOAT           NULL,
    current_cost_auth           FLOAT           NULL,
    variablecostabb             FLOAT           NULL,

    -- Product hierarchy (hier_lev1 ~1% null ... hier_level6 ~12% null; valid)
    hier_lev1                   VARCHAR(100)    NULL,
    hier_level2                 VARCHAR(100)    NULL,
    hier_level3                 VARCHAR(100)    NULL,
    hier_level4                 VARCHAR(100)    NULL,
    hier_level5                 VARCHAR(100)    NULL,
    hier_level6                 VARCHAR(100)    NULL,
    lvl2_3_4_5_kpn              VARCHAR(100)    NULL,
    lvl2                        VARCHAR(100)    NULL,
    lvl3                        VARCHAR(100)    NULL,
    lvl4                        VARCHAR(100)    NULL,
    lvl5                        VARCHAR(100)    NULL,

    -- Elasticity estimates and 94% HDI bounds
    elasticity_mean             FLOAT           NULL,
    elasticity_sd               FLOAT           NULL,
    [hdi_3%_elasticity]         FLOAT           NULL,
    [hdi_97%_elasticity]        FLOAT           NULL,

    loaded_at                   DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
);

CREATE INDEX IX_pricing_transactions_kpn_segment
    ON pricing_transactions (kpn, vpareadescription, distysegment);

CREATE INDEX IX_pricing_transactions_dateperiod
    ON pricing_transactions (dateperiod);

INSERT INTO _migration_log (script_name) VALUES ('001_initial');
