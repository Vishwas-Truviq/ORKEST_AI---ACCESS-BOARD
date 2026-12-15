-- Seed initial configurable Technology Packs and Capabilities
-- Safe to run multiple times (ON CONFLICT DO UPDATE).

INSERT INTO public.technology_packs (slug, name, description, is_active)
VALUES
  ('camunda', 'Camunda', 'Camunda 7 & 8 workflow automation, BPMN/DMN modeling, and migration capabilities.', true),
  ('temporal', 'Temporal', 'Temporal durable execution workflows, activities, schedules, and AI agents.', true),
  ('kogito', 'Kogito', 'Apache KIE Kogito cloud-native BPMN and DMN business automation on Quarkus/Spring Boot.', true)
ON CONFLICT (slug) DO NOTHING;

-- Camunda capabilities
INSERT INTO public.pack_capabilities (pack_id, slug, name, description, is_active)
SELECT id, v.slug, v.name, v.description, true
FROM public.technology_packs,
(VALUES
  ('camunda7-e2e', 'BRD to Camunda 7', 'Build end-to-end Camunda 7.24 workflow applications from BRD requirements.'),
  ('camunda8-e2e', 'BRD to Camunda 8', 'Build end-to-end Camunda 8 workflow applications from BRD requirements.'),
  ('camunda-c7-to-c8', 'Camunda 7 to Camunda 8', 'Migrate existing Camunda 7 models, forms, and Java delegates to Camunda 8.'),
  ('pega-to-camunda8', 'Pega to Camunda 8', 'Convert Pega RAP exports and rules to Camunda 8 applications.')
) AS v(slug, name, description)
WHERE public.technology_packs.slug = 'camunda'
ON CONFLICT (slug) DO UPDATE
SET name = EXCLUDED.name, description = EXCLUDED.description, is_active = true;

-- Temporal capabilities (unified: durable workflows + AI agents together)
INSERT INTO public.pack_capabilities (pack_id, slug, name, description, is_active)
SELECT id, v.slug, v.name, v.description, true
FROM public.technology_packs,
(VALUES
  ('temporal-e2e', 'BRD to Temporal', 'Build durable Temporal workflows, activities, AI agents, and replay tests from BRD requirements.')
) AS v(slug, name, description)
WHERE public.technology_packs.slug = 'temporal'
ON CONFLICT (slug) DO UPDATE
SET name = EXCLUDED.name, description = EXCLUDED.description, is_active = true;

-- Kogito capabilities
INSERT INTO public.pack_capabilities (pack_id, slug, name, description, is_active)
SELECT id, v.slug, v.name, v.description, true
FROM public.technology_packs,
(VALUES
  ('kogito-e2e', 'BRD to Kogito', 'Build Apache KIE Kogito BPMN/DMN applications on Quarkus or Spring Boot from BRD requirements.')
) AS v(slug, name, description)
WHERE public.technology_packs.slug = 'kogito'
ON CONFLICT (slug) DO UPDATE
SET name = EXCLUDED.name, description = EXCLUDED.description, is_active = true;
