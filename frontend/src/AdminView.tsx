import { useEffect, useState } from "react";
import type { Api, Plan, Scope } from "./types";

type Job = {
  id: string;
  scope: Scope;
  status: string;
  error_message?: string;
  error_code?: string;
  file_sha256: string;
  file_name: string;
};
type Meta = {
  id: string;
  source_release_id?: string;
  scope_key: string;
  rules_revision?: string;
  review_status: string;
  review_note: string | null;
};
type Pointer = {
  generation: number;
  release_id?: string | null;
  rule_version_id?: string | null;
};
type Content = {
  version: Meta;
  content: {
    courses: unknown[];
    rules: unknown[];
    minimum_credits: string;
    pending: string[];
    blocking_issues: string[];
  };
};
type Preview = {
  units: { locator: string; text: string }[];
  total_units: number;
};

export function AdminView({
  api,
  notify,
  refresh,
}: {
  api: Api;
  plans: Plan[];
  notify: (e: unknown) => void;
  refresh: () => Promise<void>;
}) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [versions, setVersions] = useState<Plan[]>([]);
  const [current, setCurrent] = useState<Plan | null>(null);
  const [source, setSource] = useState<Meta | null>(null);
  const [rules, setRules] = useState<Content | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [sourcePointer, setSourcePointer] = useState<Pointer | null>(null);
  const [rulePointer, setRulePointer] = useState<Pointer | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [school, setSchool] = useState("华南农业大学");
  const [college, setCollege] = useState("数学与信息学院（软件学院）");
  const [major, setMajor] = useState("");
  const [year, setYear] = useState(2024);
  const [version, setVersion] = useState("执行计划（修订号未注明）");
  const [origin, setOrigin] = useState("");
  const [sourceChecks, setSourceChecks] = useState([false, false, false]);
  const [ruleChecks, setRuleChecks] = useState([false, false]);
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const load = async () => {
    try {
      const [j, p] = await Promise.all([
        api<Job[]>("/api/admin/imports?limit=50"),
        api<Plan[]>("/api/plans?preview=true"),
      ]);
      setJobs(j);
      setVersions(p);
    } catch (e) {
      notify(e);
    }
  };
  useEffect(() => {
    void load();
  }, [api]);
  useEffect(() => {
    if (!jobs.some((j) => j.status === "running" || j.status === "queued"))
      return;
    const timer = setInterval(() => void load(), 2500);
    return () => clearInterval(timer);
  }, [api, jobs.map((j) => j.status).join(",")]);

  const inspect = async (p: Plan) => {
    setCurrent(p);
    setNote("");
    setReason("");
    setSourceChecks([false, false, false]);
    setRuleChecks([false, false]);
    setBusy(true);
    try {
      const [s, r, v, sp, rp] = await Promise.all([
        api<Meta>("/api/admin/source-releases/" + p.source_release_id),
        api<Content>(
          "/api/admin/rule-versions/" + p.rule_version_id + "/content",
        ),
        api<Preview>(
          "/api/admin/source-releases/" +
            p.source_release_id +
            "/preview?limit=20",
        ),
        api<Pointer>("/api/admin/source-releases/scopes/" + p.scope_key),
        api<Pointer>("/api/admin/rule-versions/scopes/" + p.scope_key),
      ]);
      setSource(s);
      setRules(r);
      setPreview(v);
      setSourcePointer(sp);
      setRulePointer(rp);
    } catch (e) {
      notify(e);
    } finally {
      setBusy(false);
    }
  };
  const operation = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true);
    setMessage("");
    try {
      await action();
      setMessage(success);
      await load();
      await refresh();
      if (current) await inspect(current);
    } catch (e) {
      notify(e);
    } finally {
      setBusy(false);
    }
  };
  const upload = async () => {
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) {
      notify(new Error("文件需小于 8 MiB。"));
      return;
    }
    const kind = file.name.split(".").pop()?.toLowerCase();
    if (!kind || !["pdf", "docx", "txt", "md"].includes(kind)) {
      notify(new Error("请选择 PDF、DOCX 或 UTF-8 文本文件。"));
      return;
    }
    const scope: Scope = {
      school,
      college,
      major,
      admission_year: year,
      source_version: version,
      source: origin,
    };
    const query = new URLSearchParams({
      file_kind: kind,
      scope: JSON.stringify(scope),
    });
    await operation(
      () =>
        api("/api/admin/imports?" + query.toString(), {
          method: "POST",
          headers: {
            "Content-Type": "application/octet-stream",
            "Idempotency-Key": crypto.randomUUID(),
          },
          body: file,
        }),
      "文件已保存，后台会继续提取。",
    );
  };
  const makeCandidate = async (job: Job) => {
    await operation(async () => {
      const candidate = await api<Meta>("/api/admin/source-releases", {
        method: "POST",
        body: JSON.stringify({ import_job_id: job.id }),
      });
      return api("/api/admin/rule-versions", {
        method: "POST",
        body: JSON.stringify({ source_release_id: candidate.id }),
      });
    }, "原文候选和规则快照已保存，可以选择版本开始核对。");
  };
  const state = (value: string) =>
    value === "approved"
      ? "已批准"
      : value === "rejected"
        ? "已拒绝"
        : "待审核";
  return (
    <main className="content-page admin-page">
      <div className="section-heading">
        <div>
          <span className="section-kicker">资料管理</span>
          <h1>让每个版本都有来处。</h1>
          <p>上传、核对、审核与启用分步记录，失败不会覆盖有效版本。</p>
        </div>
        <button
          className="secondary"
          onClick={() => void load()}
          disabled={busy}
        >
          刷新状态
        </button>
      </div>
      {message && (
        <div role="status" className="success-banner">
          {message}
        </div>
      )}
      <details className="upload-disclosure">
        <summary>导入新的培养方案</summary>
        <form
          className="upload-form"
          onSubmit={(e) => {
            e.preventDefault();
            void upload();
          }}
        >
          <label className="file-select">
            选择原文件
            <input
              type="file"
              accept=".pdf,.docx,.txt,.md"
              required
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <div className="form-grid">
            <label>
              学校
              <input
                value={school}
                onChange={(e) => setSchool(e.target.value)}
                required
                maxLength={120}
              />
            </label>
            <label>
              学院
              <input
                value={college}
                onChange={(e) => setCollege(e.target.value)}
                required
                maxLength={120}
              />
            </label>
            <label>
              专业
              <input
                value={major}
                onChange={(e) => setMajor(e.target.value)}
                required
                maxLength={120}
              />
            </label>
            <label>
              适用入学年份
              <input
                type="number"
                value={year}
                min={2000}
                max={2100}
                onChange={(e) => setYear(Number(e.target.value))}
                required
              />
            </label>
            <label>
              资料版本标签
              <input
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                required
                maxLength={120}
              />
            </label>
            <label>
              来源说明或地址
              <input
                value={origin}
                onChange={(e) => setOrigin(e.target.value)}
                required
                maxLength={500}
              />
            </label>
          </div>
          <p className="small muted">
            同一范围、同一版本标签不会覆盖。修订资料请使用明确的新标签，年份表示适用年级。
          </p>
          <button className="primary" disabled={busy || !file}>
            上传并开始提取
          </button>
        </form>
      </details>
      <section className="admin-section">
        <h2>导入任务</h2>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>专业与版本</th>
                <th>状态</th>
                <th>处理</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id}>
                  <th>
                    {j.scope.major}
                    <small>
                      {j.scope.admission_year +
                        " 级 / " +
                        j.scope.source_version}
                    </small>
                  </th>
                  <td>
                    <span className="state-tag">
                      {(
                        {
                          queued: "排队中",
                          running: "正在提取",
                          succeeded: "已提取",
                          failed: "提取失败",
                        } as Record<string, string>
                      )[j.status] ?? j.status}
                    </span>
                    {j.error_message && (
                      <p className="small error-text">{j.error_message}</p>
                    )}
                  </td>
                  <td>
                    {j.status === "succeeded" ? (
                      <button
                        className="text-button"
                        disabled={busy}
                        onClick={() => void makeCandidate(j)}
                      >
                        建立核对版本
                      </button>
                    ) : j.status === "failed" ? (
                      <button
                        className="text-button"
                        disabled={busy}
                        onClick={() =>
                          void operation(
                            () =>
                              api("/api/admin/imports/" + j.id + "/retry", {
                                method: "POST",
                              }),
                            "已重新排队。",
                          )
                        }
                      >
                        重试
                      </button>
                    ) : (
                      <span className="muted">等待后台处理</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!jobs.length && <p className="empty-state">还没有导入任务。</p>}
        </div>
      </section>
      <section className="admin-section">
        <div className="section-heading compact">
          <div>
            <h2>核对与审核</h2>
            <p>批准结构规则会保留未确认条件，不授予毕业认定。</p>
          </div>
        </div>
        <label className="version-picker">
          选择待核对版本
          <select
            value={current?.rule_version_id ?? ""}
            onChange={(e) => {
              const p = versions.find(
                (v) => v.rule_version_id === e.target.value,
              );
              if (p) void inspect(p);
            }}
          >
            <option value="">请选择专业和版本</option>
            {versions.map((p) => (
              <option key={p.rule_version_id} value={p.rule_version_id}>
                {p.scope.major +
                  " / " +
                  p.scope.admission_year +
                  " 级 / " +
                  p.scope.source_version +
                  " / " +
                  state(p.review_status)}
              </option>
            ))}
          </select>
        </label>
        {current && source && rules && preview && (
          <div className="review-workspace">
            <div className="review-main">
              <div className="review-summary">
                <h3>{current.scope.major}</h3>
                <p>
                  {current.scope.admission_year} 级 · 最低毕业学分{" "}
                  {rules.content.minimum_credits} ·{" "}
                  {rules.content.courses.length} 条课程
                </p>
                <span className="state-tag">
                  原文 {state(source.review_status)}
                </span>
                <span className="state-tag">
                  规则 {state(rules.version.review_status)}
                </span>
              </div>
              <details className="source-preview" open>
                <summary>按原文页码核对（本次展示最多 20 个原文单元）</summary>
                {preview.units.map((u) => (
                  <section key={u.locator}>
                    <h4>
                      {u.locator
                        .replace("page:", "第 ")
                        .replace(/\/part:/, " 页 · 分段 ")}
                    </h4>
                    <pre>{u.text}</pre>
                  </section>
                ))}
                {preview.total_units > preview.units.length && (
                  <p className="notice">
                    还有原文单元未展示，请通过 API 分页核对后再批准。
                  </p>
                )}
              </details>
              <details className="info-disclosure">
                <summary>规则覆盖范围与阻断项</summary>
                <ul>
                  {[
                    ...rules.content.blocking_issues,
                    ...rules.content.pending,
                  ].map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </details>
            </div>
            <aside className="review-actions">
              <section>
                <h3>原文审核</h3>
                {source.review_status === "pending" ? (
                  <>
                    {[
                      "已确认学校、学院、专业和届别",
                      "已对照原件核对提取文字",
                      "已处理原文已知冲突",
                    ].map((label, i) => (
                      <label className="check-row" key={label}>
                        <input
                          type="checkbox"
                          checked={sourceChecks[i]}
                          onChange={(e) =>
                            setSourceChecks((old) =>
                              old.map((v, n) =>
                                n === i ? e.target.checked : v,
                              ),
                            )
                          }
                        />
                        {label}
                      </label>
                    ))}
                  </>
                ) : (
                  <p className="small">
                    {source.review_note ?? "审核决定已保存。"}
                  </p>
                )}
              </section>
              <section>
                <h3>结构规则审核</h3>
                {rules.version.review_status === "pending" ? (
                  <>
                    <label className="check-row">
                      <input
                        type="checkbox"
                        checked={ruleChecks[0]}
                        onChange={(e) =>
                          setRuleChecks([e.target.checked, ruleChecks[1]])
                        }
                      />
                      已核对当前结构规则
                    </label>
                    <label className="check-row">
                      <input
                        type="checkbox"
                        checked={ruleChecks[1]}
                        onChange={(e) =>
                          setRuleChecks([ruleChecks[0], e.target.checked])
                        }
                      />
                      确认配套、互认及其他毕业条件仍有限制
                    </label>
                  </>
                ) : (
                  <p className="small">
                    {rules.version.review_note ?? "审核决定已保存。"}
                  </p>
                )}
              </section>
              <label>
                审核说明
                <textarea
                  rows={3}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  minLength={5}
                  maxLength={1000}
                  placeholder="记录核对依据与已知局限，至少 5 个字符"
                />
              </label>
              {source.review_status === "pending" && (
                <div className="button-stack">
                  <button
                    className="primary"
                    disabled={
                      busy ||
                      !sourceChecks.every(Boolean) ||
                      note.trim().length < 5
                    }
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/source-releases/" +
                              source.id +
                              "/review",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                decision: "approved",
                                scope_confirmed: sourceChecks[0],
                                text_confirmed: sourceChecks[1],
                                conflicts_resolved: sourceChecks[2],
                                note,
                              }),
                            },
                          ),
                        "原文审核已记录。",
                      )
                    }
                  >
                    批准原文
                  </button>
                  <button
                    className="secondary"
                    disabled={busy || note.trim().length < 5}
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/source-releases/" +
                              source.id +
                              "/review",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                decision: "rejected",
                                note,
                              }),
                            },
                          ),
                        "原文已拒绝。",
                      )
                    }
                  >
                    拒绝原文
                  </button>
                </div>
              )}
              {rules.version.review_status === "pending" && (
                <div className="button-stack">
                  <button
                    className="primary"
                    disabled={
                      busy ||
                      source.review_status !== "approved" ||
                      !ruleChecks.every(Boolean) ||
                      note.trim().length < 5 ||
                      !!rules.content.blocking_issues.length
                    }
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/rule-versions/" +
                              rules.version.id +
                              "/review",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                decision: "approved",
                                structure_confirmed: ruleChecks[0],
                                limitations_acknowledged: ruleChecks[1],
                                note,
                              }),
                            },
                          ),
                        "结构规则审核已记录，仍保留适用局限。",
                      )
                    }
                  >
                    批准结构规则
                  </button>
                  <button
                    className="secondary"
                    disabled={busy || note.trim().length < 5}
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/rule-versions/" +
                              rules.version.id +
                              "/review",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                decision: "rejected",
                                note,
                              }),
                            },
                          ),
                        "规则版本已拒绝。",
                      )
                    }
                  >
                    拒绝规则
                  </button>
                </div>
              )}
              <section className="activation-section">
                <h3>启用与回退</h3>
                <label>
                  操作原因
                  <input
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    minLength={5}
                    maxLength={1000}
                    placeholder="至少 5 个字符"
                  />
                </label>
                <div className="button-stack">
                  <button
                    className="secondary"
                    disabled={
                      busy ||
                      source.review_status !== "approved" ||
                      reason.trim().length < 5 ||
                      sourcePointer?.release_id === source.id
                    }
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/source-releases/scopes/" +
                              current.scope_key +
                              "/publish",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                release_id: source.id,
                                expected_generation: sourcePointer?.generation,
                                reason,
                              }),
                            },
                          ),
                        "原文版本已启用。",
                      )
                    }
                  >
                    启用原文
                  </button>
                  <button
                    className="primary"
                    disabled={
                      busy ||
                      rules.version.review_status !== "approved" ||
                      reason.trim().length < 5 ||
                      rulePointer?.rule_version_id === rules.version.id
                    }
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/rule-versions/scopes/" +
                              current.scope_key +
                              "/activate",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                rule_version_id: rules.version.id,
                                expected_generation: rulePointer?.generation,
                                reason,
                              }),
                            },
                          ),
                        "规则版本已启用，普通用户可查询。",
                      )
                    }
                  >
                    启用当前规则
                  </button>
                  <button
                    className="secondary"
                    disabled={
                      busy ||
                      rules.version.review_status !== "approved" ||
                      reason.trim().length < 5 ||
                      rulePointer?.rule_version_id === rules.version.id
                    }
                    onClick={() =>
                      void operation(
                        () =>
                          api(
                            "/api/admin/rule-versions/scopes/" +
                              current.scope_key +
                              "/rollback",
                            {
                              method: "POST",
                              body: JSON.stringify({
                                rule_version_id: rules.version.id,
                                expected_generation: rulePointer?.generation,
                                reason,
                              }),
                            },
                          ),
                        "已回退到所选历史版本。",
                      )
                    }
                  >
                    回退到所选规则
                  </button>
                </div>
                <p className="small muted">
                  回退只允许选择本范围曾启用的版本。并发冲突时刷新后再核对。
                </p>
              </section>
            </aside>
          </div>
        )}
      </section>
    </main>
  );
}
