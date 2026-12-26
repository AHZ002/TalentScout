
/**
 * TalentScout MVP interface.
 * Provides recruiter job management, guidance-document uploads,
 * and a candidate-facing adaptive interview experience.
 */

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ApiError,
  createApi,
  getGuestStatus,
  type AssessmentReport,
  type GuidanceDocument,
  type InterviewSession,
  type InterviewSessionSummary,
  type Job,
  type GuestSession,
  type TalentScoutApi,
} from "./api";
import { MarkdownText } from "./MarkdownText";
import { GuestAccess } from "./GuestAccess";
import "./App.css";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "An unexpected error occurred.";
}

function formatInterviewDate(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString();
}

function AssessmentList({
  title,
  items,
  emptyMessage,
}: {
  title: string;
  items: string[];
  emptyMessage: string;
}) {
  return (
    <section className="assessment-section">
      <h3>{title}</h3>

      {items.length > 0 ? (
        <ul className="assessment-list">
          {items.map((item, index) => (
            <li key={`${index}-${item}`}><MarkdownText>{item}</MarkdownText></li>
          ))}
        </ul>
      ) : (
        <p className="assessment-empty">{emptyMessage}</p>
      )}
    </section>
  );
}

function AssessmentReportView({ report }: { report: AssessmentReport }) {
  const confidencePercent = Math.round(report.confidence * 100);

  return (
    <div className="assessment-report">
      <header className="assessment-header">
        <div>
          <p className="eyebrow">ASSESSMENT REPORT</p>
          <h2>Interview assessment</h2>
        </div>

        <div className="assessment-confidence">
          <strong>{confidencePercent}%</strong>
          <span>Assessment confidence</span>
        </div>
      </header>

      <MarkdownText className="assessment-summary">{report.overall_summary}</MarkdownText>

      <section className="assessment-section">
        <h3>Competency breakdown</h3>

        <div className="competency-grid">
          {report.competency_assessments.map((assessment) => (
            <article className="competency-card" key={assessment.name}>
              <div className="competency-heading">
                <h4><MarkdownText inline>{assessment.name}</MarkdownText></h4>

                <span
                  className={`rating-badge rating-${assessment.performance}`}
                >
                  {assessment.performance}
                </span>
              </div>

              <div className="competency-evidence">
                <div>
                  <h5>Evidence</h5>

                  {assessment.evidence.length > 0 ? (
                    <ul className="assessment-list">
                      {assessment.evidence.map((item, index) => (
                        <li key={`${index}-${item}`}><MarkdownText>{item}</MarkdownText></li>
                      ))}
                    </ul>
                  ) : (
                    <p className="assessment-empty">
                      No sufficient evidence recorded.
                    </p>
                  )}
                </div>

                <div>
                  <h5>Areas to improve</h5>

                  {assessment.gaps.length > 0 ? (
                    <ul className="assessment-list">
                      {assessment.gaps.map((item, index) => (
                        <li key={`${index}-${item}`}><MarkdownText>{item}</MarkdownText></li>
                      ))}
                    </ul>
                  ) : (
                    <p className="assessment-empty">
                      No specific gaps recorded.
                    </p>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      <div className="assessment-columns">
        <AssessmentList
          title="Strengths"
          items={report.strengths}
          emptyMessage="No strengths were recorded."
        />

        <AssessmentList
          title="Overall gaps"
          items={report.gaps}
          emptyMessage="No overall gaps were recorded."
        />

        <AssessmentList
          title="Recommended follow-ups"
          items={report.follow_up_areas}
          emptyMessage="No follow-up areas were identified."
        />
      </div>
    </div>
  );
}

function InterviewView({ sessionId, api }: { sessionId: string; api: TalentScoutApi }) {
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [answer, setAnswer] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function refresh() {
    try {
      const result = await api.getInterview(sessionId);
      if (result.turn_count !== session?.turn_count || result.interview_complete) {
        setAnswer("");
      }
      setSession(result);
      setError("");
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }

useEffect(() => {
  let cancelled = false;

  api
    .getInterview(sessionId)
    .then((result) => {
      if (!cancelled) {
        setSession(result);
        setError("");
      }
    })
    .catch((cause: unknown) => {
      if (!cancelled) {
        setError(errorMessage(cause));
      }
    })
    .finally(() => {
      if (!cancelled) {
        setLoading(false);
      }
    });

  return () => {
    cancelled = true;
  };
}, [api, sessionId]);

  async function submitTurn() {
    if (!session || submitting) return;
    if (!session.report_pending && (!session.current_question || !answer.trim())) return;

    setSubmitting(true);
    setError("");
    try {
      const updated = session.report_pending
        ? await api.retryReport(sessionId)
        : await api.submitAnswer(sessionId, answer.trim(), session.turn_count);
      setSession(updated);
      setAnswer("");
      if (updated.interview_complete && "BroadcastChannel" in window) {
        const channel = new BroadcastChannel("talentscout.history");
        channel.postMessage("completed");
        channel.close();
      }
    } catch (cause) {
      setError(cause instanceof ApiError && cause.code === "api_unreachable"
        ? "We didn’t receive a response. Reload the interview to check what was saved before retrying."
        : errorMessage(cause));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="candidate-shell">
      <header className="topbar">
        <a className="brand" href="#/">TalentScout</a>
        <span className="muted">Technical screening</span>
      </header>

      <section className="panel interview-panel">
        <p className="eyebrow">CANDIDATE INTERVIEW</p>
        {loading ? <p>Loading interview…</p> : null}
        {error ? (
          <div className="alert error">
            <p>{error}</p>
            <button className="button secondary" onClick={() => void refresh()}>
              Reload interview
            </button>
          </div>
        ) : null}

        {session && !loading ? (
          <>
            <div className="progress-row">
              <span>{session.interview_complete || session.report_pending ? `${session.turn_count} answered` : `Question ${session.turn_count + 1}`}</span>
              <span className="status-pill">
                {session.interview_complete ? "Completed" : session.report_pending ? "Report pending" : "In progress"}
              </span>
            </div>

            {session.report_pending ? (
              <section className="completion" aria-live="polite">
                <h1 className="question-heading">All answers saved</h1>
                <p className="muted">
                  {session.report_error ?? "Your assessment is not ready yet."}
                  {" "}You don’t need to answer any questions again.
                </p>
                {session.report_retryable ? (
                  <button className="button primary" disabled={submitting} onClick={() => void submitTurn()}>
                    {submitting ? "Generating report…" : "Retry assessment report"}
                  </button>
                ) : <p>Please contact the interviewer for help with your report.</p>}
              </section>
            ) : session.interview_complete ? (
              <section className="completion">
                <div className="completion-mark">✓</div>
                <h1>Interview completed</h1>
                <p className="muted">
                  The interview is complete. Here is a summary of the assessment and
                  the evidence collected during the interview.
                </p>
                {session.assessment_report ? (
                  <AssessmentReportView report={session.assessment_report} />
                ) : (
                  <div className="alert error">
                    <p>The interview is complete, but no assessment report was returned.</p>
                  </div>
                )}
                <a className="button secondary" href="#/">Back to TalentScout</a>
              </section>
            ) : (
              <>
                <h1 className="question-heading">Your next question</h1>
                {session.current_question ? (
                  <MarkdownText className="question-card">{session.current_question}</MarkdownText>
                ) : (
                  <div className="alert error">
                    The interview has no current question. Please contact the recruiter.
                  </div>
                )}

                <form className="answer-form" onSubmit={(event) => {
                  event.preventDefault();
                  void submitTurn();
                }}>
                  <label htmlFor="candidate-answer">Your answer</label>
                  <textarea
                    id="candidate-answer"
                    value={answer}
                    onChange={(event) => setAnswer(event.target.value)}
                    placeholder="Explain your approach, reasoning, and relevant examples…"
                    rows={7}
                    required
                    minLength={1}
                    maxLength={10000}
                    disabled={submitting || !session.current_question}
                  />
                  <div className="form-footer">
                    <span className="muted">
                      Explain your reasoning. Leave out confidential or personal information.
                    </span>
                    <button
                      className="button primary"
                      type="submit"
                      disabled={submitting || !answer.trim() || !session.current_question}
                    >
                      {submitting ? "Evaluating…" : "Submit answer"}
                    </button>
                  </div>
                </form>
              </>
            )}
          </>
        ) : null}
      </section>
    </main>
  );
}

function RecruiterDashboard({ api, onSignOut, expires }: {
  api: TalentScoutApi; onSignOut: () => void; expires?: string;
}) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [documents, setDocuments] = useState<GuidanceDocument[]>([]);
  const [interviews, setInterviews] = useState<InterviewSessionSummary[]>([]);
  const [interviewsLoading, setInterviewsLoading] = useState(false);
  const [historyRevision, setHistoryRevision] = useState(0);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [invite, setInvite] = useState<{ jobId: string; url: string } | null>(null);

  useEffect(() => {
    const refreshHistory = () => setHistoryRevision((revision) => revision + 1);
    const onVisible = () => {
      if (document.visibilityState === "visible") refreshHistory();
    };
    // No links, answers or report content are passed between tabs.
    const channel = "BroadcastChannel" in window ? new BroadcastChannel("talentscout.history") : null;
    channel?.addEventListener("message", refreshHistory);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      channel?.close();
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  const selectedJob = jobs.find((job) => job.id === selectedJobId);

const loadJobs = useCallback(async () => {
  try {
    const result = await api.listJobs();
    setJobs(result);
    setSelectedJobId((current) =>
      result.some((job) => job.id === current) ? current : result[0]?.id ?? "",
    );
    setError("");
  } catch (cause) {
    setError(errorMessage(cause));
  } finally {
    setLoading(false);
  }
}, [api]);

  useEffect(() => {
    let cancelled = false;

    api
      .listJobs()
      .then((result) => {
        if (!cancelled) {
          setJobs(result);
          setSelectedJobId((current) =>
            result.some((job) => job.id === current) ? current : result[0]?.id ?? "",
          );
          setError("");
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(errorMessage(cause));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [api]);

  useEffect(() => {
    let cancelled = false;

    const request = selectedJobId
      ? api.listGuidanceDocuments(selectedJobId)
      : Promise.resolve<GuidanceDocument[]>([]);

    request
      .then((result) => {
        if (!cancelled) {
          setDocuments(result);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(errorMessage(cause));
        }
      });

    return () => {
      cancelled = true;
    };
  }, [api, selectedJobId]);

  useEffect(() => {
    let cancelled = false;

    void Promise.resolve().then(() => {
      if (!cancelled) {
        setInterviews([]);
        setInterviewsLoading(Boolean(selectedJobId));
      }
    });

    if (!selectedJobId) {
      return;
    }

    api
      .listJobInterviews(selectedJobId)
      .then((result) => {
        if (!cancelled) {
          setInterviews(result);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(errorMessage(cause));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setInterviewsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [api, historyRevision, selectedJobId]);

  async function createJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await api.createJob({
        title: title.trim(),
        description: description.trim(),
      });
      setJobs((current) => [created, ...current]);
      setSelectedJobId(created.id);
      setTitle("");
      setDescription("");
      setNotice("Job created successfully.");
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  async function uploadDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedJobId || !file) return;
    if (file.size > 2 * 1024 * 1024) {
      setError("Choose a file up to 2 MB.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");
    try {
      const uploaded = await api.uploadGuidanceDocument(selectedJobId, file);
      setDocuments((current) => [uploaded, ...current]);
      setFile(null);
      const input = document.getElementById("guidance-file") as HTMLInputElement | null;
      if (input) input.value = "";
      setNotice(
        uploaded.status === "completed"
          ? "Guidance uploaded and processed."
          : `Guidance upload status: ${uploaded.status}.`,
      );
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  async function prepareCandidateLink(sessionId?: string) {
    if (!selectedJobId) return;
    setBusy(true);
    setError("");
    try {
      const session = sessionId
        ? { id: sessionId, ...await api.renewCandidateAccess(sessionId) }
        : await api.startInterview(selectedJobId);
      const path = `#/interviews/${session.id}?access=${encodeURIComponent(session.candidate_token)}`;
      setInvite({ jobId: selectedJobId, url: new URL(path, window.location.href).href });
      if (!sessionId) setHistoryRevision((revision) => revision + 1);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#/">TalentScout</a>
        <span className="muted">Adaptive technical screening</span>
        <button className="button secondary small" onClick={() => {
          void loadJobs();
          setHistoryRevision((revision) => revision + 1);
        }}>Refresh</button>
        <button className="button secondary small" onClick={onSignOut}>{expires ? "Exit demo" : "Sign out"}</button>
      </header>

      <section className="hero">
        <div>
          <p className="eyebrow">{expires ? "GUEST WORKSPACE" : "RECRUITER WORKSPACE"}</p>
          <h1>Build better technical interviews.</h1>
          <p className="muted">
            Create a role, add relevant guidance, and launch an AI-led interview.
          </p>
          {expires && <p className="muted">
            Up to 2 roles and 2 interviews with 5 questions each. Access ends {formatInterviewDate(expires)}.
            Use only non-confidential material.
          </p>}
        </div>
        <div className="hero-stat">
          <strong>{jobs.length}</strong>
          <span>Hiring {jobs.length === 1 ? "role" : "roles"}</span>
        </div>
      </section>

      {error ? (
        <div className="alert error">
          <span>{error}</span>
          <button className="text-button" onClick={() => setError("")}>Dismiss</button>
        </div>
      ) : null}
      {notice ? (
        <div className="alert success">
          <span>{notice}</span>
          <button className="text-button" onClick={() => setNotice("")}>Dismiss</button>
        </div>
      ) : null}

      <div className="dashboard-grid">
        <section className="panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR WORKSPACE</p>
              <h2>Hiring roles</h2>
            </div>
            <span className="count">{jobs.length}</span>
          </div>

          {loading ? <p className="muted">Loading roles…</p> : null}
          {!loading && jobs.length === 0 ? (
            <div className="empty-state">
              <h3>No roles yet</h3>
              <p className="muted">Create your first role to start using TalentScout.</p>
            </div>
          ) : null}

          <div className="job-list">
            {jobs.map((job) => (
              <button
                key={job.id}
                className={`job-item ${selectedJobId === job.id ? "selected" : ""}`}
                onClick={() => {
                  setSelectedJobId(job.id);
                  setNotice("");
                  setInvite(null);
                }}
              >
                <span className="job-icon">TS</span>
                <span className="job-copy">
                  <strong>{job.title}</strong>
                  <MarkdownText className="muted" inline>{job.description}</MarkdownText>
                </span>
                <span className="status-pill">{job.status}</span>
              </button>
            ))}
          </div>

          <div className="subsection">
            <h3>Create a role</h3>
            <form className="stack-form" onSubmit={createJob}>
              <label htmlFor="job-title">Job title</label>
              <input
                id="job-title"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="e.g. Machine Learning Engineer"
                maxLength={200}
                required
              />
              <label htmlFor="job-description">Job description</label>
              <textarea
                id="job-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="Responsibilities, skills, and experience required…"
                rows={4}
                maxLength={20000}
                required
              />
              <button className="button primary" disabled={busy || Boolean(expires && jobs.length >= 2)}>
                {expires && jobs.length >= 2 ? "Role limit reached" : busy ? "Please wait…" : "Create role"}
              </button>
            </form>
          </div>
        </section>

        <section className="panel role-detail">
          {selectedJob ? (
            <>
              <p className="eyebrow">ROLE SETUP</p>
              <div className="detail-title">
                <div>
                  <h2>{selectedJob.title}</h2>
                  <span className="status-pill">{selectedJob.status}</span>
                </div>
              </div>
              <MarkdownText className="description">{selectedJob.description}</MarkdownText>

              <div className="divider" />

              <div className="section-heading">
                <div>
                  <p className="eyebrow">COMPANY KNOWLEDGE</p>
                  <h3>Additional Interview Guidance</h3>
                </div>
                <span className="count">{documents.length}</span>
              </div>
              <p className="muted">
                Upload a PDF or plain-text file with product, system, or role context.
                This information can ground interview questions.
              </p>

              <form className="upload-box" onSubmit={uploadDocument}>
                <label htmlFor="guidance-file">Choose a PDF or text file (2 MB max)</label>
                {expires && <small className="muted">
                  Up to 3 files per role, 20 PDF pages and 20,000 characters per file.
                  Text is processed by AI services and may appear in questions.
                </small>}
                <input
                  id="guidance-file"
                  type="file"
                  accept=".pdf,.txt,application/pdf,text/plain"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
                <button
                  className="button secondary"
                  type="submit"
                  disabled={busy || !file || Boolean(expires && documents.length >= 3)}
                >
                  {busy ? "Processing…" : "Upload guidance"}
                </button>
              </form>

              <div className="document-list">
                {documents.map((doc) => (
                  <div className="document-item" key={doc.id}>
                    <span className="document-icon">{doc.content_type === "text/plain" ? "TXT" : "PDF"}</span>
                    <span className="document-copy">
                      <strong>{doc.filename}</strong>
                      <span className="muted">{doc.content_type}</span>
                    </span>
                    <span className={`status-pill ${doc.status === "failed" ? "failed" : ""}`}>
                      {doc.status}
                    </span>
                  </div>
                ))}
                {documents.length === 0 ? (
                  <p className="muted empty-docs">No guidance documents uploaded for this role.</p>
                ) : null}
              </div>

              <div className="divider" />

              <section className="interview-history">
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">CANDIDATE ACTIVITY</p>
                    <h3>Interview history</h3>
                  </div>
                  <span className="count">{interviews.length}</span>
                </div>

                {interviewsLoading ? (
                  <p className="muted">Loading interview history…</p>
                ) : null}

                {!interviewsLoading && interviews.length === 0 ? (
                  <p className="muted empty-docs">
                    No interviews have been conducted for this role yet.
                  </p>
                ) : null}

                {!interviewsLoading ? (
                  <div className="interview-list">
                    {interviews.map((interview) => (
                      <article className="interview-item" key={interview.id}>
                        <div className="interview-item-header">
                          <div className="interview-copy">
                            <strong>Interview · {interview.id.slice(0, 8)}</strong>
                            <span className="muted">
                              {formatInterviewDate(interview.created_at)}
                            </span>
                            <span className="muted">
                              {interview.turn_count}{" "}
                              {interview.turn_count === 1
                                ? "question"
                                : "questions"}
                            </span>
                          </div>

                          <span
                            className={`status-pill ${
                              interview.status === "completed" ? "completed" : ""
                            }`}
                          >
                              {interview.report_pending ? "Report pending" : interview.status.replaceAll("_", " ")}
                          </span>
                        </div>

                        {interview.status === "completed" &&
                        interview.assessment_report ? (
                          <details className="interview-report-details">
                            <summary>View assessment report</summary>
                            <AssessmentReportView
                              report={interview.assessment_report}
                            />
                          </details>
                        ) : interview.status === "completed" ? (
                          <p className="assessment-empty">
                            No assessment report is available for this interview.
                          </p>
                        ) : (
                          <p className="assessment-empty">
                            {interview.report_pending
                              ? "All answers saved. Reopen the candidate link to retry the report."
                              : "This interview is still in progress."}
                          </p>
                        )}
                        {interview.status === "in_progress" && (
                          <button
                            className="button secondary small"
                            disabled={busy}
                            onClick={() => void prepareCandidateLink(interview.id)}
                          >
                            Replace candidate link
                          </button>
                        )}
                      </article>
                    ))}
                  </div>
                ) : null}
              </section>

              <div className="launch-card">
                <div>
                  <h3>Ready to screen a candidate?</h3>
                  <p className="muted">
                    Start an interview and share the access link with the candidate.
                  </p>
                </div>
                <button
                  className="button primary"
                  onClick={() => void prepareCandidateLink()}
                  disabled={busy || selectedJob.status === "closed"}
                >
                  {busy ? "Starting…" : "Start interview"}
                </button>
              </div>
              {invite?.jobId === selectedJobId && (
                <div className="stack-form candidate-invite">
                  <label htmlFor="candidate-link">Candidate link {expires ? "(expires with workspace)" : "(valid for 24 hours)"}</label>
                  <input id="candidate-link" value={invite.url} readOnly onFocus={(event) => event.target.select()} />
                  <a className="button secondary" href={invite.url} target="_blank" rel="noopener noreferrer">Open candidate interview</a>
                </div>
              )}
              {selectedJob.status === "closed" ? (
                <p className="muted">Closed roles cannot be launched from this screen.</p>
              ) : null}
            </>
          ) : (
            <div className="empty-state large">
              <div className="empty-symbol">↗</div>
              <h2>Select a role</h2>
              <p className="muted">Choose an existing role or create a new one to get started.</p>
            </div>
          )}
        </section>
      </div>

      <footer className="footer">TalentScout · AI-powered technical screening</footer>
    </main>
  );
}

const sampleReport: AssessmentReport = {
  overall_summary: "The candidate explained how to size a connection pool and protect the database under load.",
  competency_assessments: [{
    name: "PostgreSQL connection pooling",
    performance: "strong",
    evidence: ["They divided the connection budget across API instances and chose a timeout for queued requests."],
    gaps: [],
  }],
  strengths: ["Connected pool sizing to the available database connections."],
  gaps: [],
  follow_up_areas: [],
  confidence: 0.85,
};

const hasSiteKey = Boolean(import.meta.env.VITE_TURNSTILE_SITE_KEY);
const guestKey = "talentscout.guest";

function readGuest(): GuestSession | null {
  try {
    const guest = JSON.parse(sessionStorage.getItem(guestKey) ?? "null");
    return typeof guest?.token === "string" && Date.parse(guest.expires_at) > Date.now() ? guest : null;
  } catch {
    return null;
  }
}

function PublicWalkthrough({ resume, demoEnabled }: { resume: boolean; demoEnabled: boolean }) {
  const [step, setStep] = useState(0);

  return (
    <main className="candidate-shell">
      <header className="topbar">
        <a className="brand" href="#/">TalentScout</a>
        <a className="button secondary small" href="#/recruiter">Owner access</a>
      </header>
      <section className="panel interview-panel walkthrough">
        {demoEnabled && (
          <div className="demo-intro">
            <p className="eyebrow">LIVE DEMO</p>
            <h1 className="question-heading">Interview for your own role</h1>
            <p className="muted">
              Add a job description and company guidance, try the AI interview in another tab,
              then review your assessment. No account needed.
            </p>
            <a className="button primary" href="#/demo">{resume ? "Resume workspace" : "Try live demo"}</a>
            <small className="muted">Use sample data only. External AI services process your inputs.</small>
          </div>
        )}
        <h2 className="question-heading">See an adaptive interview</h2>
        <p className="muted">Sample walkthrough with fictional data and prewritten answers.</p>
        <p><strong>Role:</strong> Backend Engineer</p>
        <p><strong>Company guidance:</strong> Assess PostgreSQL connection pooling under load.</p>
        <div className="question-card">
          <strong>First question</strong>
          <p>How would you manage PostgreSQL connections across several API instances?</p>
        </div>
        {step >= 1 && <>
          <p><strong>Sample answer:</strong> I would put a connection pool in front of the database.</p>
          <div className="question-card">
            <strong>Follow-up on the missing detail</strong>
            <p>How would you size each pool, and what happens when all connections are busy?</p>
          </div>
        </>}
        {step === 2 && <>
          <p><strong>Sample answer:</strong> I would divide the connection budget across API instances and time out queued requests.</p>
          <AssessmentReportView report={sampleReport} />
        </>}
        <button className="button primary" onClick={() => setStep((step + 1) % 3)}>
          {step === 0 ? "Show the follow-up" : step === 1 ? "View sample assessment" : "Restart walkthrough"}
        </button>
      </section>
    </main>
  );
}

function RecruiterSignIn({ onSignIn }: { onSignIn: (token: string) => void }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const credential = token.trim();
    setBusy(true);
    setError("");
    try {
      await createApi(credential).listJobs();
      onSignIn(credential);
    } catch (cause) {
      setError(cause instanceof ApiError && cause.status === 401 ? "Invalid recruiter access token." : errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="candidate-shell">
      <header className="topbar"><a className="brand" href="#/">TalentScout</a></header>
      <section className="panel interview-panel">
        <h1 className="question-heading">Recruiter access</h1>
        <form className="stack-form" onSubmit={signIn}>
          <label htmlFor="recruiter-token">Recruiter access token</label>
          <input id="recruiter-token" type="password" value={token} onChange={(event) => setToken(event.target.value)} required />
          {error && <p className="alert error" role="alert">{error}</p>}
          <button className="button primary" disabled={busy || !token.trim()}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </section>
    </main>
  );
}

function App() {
  const [hash, setHash] = useState(window.location.hash);
  const [guest, setGuest] = useState(readGuest);
  const rememberGuest = useCallback((session: GuestSession) => {
    setGuest(session);
    try { sessionStorage.setItem(guestKey, JSON.stringify(session)); }
    catch { /* In-memory access still works if storage is disabled. */ }
  }, []);

  const exitDemo = useCallback(() => {
    setGuest(null);
    try { sessionStorage.removeItem(guestKey); }
    catch { /* Storage is disabled. */ }
    if (location.hash === "#/demo") location.hash = "#/";
  }, []);

  useEffect(() => {
    if (!guest) return;
    const timer = window.setTimeout(exitDemo, Date.parse(guest.expires_at) - Date.now());
    return () => window.clearTimeout(timer);
  }, [guest, exitDemo]);

  const [recruiterToken, setRecruiterToken] = useState("");
  const [path, query] = hash.split("?", 2);
  const match = path.match(/^#\/interviews\/([0-9a-f-]+)$/i);
  const candidateToken = new URLSearchParams(query).get("access") ?? "";
  const accessToken = match ? candidateToken : path === "#/demo" ? guest?.token ?? "" : recruiterToken;
  const api = useMemo(() => createApi(accessToken), [accessToken]);
  const [demoEnabled, setDemoEnabled] = useState(false);
  const publicRoute = !match && path !== "#/recruiter";

  useEffect(() => {
    if (!hasSiteKey || !publicRoute) return;
    const controller = new AbortController();
    getGuestStatus(controller.signal)
      .then(({ enabled }) => {
        if (!controller.signal.aborted) setDemoEnabled(enabled === true);
      })
      .catch(() => {
        if (!controller.signal.aborted) setDemoEnabled(false);
      });
    return () => controller.abort();
  }, [publicRoute]);

  useEffect(() => {
    const onHashChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  if (match) {
    return candidateToken ? (
      <InterviewView key={hash} sessionId={match[1]} api={api} />
    ) : (
      <main className="candidate-shell">
        <section className="panel interview-panel">
          <h1 className="question-heading">Candidate link required</h1>
          <p>Open the complete link provided by your recruiter.</p>
          <a href="#/">Back to the walkthrough</a>
        </section>
      </main>
    );
  }

  if (path === "#/recruiter") {
    return recruiterToken ? <RecruiterDashboard api={api} onSignOut={() => setRecruiterToken("")} />
      : <RecruiterSignIn onSignIn={setRecruiterToken} />;
  }

  if (demoEnabled && path === "#/demo") {
    return guest
      ? <RecruiterDashboard key="guest" api={api} expires={guest.expires_at} onSignOut={exitDemo} />
      : <GuestAccess onReady={rememberGuest} />;
  }

  return <PublicWalkthrough resume={Boolean(guest)} demoEnabled={demoEnabled} />;
}

export default App;
