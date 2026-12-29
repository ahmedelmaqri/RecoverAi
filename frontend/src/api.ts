// Client de l'API RecoverAI : jeton de session, erreurs lisibles, types des réponses.

const BASE = `${import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api"}/v1`;
const TOKEN_KEY = "recoverai.token";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// sessionStorage : la session se termine avec l'onglet.
export const session = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

export const SESSION_EXPIRED = "recoverai:session-expired";

function detailOf(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d?.msg).filter(Boolean).join(" ; ");
  return `Le serveur a répondu ${status}.`;
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const token = session.get();
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers: {
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "L'API ne répond pas. Vérifiez que le backend est démarré.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    if (response.status === 401 && token) {
      session.clear();
      window.dispatchEvent(new Event(SESSION_EXPIRED));
    }
    throw new ApiError(response.status, detailOf(data, response.status));
  }
  return response;
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body);
  return (response.status === 204 ? null : await response.json().catch(() => null)) as T;
}

export async function downloadDataset() {
  const response = await send("GET", "/ml/dataset.csv");
  if (!response.headers.get("content-type")?.startsWith("text/csv")) throw new Error("Le fichier CSV est indisponible.");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = response.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1]
    ?? "recoverai-dataset-" + new Date().toISOString().slice(0, 10) + ".csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export const get = <T>(path: string) => request<T>("GET", path);
export const post = <T>(path: string, body: unknown = {}) => request<T>("POST", path, body);
export const patch = <T>(path: string, body: unknown) => request<T>("PATCH", path, body);

export interface Page<T> { items: T[]; total: number; limit: number; offset: number }
export interface ModelStatus {
  status: "loaded" | "missing" | "unreadable";
  version: string | null;
  info: {
    algorithm: string; trees: number; classes: string[]; features: string[];
    seed: number | null; dataset: string | null; test_macro_f1: number | null; card_compatible: boolean;
  } | null;
}
export interface DatasetOverview {
  message: string | null; rows: number; rows_per_label: Record<string, number>; faults_per_label: Record<string, number>;
  normal_seconds: number; min_normal_seconds: number; min_faults_per_class: number;
  meets_minimums: { normal_hours: boolean; faults_per_class: boolean };
  excluded_runs: { failed: number; unfinished: number; remediation: number; no_window: number };
  window_seconds: number; min_samples: number; collection_interval_seconds: number;
  split_preview: { train: number; validation: number; test: number };
  last_window: string | null;
}
export interface User { id: number; email: string; full_name: string | null; role: "admin" | "operator" }
export interface Account extends User { is_active: boolean; created_at: string; updated_at: string }
export interface UserPage extends Page<Account> {
  counts: { total: number; active: number; active_admins: number };
}

export interface Sample {
  collected_at: string; restart_count: number | null; status: string; state: string | null; health: string | null;
  cpu_percent: number | null; memory_percent: number | null; log_error_count: number | null;
}
export interface Check {
  checked_at: string; success: boolean; status_code: number | null; latency_ms: number | null;
  error: string | null; dependencies: Record<string, string> | null;
}
export interface Overview {
  maintenance: boolean;
  open_incident_ids: number[];
  container_id: number; name: string; application: string; application_id: number;
  baseline_state: "collecting" | "learning" | "ready"; latest_sample: Sample | null; latest_health_check: Check | null;
}
export interface Metrics { container_id: number; samples: Sample[]; health_checks: Check[] }

export interface Container {
  labels: Record<string, string>; ports: string[]; restart_count: number; last_seen_at: string | null;
  id: number; name: string; image: string; service_name: string | null; state: string; health: string | null;
  maintenance: boolean; is_monitored: boolean; is_remediation_allowed: boolean; is_chaos_target: boolean;
}
export interface Application {
  id: number; name: string; status: "PENDING" | "VALIDATED" | "REJECTED" | "INACTIVE";
  environment: { id: number; name: string }; container_count: number;
}
export interface ApplicationDetail extends Application { containers: Container[] }
export interface Environment {
  id: number; name: string; description: string | null; is_production: boolean; auto_remediate_low_risk: boolean;
  policy: { low_risk: "automatic" | "approval"; high_risk: "approval" | "admin_approval" };
  applications: Pick<Application, "id" | "name" | "status">[];
}
export interface Preferences {
  collection_interval_seconds: number; cpu_threshold: number; memory_threshold: number;
  remediation_verify_seconds: number; notifications_enabled: boolean;
}

export interface Alert {
  id: number; container_id: number; detected_at: string; detector: "rule" | "zscore"; code: string;
  severity: string; message: string; zscore: number | null; low_confidence: boolean;
}
export interface IncidentEvent {
  id: number; created_at: string; kind: string; from_status: string | null; to_status: string | null;
  comment: string | null; user_name: string | null;
}
export interface Incident {
  id: number; application_id: number; application: string; title: string; status: string; severity: string;
  detected_at: string; last_alert_at: string; resolved_at: string | null; closed_at: string | null; alert_count: number;
}
export interface IncidentDetail extends Incident { alerts: Alert[]; events: IncidentEvent[] }

export interface Diagnosis {
  id: number; created_at: string; cause: string | null; score: number | null; uncertain: boolean; message: string;
  alternatives: { cause: string; score: number }[];
  evidence: {
    rules?: { code: string; message: string }[];
    anomalies?: { metric: string; value: number; zscore: number; message: string }[];
    logs?: string[];
  };
  top_features: { feature: string; importance: number; value: number | null }[];
  model_version: string | null;
}
export interface Recommendation {
  action_code: string; name: string; description: string; container_id: number; container_name: string;
  reason: string; risk_level: string; success_rate: number | null; past_executions: number;
  requires_approval: boolean; available: boolean; blocked_by: string[];
}
type Point = { ok: boolean | null };
export interface VerificationCheck {
  at: string; ok: boolean; target?: Point; service?: Point; http?: Point; metrics?: Point; errors?: Point;
}
export interface Remediation {
  id: number; incident_id: number; action_code: string; action_name: string; container_id: number;
  container_name: string; status: string; risk_level: string; origin: "user" | "policy";
  requested_at: string; approved_at: string | null; started_at: string | null; executed_at: string | null;
  recovered_at: string | null; finished_at: string | null; seconds_since_detection: number | null; attempts: number;
  logs: { at: string; message: string; kind?: string }[]; error: string | null; approval_id: number | null;
  verification: { recovered: boolean; checks: VerificationCheck[] } | null;
}
export interface Approval {
  id: number; status: string; created_at: string; decided_at: string | null; comment: string | null;
  cause: string | null; cause_score: number | null; incident_title: string; environment: string;
  remediation: Remediation;
}
export interface Scenario {
  code: string; label: string; name: string; description: string; target_service: string;
  min_duration_seconds: number; max_duration_seconds: number;
}
export interface ChaosRun {
  id: number; scenario_code: string; label: string; container_id: number; container_name: string;
  campaign: string | null; status: string; created_at: string; fault_started_at: string | null;
  fault_ended_at: string | null; error: string | null;
}
export interface AuditEntry {
  id: number; created_at: string; user_email: string | null; action: string; target_type: string | null;
  target_id: number | null; details: Record<string, unknown>;
}

export interface DetectionScore {
  tp: number; fn: number; fp: number; precision: number; recall: number; f1: number; normal_hours: number;
  false_alerts_per_hour: number; mttd_seconds: number | null;
}
export interface DiagnosisScore {
  macro_f1: number; accuracy: number; labels: string[]; confusion_matrix: number[][];
  per_class: Record<string, { precision: number; recall: number; f1: number; support: number }>;
}
export interface RecoveryBlock {
  faults: number; cause_correct: number; recovered: number; not_recovered: number;
  mttr_mean_seconds: number | null; mttr_min_seconds: number | null; mttr_max_seconds: number | null;
}
export interface Results {
  evaluation: {
    dataset?: string; evaluated_at: string | null;
    detection: { b1_fixed_thresholds: DetectionScore; recoverai: DetectionScore; h1_met: boolean } | null;
    diagnosis: { random_forest: DiagnosisScore; b1_rules: DiagnosisScore; h2_met: boolean; test_windows: number;
      train_windows?: number;
      random_forest_per_fault?: { correct: number; faults: number };
      b1_rules_per_fault?: { correct: number; faults: number };
    };
  } | null;
  recovery: { campaign: string; summary: Record<string, RecoveryBlock> } | null;
  baseline_b0: { seed: number; window_seconds: number; summary: Record<string, Omit<RecoveryBlock, "cause_correct">> } | null;
}

export interface IncidentNotice {
  id: number; created_at: string; incident_id: number; title: string; application: string;
  to_status: string; read: boolean;
}
export interface NoticePage extends Page<IncidentNotice> { unread: number }

export interface LogLine {
  at: string | null;
  level: "info" | "warn" | "error" | "debug" | "other";
  message: string;
}
export interface ContainerLogs { container_id: number; fetched_at: string; lines: LogLine[] }
