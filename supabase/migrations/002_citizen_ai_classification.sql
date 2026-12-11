-- Additive migration for Citizen AI Waste Classification & Segregation Guidance
-- Preserves all existing tables and columns cleanly.

ALTER TABLE waste_reports
    ADD COLUMN IF NOT EXISTS ai_predicted_category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS ai_confidence NUMERIC(5, 4),
    ADD COLUMN IF NOT EXISTS citizen_corrected_category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS effective_waste_category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS needs_human_review BOOLEAN NOT NULL DEFAULT false;

ALTER TABLE ai_analyses
    ADD COLUMN IF NOT EXISTS citizen_corrected BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS citizen_corrected_category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS is_overridden BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS overridden_category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS overridden_priority VARCHAR(20),
    ADD COLUMN IF NOT EXISTS override_reason TEXT,
    ADD COLUMN IF NOT EXISTS overridden_by UUID REFERENCES profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS overridden_at TIMESTAMPTZ;
