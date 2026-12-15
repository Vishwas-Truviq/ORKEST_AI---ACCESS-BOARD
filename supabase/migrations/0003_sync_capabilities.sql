-- Sync capabilities to match the exact product catalog:
--   Camunda:  BRD to Camunda 7, BRD to Camunda 8, Camunda 7 to Camunda 8, Pega to Camunda 8
--   Temporal: BRD to Temporal (unified)
--   Kogito:   BRD to Kogito

-- Remove deprecated seed entries if unused; otherwise deactivate them
DELETE FROM public.pack_capabilities
WHERE slug IN ('pega-to-camunda7', 'temporal-ai-agents')
  AND id NOT IN (SELECT capability_id FROM public.access_code_capabilities);

UPDATE public.pack_capabilities
SET is_active = false
WHERE slug IN ('pega-to-camunda7', 'temporal-ai-agents');

-- Ensure names & descriptions match
UPDATE public.pack_capabilities SET name = 'BRD to Camunda 7', description = 'Build end-to-end Camunda 7.24 workflow applications from BRD requirements.' WHERE slug = 'camunda7-e2e';
UPDATE public.pack_capabilities SET name = 'BRD to Camunda 8', description = 'Build end-to-end Camunda 8 workflow applications from BRD requirements.' WHERE slug = 'camunda8-e2e';
UPDATE public.pack_capabilities SET name = 'Camunda 7 to Camunda 8', description = 'Migrate existing Camunda 7 models, forms, and Java delegates to Camunda 8.' WHERE slug = 'camunda-c7-to-c8';
UPDATE public.pack_capabilities SET name = 'Pega to Camunda 8', description = 'Convert Pega RAP exports and rules to Camunda 8 applications.' WHERE slug = 'pega-to-camunda8';
UPDATE public.pack_capabilities SET name = 'BRD to Temporal', description = 'Build durable Temporal workflows, activities, AI agents, and replay tests from BRD requirements.' WHERE slug = 'temporal-e2e';
UPDATE public.pack_capabilities SET name = 'BRD to Kogito', description = 'Build Apache KIE Kogito BPMN/DMN applications on Quarkus or Spring Boot from BRD requirements.' WHERE slug = 'kogito-e2e';
