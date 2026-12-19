export type Scope = {
  school: string;
  college: string;
  major: string;
  admission_year: number;
  source_version: string;
  source: string;
};
export type Plan = {
  rule_version_id: string;
  source_release_id: string;
  content_sha256: string;
  scope_key: string;
  scope: Scope;
  minimum_credits: string;
  courses: number;
  review_status: string;
  preview: boolean;
  limitations: string[];
};
export type Citation = {
  id: string;
  text: string;
  locator: string;
  rule_version_id: string;
  source_release_id: string;
  source_manifest_sha256: string;
  score: number | null;
};
export type Course = {
  rule_version_id: string;
  course_id: string;
  code: string;
  name: string;
  credits: string;
  nature: string;
  category: string;
  academic_year?: string;
  semester?: number;
  path: string[];
  locator: string;
};
export type Comparison = {
  plans: {
    rule_version_id: string;
    scope: Scope;
    minimum_credits: string;
    course_rows: number;
    review_status?: string;
    requirements?: {
      path: string[];
      locator: string;
      required_credits: string | null;
      pending: string[];
      evidence: string;
      notes: string[];
    }[];
    core_courses?: {
      name: string;
      code: string;
      locator: string;
      credits: string;
      only_core_here: boolean;
    }[];
    blocking_issues?: string[];
  }[];
  common_codes: string[];
  all_courses: Record<string, Course[]>;
  same_code_differences: Record<string, Course[]>;
  same_name_different_codes: Record<string, Course[]>;
  limitations: string[];
};
export type StudyResult = {
  rule_version_id: string;
  scope?: Scope;
  credited_unique_total: string;
  overall: string;
  input_rows: number;
  unique_input_codes: number;
  limitations: string[];
  diagnostics: { code: string; reason: string }[];
  rules: {
    rule_id: string;
    gap_credits?: string | null;
    outstanding_courses?: {
      code: string;
      name: string;
      credits: string;
      locator: string;
      status: string;
      academic_year: string;
      semester: number;
    }[];
    path: string[];
    locator: string;
    state: string;
    credited_credits: string;
    required_credits: string | null;
    reasons: string[];
  }[];
};
export type Answer = {
  run_id: string;
  question: string;
  answer: string;
  mode: string;
  stop_reason: string | null;
  conversation_id?: string;
  study_snapshot_id?: string | null;
  pinned_versions?: { rule_version_id: string; scope?: Scope }[];
  citations: Citation[];
  citation_ids: string[];
  tool_trace: {
    tool: string;
    status: string;
    duration_ms: number;
    result: unknown;
  }[];
  artifacts: { comparison?: Comparison; study?: StudyResult };
  duration_ms: number;
  preview: boolean;
};
export type User = { id: string; username: string; role: "member" | "admin" };
export type Run = {
  run_id: string;
  status: string;
  response: Answer | { error: string } | null;
};
export type Api = <T>(path: string, options?: RequestInit) => Promise<T>;
