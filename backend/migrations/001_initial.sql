CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','paused','archived')),
  analysis_state TEXT NOT NULL DEFAULT 'not_started' CHECK(analysis_state IN ('not_started','queued','running','completed','failed','cancelled')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_sources (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  media_type TEXT NOT NULL,
  source_kind TEXT NOT NULL DEFAULT 'document' CHECK(source_kind IN ('description','document','repository','repository_file')),
  size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
  sha256 TEXT NOT NULL,
  storage_path TEXT NOT NULL,
  extracted_text TEXT NOT NULL DEFAULT '',
  inspected_status TEXT NOT NULL DEFAULT 'inspected' CHECK(inspected_status IN ('inspected','partial','unsupported','failed')),
  inventory_json TEXT NOT NULL DEFAULT '{}',
  export_approved INTEGER NOT NULL DEFAULT 0 CHECK(export_approved IN (0,1)),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sources_project_created ON project_sources(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_sources_hash ON project_sources(sha256);

CREATE TABLE IF NOT EXISTS requirements (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  source_id TEXT REFERENCES project_sources(id) ON DELETE SET NULL,
  requirement_key TEXT NOT NULL,
  description TEXT NOT NULL,
  classification TEXT NOT NULL CHECK(classification IN ('functional','nonfunctional','constraint','acceptance','unknown')),
  confidence TEXT NOT NULL CHECK(confidence IN ('high','medium','low')),
  status TEXT NOT NULL DEFAULT 'proposed' CHECK(status IN ('proposed','approved','rejected','needs_clarification','implemented','verified')),
  source_ref_json TEXT NOT NULL DEFAULT '{}',
  related_components_json TEXT NOT NULL DEFAULT '[]',
  validation_method TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(project_id, requirement_key)
);
CREATE INDEX IF NOT EXISTS idx_requirements_project_status ON requirements(project_id, status);
CREATE INDEX IF NOT EXISTS idx_requirements_project_class ON requirements(project_id, classification);

CREATE TABLE IF NOT EXISTS architecture_nodes (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  node_key TEXT NOT NULL,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  source_references_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  UNIQUE(project_id, node_key)
);
CREATE INDEX IF NOT EXISTS idx_architecture_project ON architecture_nodes(project_id);

CREATE TABLE IF NOT EXISTS components (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  architecture_node_id TEXT REFERENCES architecture_nodes(id) ON DELETE SET NULL,
  component_key TEXT NOT NULL,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  purpose TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  fields_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'not_started' CHECK(status IN ('not_started','ready','in_progress','awaiting_review','blocked','completed','failed','rejected')),
  assigned_to TEXT NOT NULL DEFAULT '',
  started_at TEXT,
  completed_at TEXT,
  implementation_notes TEXT NOT NULL DEFAULT '',
  limitations TEXT NOT NULL DEFAULT '',
  complexity TEXT NOT NULL DEFAULT 'medium' CHECK(complexity IN ('low','medium','high','unknown')),
  review_classification TEXT NOT NULL DEFAULT 'standard' CHECK(review_classification IN ('standard','specialized','research','review_required','unsupported')),
  review_note TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(project_id, component_key)
);
CREATE INDEX IF NOT EXISTS idx_components_project_status ON components(project_id, status);
CREATE INDEX IF NOT EXISTS idx_components_project_category ON components(project_id, category);

CREATE TABLE IF NOT EXISTS component_dependencies (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
  dependency_component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
  edge_type TEXT NOT NULL DEFAULT 'prerequisite' CHECK(edge_type IN ('prerequisite','shared_service','data_flow','api','integration')),
  rationale TEXT NOT NULL DEFAULT '',
  confidence TEXT NOT NULL DEFAULT 'medium' CHECK(confidence IN ('high','medium','low')),
  approved INTEGER NOT NULL DEFAULT 0 CHECK(approved IN (0,1)),
  created_at TEXT NOT NULL,
  CHECK(component_id <> dependency_component_id),
  UNIQUE(component_id, dependency_component_id, edge_type)
);
CREATE INDEX IF NOT EXISTS idx_dependencies_component ON component_dependencies(component_id);
CREATE INDEX IF NOT EXISTS idx_dependencies_dependency ON component_dependencies(dependency_component_id);

CREATE TABLE IF NOT EXISTS specifications (
  id TEXT PRIMARY KEY,
  component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','approved','superseded')),
  format TEXT NOT NULL DEFAULT 'markdown' CHECK(format IN ('markdown','json','yaml')),
  content_md TEXT NOT NULL,
  content_json TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT 'system',
  created_at TEXT NOT NULL,
  previous_spec_id TEXT REFERENCES specifications(id) ON DELETE SET NULL,
  UNIQUE(component_id, version)
);
CREATE INDEX IF NOT EXISTS idx_specifications_component_version ON specifications(component_id, version DESC);

CREATE TABLE IF NOT EXISTS providers (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('openai-compatible','ollama','llama.cpp','custom','anthropic','gemini')),
  endpoint TEXT NOT NULL,
  auth_type TEXT NOT NULL DEFAULT 'none' CHECK(auth_type IN ('none','bearer')),
  secret_ref TEXT,
  default_model TEXT NOT NULL DEFAULT '',
  timeout_seconds INTEGER NOT NULL DEFAULT 60 CHECK(timeout_seconds BETWEEN 3 AND 600),
  max_context INTEGER CHECK(max_context IS NULL OR max_context BETWEEN 256 AND 10000000),
  is_local INTEGER NOT NULL DEFAULT 0 CHECK(is_local IN (0,1)),
  enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
  last_test_at TEXT,
  last_test_status TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_providers_enabled ON providers(enabled);

CREATE TABLE IF NOT EXISTS provider_models (
  id TEXT PRIMARY KEY,
  provider_id TEXT NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
  model_id TEXT NOT NULL,
  display_name TEXT NOT NULL,
  capabilities_json TEXT NOT NULL DEFAULT '[]',
  max_context INTEGER,
  last_discovered_at TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(provider_id, model_id)
);
CREATE INDEX IF NOT EXISTS idx_provider_models_provider ON provider_models(provider_id);

CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
  specification_id TEXT NOT NULL REFERENCES specifications(id) ON DELETE RESTRICT,
  title TEXT NOT NULL,
  target_profile TEXT NOT NULL CHECK(target_profile IN ('general-coding-assistant','openai-compatible','claude-compatible','gemini-compatible','local-ollama','custom-provider','human-developer')),
  target_provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
  target_model_id TEXT NOT NULL DEFAULT '',
  prompt TEXT NOT NULL,
  prompt_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending_approval' CHECK(status IN ('pending_approval','approved','exported','in_progress','submitted','accepted','rejected','cancelled')),
  approved_at TEXT,
  exported_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_project_status ON tasks(project_id, status);
CREATE INDEX IF NOT EXISTS idx_tasks_component ON tasks(component_id);

CREATE TABLE IF NOT EXISTS task_deliverables (
  id TEXT PRIMARY KEY,
  task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
  component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('code','patch','artifact','test_result','implementation_note','manual_verification','other')),
  content TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL,
  result_status TEXT NOT NULL DEFAULT 'submitted' CHECK(result_status IN ('submitted','accepted','rejected')),
  notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deliverables_component ON task_deliverables(component_id);
CREATE INDEX IF NOT EXISTS idx_deliverables_task ON task_deliverables(task_id);

CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  object_type TEXT NOT NULL,
  object_id TEXT NOT NULL,
  action TEXT NOT NULL CHECK(action IN ('approved','rejected')),
  approved_by TEXT NOT NULL DEFAULT 'user',
  note TEXT NOT NULL DEFAULT '',
  content_hash TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_object ON approvals(object_type, object_id, created_at);

CREATE TABLE IF NOT EXISTS validation_runs (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  component_id TEXT REFERENCES components(id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('PASS','FAIL','NOT RUN','INCONCLUSIVE')),
  environment_json TEXT NOT NULL DEFAULT '{}',
  artifact_hash TEXT NOT NULL DEFAULT '',
  stdout TEXT NOT NULL DEFAULT '',
  stderr TEXT NOT NULL DEFAULT '',
  initiated_by TEXT NOT NULL DEFAULT 'user',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_validation_project_status ON validation_runs(project_id, status, created_at);

CREATE TABLE IF NOT EXISTS validation_results (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES validation_runs(id) ON DELETE CASCADE,
  component_id TEXT REFERENCES components(id) ON DELETE SET NULL,
  test_name TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('PASS','FAIL','NOT RUN','INCONCLUSIVE')),
  output TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '',
  environment_json TEXT NOT NULL DEFAULT '{}',
  artifact_hash TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_validation_results_run ON validation_results(run_id);

CREATE TABLE IF NOT EXISTS audit_events (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  timestamp TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  object_type TEXT NOT NULL,
  object_id TEXT NOT NULL,
  previous_version TEXT,
  new_version TEXT,
  content_hash TEXT NOT NULL DEFAULT '',
  previous_hash TEXT NOT NULL DEFAULT '',
  event_hash TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE(project_id, sequence)
);
CREATE INDEX IF NOT EXISTS idx_audit_project_sequence ON audit_events(project_id, sequence DESC);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_events(project_id, action);
CREATE TRIGGER IF NOT EXISTS audit_events_no_update BEFORE UPDATE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_events_no_delete BEFORE DELETE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END;

CREATE TABLE IF NOT EXISTS exports (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  format TEXT NOT NULL,
  selected_json TEXT NOT NULL DEFAULT '{}',
  approval_status TEXT NOT NULL DEFAULT 'approved' CHECK(approval_status IN ('pending','approved','rejected')),
  file_path TEXT NOT NULL,
  manifest_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exports_project_created ON exports(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS project_versions (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  snapshot_json TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  previous_version_id TEXT REFERENCES project_versions(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE(project_id, version)
);
CREATE INDEX IF NOT EXISTS idx_project_versions_project ON project_versions(project_id, version DESC);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed','cancelled')),
  progress INTEGER NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100),
  message TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '',
  cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1)),
  result_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status_updated ON jobs(status, updated_at);
CREATE INDEX IF NOT EXISTS idx_jobs_project_created ON jobs(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS analysis_proposals (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
  model_id TEXT NOT NULL DEFAULT '',
  source_selection_hash TEXT NOT NULL,
  response_text TEXT NOT NULL,
  response_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','rejected')),
  created_at TEXT NOT NULL,
  reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_analysis_proposals_project ON analysis_proposals(project_id, created_at DESC);

INSERT OR IGNORE INTO settings(key,value_json,updated_at) VALUES
('privacy', '{"telemetry":false,"analytics":false,"remote_transmission":"explicit_approval"}', strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('defaults', '{"task_profile":"general","theme":"dark","retention_days":0}', strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('sandbox', '{"enabled":false,"executor":"disabled"}', strftime('%Y-%m-%dT%H:%M:%fZ','now'));
