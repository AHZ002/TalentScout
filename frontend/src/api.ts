
/**
 * Typed API client for the TalentScout FastAPI backend.
 * Keeps HTTP configuration and response validation in one place.
 */

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

// -----------------------------------------------------------------------------
// API response types
// -----------------------------------------------------------------------------

export interface Job {
  id: string;
  title: string;
  description: string;
  status: "draft" | "active" | "closed";
}

export interface GuidanceDocument {
  id: string;
  job_id: string;
  filename: string;
  content_type: string;
  storage_path: string | null;
  status: "processing" | "completed" | "failed";
}

export type EvaluationLevel =
  | "strong"
  | "adequate"
  | "partial"
  | "insufficient";

export interface CompetencyAssessment {
  name: string;
  performance: EvaluationLevel;
  evidence: string[];
  gaps: string[];
}

export interface AssessmentReport {
  overall_summary: string;
  competency_assessments: CompetencyAssessment[];
  strengths: string[];
  gaps: string[];
  follow_up_areas: string[];
  confidence: number;
}

export interface InterviewSession {
  id: string;
  job_id: string;
  status: string;
  current_question: string | null;
  interview_complete: boolean;
  report_pending: boolean;
  report_error: string | null;
  report_retryable: boolean;
  turn_count: number;
  assessment_report: AssessmentReport | null;
}

export interface InterviewStart extends InterviewSession {
  candidate_token: string;
}

export interface InterviewSessionSummary {
  id: string;
  job_id: string;
  status: string;
  created_at: string;
  report_pending: boolean;
  turn_count: number;
  assessment_report: AssessmentReport | null;
}

// -----------------------------------------------------------------------------
// API error types
// -----------------------------------------------------------------------------

export interface ApiErrorDetail {
  code: string;
  message: string;
  retryable: boolean;
}

export class ApiError extends Error {
  readonly status: number | null;
  readonly code: string;
  readonly retryable: boolean;

  constructor(
    message: string,
    options: {
      status: number | null;
      code: string;
      retryable: boolean;
    },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.retryable = options.retryable;
  }
}

// -----------------------------------------------------------------------------
// HTTP request handler
// -----------------------------------------------------------------------------

async function request<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);

  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      `Cannot reach TalentScout API at ${API_BASE_URL}. Check that the backend is running.`,
      {
        status: null,
        code: "api_unreachable",
        retryable: true,
      },
    );
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code = "api_error";
    let retryable = false;

    try {
      const body: {
        detail?: string | { msg?: string }[] | ApiErrorDetail;
      } = await response.json();

      if (typeof body.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body.detail)) {
        message = body.detail
          .map((item) => item.msg ?? "Invalid input")
          .join("; ");
        code = "validation_error";
      } else if (
        body.detail &&
        typeof body.detail === "object" &&
        "message" in body.detail
      ) {
        message = body.detail.message;
        code = body.detail.code;
        retryable = body.detail.retryable;
      }
    } catch {
      // Keep the HTTP status message when the server response isn't JSON.
    }

    throw new ApiError(message, {
      status: response.status,
      code,
      retryable,
    });
  }

  return (await response.json()) as T;
}

// -----------------------------------------------------------------------------
// API methods
// -----------------------------------------------------------------------------

export interface GuestSession {
  token: string;
  expires_at: string;
}

export function getGuestStatus(signal: AbortSignal) {
  return request<{ enabled: boolean }>("", "/guests/status", { signal });
}

export function startGuest(captcha: string) {
  return request<GuestSession>("", "/guests", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ captcha_token: captcha }),
  });
}

export function createApi(token: string) {
  function send<T>(path: string, init?: RequestInit) {
    return request<T>(token, path, init);
  }

  return {
    listJobs: () => send<Job[]>("/jobs"),

    createJob: (payload: { title: string; description: string }) =>
      send<Job>("/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),

    listGuidanceDocuments: (jobId: string) =>
      send<GuidanceDocument[]>(`/jobs/${jobId}/additional-interview-guidance`),

    listJobInterviews: (jobId: string) =>
      send<InterviewSessionSummary[]>(`/jobs/${jobId}/interviews`),

    uploadGuidanceDocument: (jobId: string, file: File) => {
      const body = new FormData();
      body.append("file", file);

      return send<GuidanceDocument>(`/jobs/${jobId}/additional-interview-guidance`, {
        method: "POST", body,
      });
    },

    startInterview: (jobId: string) =>
      send<InterviewStart>(`/jobs/${jobId}/interviews`, { method: "POST" }),

    renewCandidateAccess: (sessionId: string) =>
      send<{ candidate_token: string }>(`/interviews/${sessionId}/candidate-access`, { method: "POST" }),

    getInterview: (sessionId: string) => send<InterviewSession>(`/interviews/${sessionId}`),

    retryReport: (sessionId: string) =>
      send<InterviewSession>(`/interviews/${sessionId}/report`, { method: "POST" }),

    submitAnswer: (sessionId: string, candidateAnswer: string, expectedTurn: number) =>
      send<InterviewSession>(`/interviews/${sessionId}/answers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ candidate_answer: candidateAnswer, expected_turn: expectedTurn }),
      }),
  };
}

export type TalentScoutApi = ReturnType<typeof createApi>;
