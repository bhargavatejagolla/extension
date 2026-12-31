import { useEffect, useState } from "react";

const DEFAULT_API_BASE = (import.meta.env.VITE_API_BASE as string) || "http://127.0.0.1:8000";

type Tab = "job" | "qa" | "tracker" | "profile";

interface DefaultResume {
  id: number;
  filename: string;
  file_type: string;
  char_count: number;
}

interface DetectedJob {
  title: string;
  company: string;
  url: string;
  description: string;
  source: string;
  capturedAt: string;
}

interface JobAnalysis {
  ats_score: number;
  dimensions?: {
    technical_skills: number;
    project_relevance: number;
    education: number;
    experience: number;
    preferences: number;
  };
  matched_keywords: string[];
  missing_keywords: string[];
  recommendation: string;
}

interface TailoredResult {
  pdf_filename: string;
  docx_filename: string;
  tailored: {
    summary: string;
  };
}

interface ApplicationItem {
  id: number;
  job_title: string;
  company: string;
  job_url: string;
  match_score: number;
  status: string;
  created_at: string;
}

interface ProfileData {
  full_name?: string;
  email?: string;
  phone?: string;
  location?: string;
  linkedin?: string;
  github?: string;
  preferences?: {
    notice_period?: string;
    expected_ctc?: string;
    work_authorization?: string;
  };
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

export default function App() {
  const [apiBase, setApiBase] = useState<string>(DEFAULT_API_BASE);
  const [apiInput, setApiInput] = useState<string>(DEFAULT_API_BASE);
  const [tab, setTab] = useState<Tab>("job");
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [resume, setResume] = useState<DefaultResume | null>(null);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [currentJob, setCurrentJob] = useState<DetectedJob | null>(null);

  const [analysis, setAnalysis] = useState<JobAnalysis | null>(null);
  const [tailored, setTailored] = useState<TailoredResult | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [answerSource, setAnswerSource] = useState("");
  const [answerEvidence, setAnswerEvidence] = useState<string[]>([]);
  const [answerSupported, setAnswerSupported] = useState<boolean>(true);
  const [applications, setApplications] = useState<ApplicationItem[]>([]);

  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function refreshAll(baseUrl = apiBase) {
    setError("");
    try {
      const [healthRes, resumeRes, profileRes, appsRes] = await Promise.all([
        fetch(`${baseUrl}/health`),
        fetch(`${baseUrl}/api/resume/default`),
        fetch(`${baseUrl}/api/profile`),
        fetch(`${baseUrl}/api/applications`),
      ]);
      setBackendOk(healthRes.ok);
      if (resumeRes.ok) {
        const r = await resumeRes.json();
        setResume(r.resume ?? null);
      }
      if (profileRes.ok) {
        const p = await profileRes.json();
        setProfile(p.profile ?? null);
      }
      if (appsRes.ok) {
        const a = await appsRes.json();
        setApplications(a.items ?? []);
      }
    } catch {
      setBackendOk(false);
    }
  }

  useEffect(() => {
    if (typeof chrome !== "undefined" && chrome.storage?.local) {
      chrome.storage.local.get(["currentJob", "apiBase"]).then((res) => {
        if (res.currentJob) setCurrentJob(res.currentJob as DetectedJob);
        const savedBase = (res.apiBase as string) || DEFAULT_API_BASE;
        setApiBase(savedBase);
        setApiInput(savedBase);
        refreshAll(savedBase);
      });
      const listener = (changes: Record<string, chrome.storage.StorageChange>) => {
        if (changes.currentJob?.newValue) {
          setCurrentJob(changes.currentJob.newValue as DetectedJob);
          setAnalysis(null);
          setTailored(null);
        }
      };
      chrome.storage.onChanged.addListener(listener);
      return () => chrome.storage.onChanged.removeListener(listener);
    } else {
      refreshAll(DEFAULT_API_BASE);
    }
  }, []);

  async function handleSaveApiBase() {
    const cleaned = apiInput.trim().replace(/\/+$/, "") || DEFAULT_API_BASE;
    setApiBase(cleaned);
    setApiInput(cleaned);
    if (typeof chrome !== "undefined" && chrome.storage?.local) {
      await chrome.storage.local.set({ apiBase: cleaned });
    }
    await refreshAll(cleaned);
    setNotice(`Connected to ${cleaned}`);
  }

  async function getActiveTabId(): Promise<number> {
    const [activeTab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!activeTab?.id) throw new Error("No active browser tab found.");
    return activeTab.id;
  }

  async function handleAutofillPage() {
    setBusy("autofill");
    setError("");
    setNotice("");
    try {
      const tabId = await getActiveTabId();
      const scanRes = await chrome.tabs.sendMessage(tabId, { type: "SCAN_FORM" });
      if (!scanRes?.ok || !Array.isArray(scanRes.fields) || scanRes.fields.length === 0) {
        throw new Error("No visible form fields detected on this page.");
      }

      const mapRes = await fetch(`${apiBase}/api/autofill/map`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          fields: scanRes.fields,
          job_title: currentJob?.title ?? "",
          company: currentJob?.company ?? "",
          job_description: currentJob?.description ?? "",
        }),
      });
      const mapped = await mapRes.json();
      if (!mapRes.ok) throw new Error(mapped.detail || "Autofill mapping failed");

      const fillRes = await chrome.tabs.sendMessage(tabId, {
        type: "APPLY_AUTOFILL",
        values: mapped.values || {},
      });

      let attachedCount = 0;
      const hasFileField = scanRes.fields.some((f: { type: string }) => f.type === "file");
      if (hasFileField && resume) {
        const fileUrl = tailored
          ? `${apiBase}/api/resume/download/${tailored.pdf_filename}`
          : `${apiBase}/api/resume/default/file`;
        const fileResp = await fetch(fileUrl);
        if (fileResp.ok) {
          const buf = await fileResp.arrayBuffer();
          const attachRes = await chrome.tabs.sendMessage(tabId, {
            type: "ATTACH_RESUME",
            filename: tailored ? tailored.pdf_filename : resume.filename,
            base64: arrayBufferToBase64(buf),
            mimeType: "application/pdf",
          });
          attachedCount = attachRes?.attached || 0;
        }
      }

      setNotice(
        `Filled ${fillRes?.filledCount || 0} fields` +
          (attachedCount > 0 ? ` and attached resume!` : `. Review before submitting.`)
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Autofill failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleLogApplication() {
    if (!currentJob) return;
    setBusy("log");
    try {
      await fetch(`${apiBase}/api/applications`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_title: currentJob.title,
          company: currentJob.company,
          job_url: currentJob.url,
          ats_platform: currentJob.source,
          match_score: analysis?.ats_score ?? 0,
          status: "applied",
        }),
      });
      await refreshAll();
      setNotice("Application logged to Tracker!");
    } finally {
      setBusy(null);
    }
  }

  async function handleResumeUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy("upload");
    setError("");
    setNotice("");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch(`${apiBase}/api/resume/upload`, { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      setResume(data.resume);
      setNotice("Default resume saved! Click 'Extract Profile' to populate your profile.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleExtractProfile() {
    setBusy("extract");
    setError("");
    setNotice("");
    try {
      const res = await fetch(`${apiBase}/api/profile/extract`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Extraction failed");
      setProfile(data.profile);
      setNotice("Profile extracted and saved!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Extraction failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleAnalyzeJob() {
    if (!currentJob) return;
    setBusy("analyze");
    setError("");
    try {
      const res = await fetch(`${apiBase}/api/jobs/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_title: currentJob.title,
          company: currentJob.company,
          job_description: currentJob.description,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Analysis failed");
      setAnalysis(data.analysis);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Analysis failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleTailorResume() {
    if (!currentJob) return;
    setBusy("tailor");
    setError("");
    try {
      const res = await fetch(`${apiBase}/api/resume/tailor`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_title: currentJob.title,
          company: currentJob.company,
          job_description: currentJob.description,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Tailoring failed");
      setTailored(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tailoring failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleAskQuestion() {
    if (!question.trim()) return;
    setBusy("qa");
    setError("");
    try {
      const res = await fetch(`${apiBase}/api/qa/answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          job_title: currentJob?.title ?? "",
          company: currentJob?.company ?? "",
          job_description: currentJob?.description ?? "",
          job_url: currentJob?.url ?? "",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Q&A failed");
      setAnswer(data.answer);
      setAnswerSource(data.source || "");
      setAnswerEvidence(Array.isArray(data.evidence) ? data.evidence : []);
      setAnswerSupported(data.supported !== false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Q&A failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveQaMemory() {
    if (!question.trim() || !answer.trim()) return;
    await fetch(`${apiBase}/api/qa/save`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        answer,
        source: "user",
        job_url: currentJob?.url ?? "",
        evidence: answerEvidence,
      }),
    });
    setNotice("Answer saved to memory for future applications!");
  }

  async function handleSaveProfile() {
    if (!profile) return;
    setBusy("save_profile");
    try {
      await fetch(`${apiBase}/api/profile`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile }),
      });
      setNotice("Profile saved.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-4 space-y-3">
      <header className="flex items-center justify-between border-b border-slate-800 pb-2.5">
        <div>
          <h1 className="text-base font-bold text-white">ApplyPilot AI</h1>
          <p className="text-[11px] text-slate-400">
            {resume ? `Default: ${resume.filename}` : "No default resume uploaded"}
          </p>
        </div>
        <span
          className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
            backendOk ? "bg-emerald-500/20 text-emerald-300" : "bg-rose-500/20 text-rose-300"
          }`}
        >
          {backendOk ? "Online" : "Offline"}
        </span>
      </header>

      <nav className="grid grid-cols-4 gap-1 rounded-lg bg-slate-900 p-1 text-[11px]">
        {(["job", "qa", "tracker", "profile"] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`rounded-md py-1.5 font-medium ${
              tab === t ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            {t === "job" ? "Apply" : t === "qa" ? "Q&A" : t === "tracker" ? "Tracker" : "Profile"}
          </button>
        ))}
      </nav>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2 text-xs text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-2 text-xs text-emerald-200">
          {notice}
        </div>
      )}

      {tab === "job" && (
        <div className="space-y-3">
          <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Active Job</h2>
              {currentJob && (
                <button
                  onClick={handleLogApplication}
                  disabled={busy !== null}
                  className="text-[11px] text-emerald-400 hover:text-emerald-300 font-medium"
                >
                  + Mark Applied
                </button>
              )}
            </div>
            {currentJob ? (
              <div className="space-y-2">
                <div>
                  <p className="text-sm font-semibold text-white">{currentJob.title}</p>
                  <p className="text-xs text-slate-400">{currentJob.company} · {currentJob.source}</p>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={handleAnalyzeJob}
                    disabled={busy !== null || (!resume && !profile)}
                    className="rounded-md bg-slate-800 hover:bg-slate-700 disabled:opacity-50 py-1.5 text-xs font-medium"
                  >
                    {busy === "analyze" ? "Scoring..." : "ATS Score"}
                  </button>
                  <button
                    onClick={handleTailorResume}
                    disabled={busy !== null || (!resume && !profile)}
                    className="rounded-md bg-slate-800 hover:bg-slate-700 disabled:opacity-50 py-1.5 text-xs font-medium"
                  >
                    {busy === "tailor" ? "Tailoring..." : "Tailor Copy"}
                  </button>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-400">
                Open any job posting or right-click a page and choose "ApplyPilot: Capture this job".
              </p>
            )}
            {!resume && !profile ? (
              <button
                onClick={() => setTab("profile")}
                className="w-full rounded-md bg-amber-600/90 hover:bg-amber-500 py-2 text-xs font-semibold text-white"
              >
                Upload Default PDF Resume in Profile →
              </button>
            ) : (
              <button
                onClick={handleAutofillPage}
                disabled={busy !== null}
                className="w-full rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 py-2 text-xs font-semibold text-white"
              >
                {busy === "autofill" ? "Scanning & Filling..." : "Autofill Application Form"}
              </button>
            )}
          </section>

          {analysis && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-200">ATS Match Score</span>
                <span className="text-base font-bold text-emerald-400">{analysis.ats_score}%</span>
              </div>
              {analysis.dimensions && (
                <div className="grid grid-cols-5 gap-1 text-center text-[10px]">
                  <div className="rounded bg-slate-950 p-1">
                    <div className="text-slate-400">Skills</div>
                    <div className="font-semibold text-slate-200">{analysis.dimensions.technical_skills}%</div>
                  </div>
                  <div className="rounded bg-slate-950 p-1">
                    <div className="text-slate-400">Projects</div>
                    <div className="font-semibold text-slate-200">{analysis.dimensions.project_relevance}%</div>
                  </div>
                  <div className="rounded bg-slate-950 p-1">
                    <div className="text-slate-400">Edu</div>
                    <div className="font-semibold text-slate-200">{analysis.dimensions.education}%</div>
                  </div>
                  <div className="rounded bg-slate-950 p-1">
                    <div className="text-slate-400">Exp</div>
                    <div className="font-semibold text-slate-200">{analysis.dimensions.experience}%</div>
                  </div>
                  <div className="rounded bg-slate-950 p-1">
                    <div className="text-slate-400">Prefs</div>
                    <div className="font-semibold text-slate-200">{analysis.dimensions.preferences}%</div>
                  </div>
                </div>
              )}
              <p className="text-slate-300">{analysis.recommendation}</p>
              {analysis.matched_keywords.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {analysis.matched_keywords.map((k) => (
                    <span key={k} className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[11px] text-emerald-300">{k}</span>
                  ))}
                </div>
              )}
              {analysis.missing_keywords.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {analysis.missing_keywords.map((k) => (
                    <span key={k} className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] text-amber-300">{k}</span>
                  ))}
                </div>
              )}
            </section>
          )}

          {tailored && (
            <section className="rounded-xl border border-indigo-500/40 bg-indigo-950/30 p-3 space-y-2 text-xs">
              <p className="font-semibold text-indigo-200">Tailored Copy Ready (will auto-attach on Autofill)</p>
              <div className="flex gap-2">
                <a
                  href={`${apiBase}/api/resume/download/${tailored.pdf_filename}`}
                  target="_blank"
                  rel="noreferrer"
                  className="flex-1 text-center rounded-md bg-indigo-600 hover:bg-indigo-500 py-1.5 font-medium text-white"
                >
                  Download PDF
                </a>
                <a
                  href={`${apiBase}/api/resume/download/${tailored.docx_filename}`}
                  target="_blank"
                  rel="noreferrer"
                  className="flex-1 text-center rounded-md bg-slate-800 hover:bg-slate-700 py-1.5 font-medium text-slate-200"
                >
                  Download DOCX
                </a>
              </div>
            </section>
          )}
        </div>
      )}

      {tab === "qa" && (
        <div className="space-y-3">
          <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2">
            <label className="block text-xs font-semibold text-slate-300">Application Question</label>
            <textarea
              rows={3}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g., Why do you want to join this company?"
              className="w-full rounded-lg bg-slate-950 border border-slate-800 p-2 text-xs text-slate-100"
            />
            <button
              onClick={handleAskQuestion}
              disabled={busy !== null || !question.trim()}
              className="w-full rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 py-1.5 text-xs font-medium text-white"
            >
              {busy === "qa" ? "Generating..." : "Generate Grounded Answer"}
            </button>
          </section>

          {answer && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2">
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span className={answerSupported ? "text-emerald-400 font-medium" : "text-amber-400 font-medium"}>
                  {answerSupported ? "Evidence Supported" : "Insufficient Evidence"}
                </span>
                <span>{answerSource}</span>
              </div>
              {answerEvidence.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {answerEvidence.map((ev, i) => (
                    <span key={i} className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-[10px] text-indigo-300">
                      {ev}
                    </span>
                  ))}
                </div>
              )}
              <textarea
                rows={5}
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-800 p-2 text-xs text-slate-100"
              />
              <div className="flex gap-2">
                <button
                  onClick={() => navigator.clipboard.writeText(answer)}
                  className="flex-1 rounded-md bg-slate-800 hover:bg-slate-700 py-1.5 text-xs font-medium"
                >
                  Copy
                </button>
                <button
                  onClick={handleSaveQaMemory}
                  className="flex-1 rounded-md bg-emerald-600 hover:bg-emerald-500 py-1.5 text-xs font-medium text-white"
                >
                  Remember Answer
                </button>
              </div>
            </section>
          )}
        </div>
      )}

      {tab === "tracker" && (
        <div className="space-y-2">
          {applications.length === 0 ? (
            <p className="text-xs text-slate-400">No applications logged yet.</p>
          ) : (
            applications.map((app) => (
              <div key={app.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-white truncate">{app.job_title}</span>
                  <span className="text-[11px] text-emerald-400 capitalize">{app.status}</span>
                </div>
                <p className="text-slate-400">{app.company} · ATS {app.match_score}%</p>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "profile" && (
        <div className="space-y-3">
          <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2 text-xs">
            <h2 className="font-semibold text-slate-200">Backend URL (Local or Vercel)</h2>
            <div className="flex gap-1.5">
              <input
                value={apiInput}
                onChange={(e) => setApiInput(e.target.value)}
                placeholder="https://your-app.vercel.app"
                className="flex-1 rounded bg-slate-950 border border-slate-800 px-2 py-1 text-xs text-slate-100"
              />
              <button
                onClick={handleSaveApiBase}
                className="rounded-md bg-indigo-600 hover:bg-indigo-500 px-2.5 py-1 font-medium text-white"
              >
                Connect
              </button>
            </div>
          </section>
          <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold text-slate-200">Master Resume (Default)</h2>
              <label className="cursor-pointer rounded-md bg-indigo-600 hover:bg-indigo-500 px-2.5 py-1 text-xs font-medium text-white">
                {busy === "upload" ? "Uploading..." : resume ? "Replace" : "Upload PDF"}
                <input type="file" accept=".pdf,.docx" onChange={handleResumeUpload} className="hidden" />
              </label>
            </div>
            {resume && (
              <div className="flex items-center justify-between text-xs">
                <span className="text-emerald-300 truncate">{resume.filename}</span>
                <button
                  onClick={handleExtractProfile}
                  disabled={busy !== null}
                  className="rounded bg-slate-800 hover:bg-slate-700 px-2 py-1 text-[11px]"
                >
                  {busy === "extract" ? "Extracting..." : "Extract Profile"}
                </button>
              </div>
            )}
          </section>

          {profile && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 space-y-2 text-xs">
              <h2 className="font-semibold text-slate-200">Saved Profile</h2>
              {(["full_name", "email", "phone", "location", "linkedin", "github"] as const).map((field) => (
                <div key={field}>
                  <label className="block text-[11px] text-slate-400 capitalize">{field.replace("_", " ")}</label>
                  <input
                    value={profile[field] || ""}
                    onChange={(e) => setProfile({ ...profile, [field]: e.target.value })}
                    className="w-full rounded bg-slate-950 border border-slate-800 px-2 py-1 text-xs text-slate-100"
                  />
                </div>
              ))}
              <button
                onClick={handleSaveProfile}
                disabled={busy !== null}
                className="w-full rounded-md bg-emerald-600 hover:bg-emerald-500 py-1.5 font-medium text-white"
              >
                {busy === "save_profile" ? "Saving..." : "Save Profile"}
              </button>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
