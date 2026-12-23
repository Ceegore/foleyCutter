-- Additive Spalten fuer den Request-Dienst. Wird vom Produkt-Integrator
-- in eine zukuenftige Migration uebernommen. Kein user_version-Wechsel hier.

ALTER TABLE request ADD COLUMN mapping_rule TEXT;
ALTER TABLE request ADD COLUMN input_json TEXT;
ALTER TABLE request ADD COLUMN input_hash TEXT;
ALTER TABLE request ADD COLUMN source_names_json TEXT;
ALTER TABLE request ADD COLUMN scope TEXT;
ALTER TABLE assignment ADD COLUMN request_generation INTEGER;
ALTER TABLE assignment ADD COLUMN mapping_rule TEXT;
ALTER TABLE candidate ADD COLUMN request_key TEXT;
