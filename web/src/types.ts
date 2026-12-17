// Shapes returned by the student-facing API (see backend/app/main.py safe_* projections).

export interface CaseSummary {
  public_id: string; version: number; title: string; specialty: string;
  department_code: string | null; subspecialty_code: string | null;
  chief_complaint: string; review_status: string; starter?: boolean; practice_only?: boolean; advanced?: boolean; challenge?: boolean; workload?: string; skills?: string[]; department_terms?: string[];
  variants?: Record<string, { version: number; chief_complaint: string }>;
  patient?: { age: number | null; sex: string | null };
}
export interface SessionSummary {
  session_id: string; case: CaseSummary; sealed: boolean; sim_time_minutes: number; event_count: number;
  practice_origin?: string | null; practice_item?: string | null;
  summary_id: string; score_status: string | null;
  // Feedback publication state for the student: none | pending_teacher_review | teacher_reviewed | local_rules.
  feedback_status?: string;
}

// 考核条件（开训时冻结）：缺记录时各字段为「当时未记录」，由后端投影保证。
export interface AssessmentConditions {
  recorded: boolean; recorded_at?: number | null;
  assignment: { id: string | null; title: string };
  case: { public_id: string | null; title: string; version: number | null };
  rubric_fingerprint: string;
  rubric_digest: { item_id: string; stage: string; description: string; weight: number }[];
  // 正式考核进行中，服务端不返回逐项摘要。
  rubric_digest_withheld?: boolean;
  rubric_digest_notice?: string | null;
  hint_policy: string | null;
  hint_policy_label: string;
  model: Record<string, string>;
  model_effective_notice?: string | null;
}

// 教师复核页的“开训选定 vs 本次实际生效”配置摘要。
// 选定值只是服务器记录的模式/角色名，不是供应商型号；实际值按事件与回执逐条列出。
interface ModelReceipt {
  model: string; effort: string; elapsed_ms: number; total_tokens?: number; priority_stage?: string;
}
export interface EffectiveConfig {
  selected: {
    recorded: boolean;
    mode: string; patient_agent_name: string; feedback_agent_name: string;
    patient_protocol: string; feedback_protocol: string; note: string;
  };
  patient: {
    request_count: number;
    requests: { seq: number; event_id: string; receipt?: ModelReceipt; source: string; real_platform: boolean | null; tool_calls: string[] }[];
    sources: string[];
    notice: string;
  };
  feedback: {
    generated: boolean; receipt?: ModelReceipt; source: string; real_platform: boolean | null; tool_calls: string[]; notice: string;
  };
}
export interface Appeal {
  session_id: string; owner_id: string; appeal_id: number;
  item_ids: string[]; message: string; evidence_event_ids: string[]; created_at: number;
  status: "pending" | "resolved";
  decisions?: Pick<ScoreItem, "item_id" | "score" | "max_score" | "reason">[];
  resolved_by: string | null; resolved_revision: number | null; resolved_at: number | null;
}
export interface TodoEntry {
  kind: "appeal" | "needs_review" | "feedback_pending";
  kind_label: string; session_id: string; owner_id: string;
  username: string; display_name: string; class_name: string;
  public_id: string; case_version: number; case_title: string; score_status: string | null;
  detail: string; created_at: number | null;
}
export interface TrainingEvent {
  event_id: string; request_id: string; seq: number; action: string; intent: string | null; sim_time: number;
  state_after?: { clinical_state?: string };
  result: {
    reply_source?: string; review_question?: boolean; review_reason?: string; demeanor?: string; history_status?: string; answer?: string; advanced_minutes?: number; state?: string; executed?: boolean; planned?: boolean;
    exam_results?: { name: string; result: string | null }[]; clinical_updates?: string[]; diagnosis?: string;
    candidates?: DifferentialDraft[]; treatment?: { treatment_id: string; confirm_execution: boolean; parameters?: {rationale?:string} };
  };
}
export interface Order {
  can_repeat?: boolean; report_basis?: string;
  report_rows?: {label: string; value: string; reference?: string; flag?: string}[];
  state: string; exam_name: string; category?: string; cost?: number; catalog_id?: string | null; ordered_sim_time: number; sample_sim_time: number; return_sim_time: number;
  result: string | null; viewed: boolean;
  // Server verdict for a *ready* order: normal/abnormal by the case's explicit negative value,
  // "not_provided" for catalogue items the case never authored, "undeterminable" when the case
  // gives no explicit normal value. Null while pending/failed.
  classification?: "normal" | "abnormal" | "not_provided" | "undeterminable" | null;
}
export interface DifferentialDraft {
  candidate_id: string; supporting_evidence: string[]; opposing_evidence: string[]; evidence_event_ids: string[];
}
export interface TrainingState {
  communication?: {name:string; turns:number[]; suggestion:string}[];
  session_id: string; workflow: string; clinical_state: string; sim_time_minutes: number; case_notes: string;
  submissions: {
    diagnosis: string | null; differential: DifferentialDraft[];
    treatment: { treatment_id: string; treatment_name?: string; parameters?: { rationale?: string }; confirm_execution: boolean } | null;
  };
  latest_updates?: string[]; disclosed_fact_count: number; clinical_updates: string[]; orders: Order[]; events: TrainingEvent[];
  sealed: boolean; seal_seq: number | null; state_version: number; exam_cost_total?: number;
}
export interface Coverage {
  question_count: number; covered: number; total: number; notice: string;
  domains: { domain: string; label: string; asked: boolean; question_count: number; hint: string }[];
  hpi_elements: { label: string; asked: boolean }[];
  // Formal exam: the server removed the per-domain hints; the structure itself stays visible.
  hint_denied?: boolean;
}
export interface SessionDetail {
  patient_mode?: "spark" | "nexent" | "simulator" | "incomplete";
  reasoning_efforts?: string[];
  instant_reports?: boolean;
  state: TrainingState; case: CaseSummary; history_coverage: Coverage;
  options: {
    exams: CatalogExam[];
    treatments: { treatment_id: string; name: string }[];
    differentials: { candidate_id: string; label: string }[];
  };
  // Frozen assessment conditions projected by the server; absent on old responses.
  assessment?: AssessmentConditions;
}
export interface CatalogExam { exam_id: string; name: string; category: string; cost: number; minutes: number; baseline?: boolean; }
export interface ScoreItem {
  item_id: string; stage: string; hit: boolean; score: number; max_score: number;
  evidence_event_ids: string[]; reason: string; improvement: string;
  // Rubric wording attached by the score endpoint for display only.
  description?: string;
}
export interface ScoreSnapshot { session_id: string; total_score: number; max_score: number; status: string; items: ScoreItem[]; }

export const STAGES = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"] as const;
export const patientLine = (c: CaseSummary) =>
  [c.patient?.sex, c.patient?.age != null ? `${c.patient.age}岁` : null].filter(Boolean).join("  ") || "基本资料未记录";
export const CLINICAL_STATE: Record<string, { label: string; tone: string }> = {
  initial: { label: "平稳", tone: "ok" }, stabilized: { label: "好转", tone: "ok" },
  deteriorating: { label: "恶化中", tone: "bad" }, deteriorated: { label: "危重", tone: "bad" },
};
export const ITEM_LABEL: Record<string, string> = { exam_stewardship: "检查合理性" };

export const ORDER_STATE: Record<string, string> = {
  pending: "等待回报", ready: "已回报", failed: "检查失败", not_configured: "未配置结果", not_ordered: "尚未开立",
};
export const REVIEW_STATUS: Record<string, string> = {
  draft: "草稿", validated: "结构校验通过", under_review: "待医学审核", published: "已发布",
};

// 科室目录类型
export interface DepartmentCatalog {
  configured?: boolean;
  catalog_version?: string;
  scope?: string;
  departments: {
    code: string; name: string; enabled?: boolean;
    case_count?: number; version_count?: number; has_cases?: boolean;
    subspecialties: {
      code: string; name: string; enabled?: boolean;
      case_count?: number; version_count?: number; has_cases?: boolean;
    }[];
  }[];
}

export interface DepartmentCoverageCaseVersion {
  version: number;
  department_code: string | null;
  subspecialty_code: string | null;
  department_path: string;
  classification_source: string;
  review_status: string;
  review_status_short_label: string;
  review_status_label: string;
  medical_review_status_label: string;
  published: boolean;
  reviewer: string | null;
  review_date: string | null;
  reviewer_account_id: string | null;
  reviewer_qualification_id: string | null;
  medical_review_credential_complete: boolean;
  medical_review_completed: boolean;
  training_stopped: boolean;
  stop_reason: string | null;
  training_evidence: {
    kind: string; complete: boolean; exists: boolean; evidence_path: string;
    scope: string; limitations: string;
  }[];
  full_training_evidence: boolean;
  clinical_basis: {
    library_status: string;
    clinical_entry_count: number;
    covered_stages: string[];
    missing_clinical_stages: string[];
    basis_ids: string[];
  };
}

export interface DepartmentCoverageCase {
  public_id: string;
  case_id: string;
  specialty: string;
  department_code: string | null;
  subspecialty_code: string | null;
  department_path: string;
  classification_source: string;
  chief_complaint: string;
  learning_goals: string[];
  difficulty: string | null;
  difficulty_status: string;
  latest_version: number;
  versions: number[];
  version_count: number;
  latest: DepartmentCoverageCaseVersion;
  versions_detail: DepartmentCoverageCaseVersion[];
  has_full_training_evidence: boolean;
  latest_full_training_evidence: boolean;
  historical_full_training_evidence: boolean;
  has_medical_review: boolean;
  latest_medical_review_completed: boolean;
  historical_medical_review: boolean;
}

export interface DepartmentCoverage {
  catalog_version: string;
  scope: string;
  institution: {
    configured: boolean;
    status: string;
    enabled_departments: string[];
    enabled_subspecialties: string[];
    updated_by: string | null;
    updated_at: string | null;
  };
  totals: {
    level_1_selectable: number;
    level_2_selectable: number;
    level_2_reference_only: number;
    level_2_unresolved: number;
    level_2_public_reported: number;
    coded_rows_verified: number;
    candidate_unresolved: number;
    arithmetic_total: number;
    arithmetic_matches_public_total: boolean;
    official_item_confirmation: boolean;
    cases_unique: number;
    case_versions: number;
    departments_with_cases: number;
    subspecialty_paths_with_cases: number;
    cases_with_full_training_evidence: number;
    cases_with_latest_full_training_evidence: number;
    cases_with_medical_review: number;
    versions_with_full_training_evidence: number;
    versions_with_medical_review: number;
    selectable_level_1_without_cases: number;
    selectable_level_2_without_cases: number;
  };
  departments: {
    construction_priority?: string; organization?: {name?:string};
    code: string; name: string; level: number; catalog_status: string;
    enabled: boolean; enabled_state: string;
    case_ids: string[]; case_count: number; version_count: number;
    has_cases: boolean; has_full_training_evidence: boolean; has_medical_review: boolean;
    subspecialties: {
      construction_priority?: string; organization?: {name?:string; parent?:string};
      code: string; name: string; level: number; catalog_status: string;
      enabled: boolean; enabled_state: string;
      case_ids: string[]; case_count: number; version_count: number;
      has_cases: boolean; has_full_training_evidence: boolean; has_medical_review: boolean;
    }[];
  }[];
  reference_only: { code: string; name: string; kind: string; disposition: string }[];
  unresolved: { local_registration_code?:string; local_registration_source?:string; item_key: string; name: string; status: string; disposition: string }[];
  cases: DepartmentCoverageCase[];
}
export interface ScoreBasisSource {
  source_id: string;
  title: string;
  version_or_date: string;
  locator: string;
  located_reference?: string;
  url: string;
  relation?: string;
}

export interface ScoreBasisRecord {
  basis_id: string;
  title: string;
  kind: string;
  support: string;
  conditions: string;
  exceptions: string;
  sources: ScoreBasisSource[];
  source_quality: string;
  source_resolved: boolean;
  teaching_setting?: string;
  review_status: string;
  clinical_review_status: string;
  pending_questions: string[];
  revision: number;
  file: string;
}

export interface ScoreBasisItem {
  item_id: string;
  description: string;
  weight: number;
  status: string;
  source_quality: string[];
  missing_reason: string | null;
  basis: ScoreBasisRecord[];
  pending_questions: string[];
}

export interface ScoreBasisStage {
  stage: string;
  status: string;
  items: ScoreBasisItem[];
  pending_questions: string[];
}

export interface ScoreBasis {
  status: string;
  version?: number;
  notice: string;
  summary: {
    stage_count: number;
    item_count: number;
    items_with_clinical_source: number;
    items_with_specific_location: number;
    items_with_candidate_literature: number;
    items_existing_draft: number;
    items_missing: number;
    stages_with_specific_basis: number;
    stages_pending_clinical_review: number;
  };
  stages: ScoreBasisStage[];
  sources: ScoreBasisSource[];
}
