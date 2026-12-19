import { useEffect, useMemo, useRef, useState } from "react";
import type { Api, Comparison, Plan, StudyResult, User } from "./types";

function position(locator: string) {
  return locator.replace(/page:(\d+)\/line:(\d+)/, "第 $1 页第 $2 行");
}
type Base = {
  api: Api;
  preview: boolean;
  notify: (e: unknown) => void;
  onChoose: () => void;
};
export function CompareView({
  api,
  plans,
  preview,
  notify,
  onChoose,
  frozen,
  onCurrent,
}: Base & {
  plans: Plan[];
  frozen?: Comparison | null;
  onCurrent: () => void;
}) {
  const [result, setResult] = useState<Comparison | null>(null);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState("");
  const [mode, setMode] = useState<"all" | "common" | "different">("all");
  const [page, setPage] = useState(0);
  const key = plans.map((p) => p.rule_version_id).join(",");
  useEffect(() => {
    setResult(null);
    setPage(0);
    setFilter("");
    setMode("all");
    if (frozen) {
      setResult(frozen);
      setLoading(false);
      return;
    }
    if (plans.length < 2) {
      setResult(null);
      return;
    }
    let active = true;
    setLoading(true);
    void api<Comparison>("/api/plans/compare", {
      method: "POST",
      body: JSON.stringify({
        rule_version_ids: plans.map((p) => p.rule_version_id),
        preview,
      }),
    })
      .then((r) => {
        if (active) {
          setResult(r);
          setPage(0);
        }
      })
      .catch(notify)
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [api, key, preview, notify, frozen]);
  const rows = useMemo(
    () =>
      result
        ? Object.entries(result.all_courses).filter(([code, items]) => {
            if (mode === "common" && !result.common_codes.includes(code))
              return false;
            if (
              mode === "different" &&
              !result.same_code_differences[code] &&
              result.common_codes.includes(code)
            )
              return false;
            return (
              !filter ||
              code.includes(filter) ||
              items.some((i) => i.name.includes(filter))
            );
          })
        : [],
    [result, filter, mode],
  );
  return (
    <main className="content-page">
      <div className="section-heading">
        <div>
          <span className="section-kicker">专业比较</span>
          <h1>把差异放在一起看。</h1>
          <p>从完整课程清单比较培养结构，保留每个专业自己的要求。</p>
        </div>
        <button className="secondary" onClick={onChoose}>
          选择对比方案
        </button>
      </div>
      {frozen && (
        <div className="notice">
          正在查看该轮回答保存的比较。
          <button className="text-button" onClick={onCurrent}>
            切换到当前选择
          </button>
        </div>
      )}
      {!frozen && plans.length < 2 ? (
        <div className="empty-state large">
          <h2>选择至少两个培养方案</h2>
          <p>可以对比同届专业，也可以查看版本差异。不同届别需要注意可比性。</p>
          <button className="primary" onClick={onChoose}>
            选择方案
          </button>
        </div>
      ) : loading ? (
        <div role="status" className="empty-state">
          正在读取完整课程清单…
        </div>
      ) : (
        result && (
          <>
            <div className="plan-summary-grid">
              {result.plans.map((p) => (
                <div className="plan-summary" key={p.rule_version_id}>
                  <span>
                    {p.scope.admission_year} 级 · {p.scope.source_version}{" "}
                    {p.review_status === "pending" ? " · 待审" : ""}
                  </span>
                  <h2>{p.scope.major}</h2>
                  <p>
                    <strong>{p.minimum_credits}</strong> 最低毕业学分
                  </p>
                  <small>{p.course_rows} 条课程记录，包含备选课程</small>
                  <div className="credit-breakdown">
                    {p.requirements
                      ?.filter((r) => r.path.length === 1)
                      .map((r) => (
                        <div key={r.locator}>
                          <span>{r.path[0]}</span>
                          <strong>{r.required_credits ?? "未注明"}</strong>
                        </div>
                      ))}
                  </div>
                  <h3>专业核心课</h3>
                  <div className="core-list">
                    {p.core_courses?.length
                      ? p.core_courses.map((c) => (
                          <button
                            key={c.code}
                            className={c.only_core_here ? "distinct" : ""}
                            onClick={() => {
                              setFilter(c.code);
                              setMode("all");
                              setPage(0);
                              document
                                .getElementById("course-table")
                                ?.scrollIntoView({ block: "start" });
                            }}
                            title={
                              c.code +
                              " · " +
                              c.credits +
                              " 学分 · " +
                              position(c.locator)
                            }
                          >
                            {c.name}
                          </button>
                        ))
                      : "未列出核心课明细"}
                  </div>
                  <small>
                    {p.scope.school} · {p.scope.college}
                    <br />
                    {p.scope.source}
                  </small>
                </div>
              ))}
            </div>
            <p className="comparison-key">
              按课程号对照，深绿色标记仅在一份所选方案中列为核心的课。点击课名可定位到课程表，其他专业可能把它列为选修。
            </p>
            <details className="info-disclosure">
              <summary>逐项比较培养要求与原文依据</summary>
              <div className="requirements-grid">
                {result.plans.map((p) => (
                  <section key={p.rule_version_id}>
                    <h3>
                      {p.scope.major} · {p.scope.admission_year} 级
                    </h3>
                    {p.blocking_issues?.map((x) => (
                      <p key={x} className="notice">
                        {x}
                      </p>
                    ))}
                    {p.requirements?.map((r) => (
                      <details className="requirement-line" key={r.locator}>
                        <summary>
                          {r.path.join(" / ")} ·{" "}
                          {r.required_credits === null
                            ? "学分未注明"
                            : r.required_credits + " 学分"}
                          {r.pending.length ? " · 待核实" : ""}
                        </summary>
                        <p>
                          {position(r.locator)} · {r.evidence}
                        </p>
                        {r.notes.map((n, i) => (
                          <p key={i}>{n}</p>
                        ))}
                        {r.pending.map((n, i) => (
                          <p className="muted" key={i}>
                            {n}
                          </p>
                        ))}
                      </details>
                    )) ?? <p>此历史记录未保存要求明细。</p>}
                  </section>
                ))}
              </div>
            </details>
            <div className="notice">
              共有 {result.common_codes.length}{" "}
              个共同课程号。同名或同号不自动等于学分互认，教材与考试安排需另有依据。
            </div>
            <div id="course-table" className="table-toolbar">
              <div className="segmented" aria-label="课程范围">
                {(
                  [
                    ["all", "全部课程"],
                    ["common", "共同课程号"],
                    ["different", "差异项"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    aria-pressed={mode === value}
                    onClick={() => {
                      setMode(value);
                      setPage(0);
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <label className="search-field">
                <span className="sr-only">查找课程</span>
                <input
                  value={filter}
                  onChange={(e) => {
                    setFilter(e.target.value);
                    setPage(0);
                  }}
                  placeholder="按课程名或课程号查找"
                />
              </label>
            </div>
            <div className="table-scroll">
              <table className="comparison-table">
                <caption className="sr-only">
                  各专业课程、学分和必选修性质对照
                </caption>
                <thead>
                  <tr>
                    <th>课程号 / 名称</th>
                    {result.plans.map((p) => (
                      <th key={p.rule_version_id}>
                        {p.scope.major}
                        <small>
                          {p.scope.admission_year} 级 · {p.scope.source_version}
                        </small>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows
                    .slice(page * 20, page * 20 + 20)
                    .map(([code, items]) => (
                      <tr key={code}>
                        <th>
                          <small>{code}</small>
                          <strong>
                            {Array.from(new Set(items.map((i) => i.name))).join(
                              " / ",
                            )}
                          </strong>
                        </th>
                        {result.plans.map((p) => {
                          const matches = items.filter(
                            (i) => i.rule_version_id === p.rule_version_id,
                          );
                          return (
                            <td
                              key={p.rule_version_id}
                              className={
                                result.same_code_differences[code]
                                  ? "cell-difference"
                                  : ""
                              }
                            >
                              {matches.length ? (
                                matches.map((c) => (
                                  <div key={c.course_id}>
                                    <strong>{c.credits} 学分</strong>
                                    {c.academic_year && (
                                      <small>
                                        建议 {c.academic_year} 学年第{" "}
                                        {c.semester} 学期
                                      </small>
                                    )}
                                    <span className="course-nature">
                                      {c.nature}
                                    </span>
                                    <small>
                                      {c.category} · 第{" "}
                                      {c.locator.match(/page:(\d+)/)?.[1] ??
                                        "?"}{" "}
                                      页
                                    </small>
                                  </div>
                                ))
                              ) : (
                                <span className="muted">未列此课程号</span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                </tbody>
              </table>
              {!rows.length && (
                <p className="empty-state">没有符合当前筛选的课程。</p>
              )}
            </div>
            <div className="pagination">
              <span>
                共 {rows.length} 项 · 第 {page + 1} /{" "}
                {Math.max(1, Math.ceil(rows.length / 20))} 页
              </span>
              <button disabled={!page} onClick={() => setPage((p) => p - 1)}>
                上一页
              </button>
              <button
                disabled={(page + 1) * 20 >= rows.length}
                onClick={() => setPage((p) => p + 1)}
              >
                下一页
              </button>
            </div>
            {!!Object.keys(result.same_name_different_codes).length && (
              <details className="info-disclosure">
                <summary>
                  同名但课程号不同的记录（
                  {Object.keys(result.same_name_different_codes).length} 组）
                </summary>
                <p>这可能来自不同专业的教学安排，比较时分别保留。</p>
                <ul>
                  {Object.entries(result.same_name_different_codes).map(
                    ([name, courses]) => (
                      <li key={name}>
                        <strong>{name}</strong>
                        <span>
                          {courses
                            .map(
                              (c) =>
                                (result.plans.find(
                                  (p) =>
                                    p.rule_version_id === c.rule_version_id,
                                )?.scope.major ?? "方案") +
                                " " +
                                c.code +
                                "（" +
                                c.credits +
                                " 学分 · " +
                                c.nature +
                                " · " +
                                position(c.locator) +
                                "）",
                            )
                            .join(" / ")}
                        </span>
                      </li>
                    ),
                  )}
                </ul>
              </details>
            )}
          </>
        )
      )}
    </main>
  );
}

type Snapshot = {
  id: string;
  rule_version_id: string;
  created_at: string;
  input_rows: number;
  result: StudyResult;
};
const labels: Record<string, string> = {
  passed: "passed",
  通过: "passed",
  已通过: "passed",
  failed: "failed",
  未通过: "failed",
  in_progress: "in_progress",
  在修: "in_progress",
  unknown: "unknown",
  未知: "unknown",
};
const states: Record<string, string> = {
  covered: "已覆盖",
  not_covered: "未覆盖",
  unknown: "无法判断",
  optional: "任选",
};

export function StudyView({
  api,
  plan,
  preview,
  user,
  onChoose,
  onLogin,
  notify,
  onSnapshot,
}: Base & {
  plan?: Plan;
  user: User | null;
  onLogin: () => void;
  onSnapshot: (id: string, version: string) => void;
}) {
  const [input, setInput] = useState("");
  const [complete, setComplete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Snapshot | null>(null);
  const [history, setHistory] = useState<Snapshot[]>([]);
  const [ruleFilter, setRuleFilter] = useState("all");
  const retry = useRef<{ body: string; key: string } | null>(null);
  const refresh = async () => {
    if (user)
      try {
        setHistory(await api<Snapshot[]>("/api/studies"));
      } catch (e) {
        notify(e);
      }
  };
  useEffect(() => {
    void refresh();
  }, [api, user]);
  const submit = async () => {
    if (!plan) {
      onChoose();
      return;
    }
    if (!user) {
      onLogin();
      return;
    }
    try {
      const lines = input
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean);
      const records = lines
        .filter((l) => !l.startsWith("课程号") && !l.startsWith("course_code"))
        .map((line, index) => {
          const cells = line
            .replaceAll("，", ",")
            .split(",")
            .map((c) => c.trim());
          if (
            cells.length < 2 ||
            cells.length > 3 ||
            !/^\d{6}$/.test(cells[0]) ||
            !labels[cells[1]]
          )
            throw new Error(
              "第 " +
                (index + 1) +
                " 行格式不正确，请使用六位课程号、修读状态、可选学分。",
            );
          return {
            course_code: cells[0],
            status: labels[cells[1]],
            ...(cells[2] ? { claimed_credits: cells[2] } : {}),
          };
        });
      if (!records.length) throw new Error("请至少填写一条课程记录。");
      if (records.length > 1000) throw new Error("一次最多核对 1000 行记录。");
      setBusy(true);
      const body = JSON.stringify({
        rule_version_id: plan.rule_version_id,
        records,
        transcript_complete: complete,
        preview,
      });
      if (retry.current?.body !== body)
        retry.current = { body, key: crypto.randomUUID() };
      const data = await api<Snapshot>("/api/studies", {
        method: "POST",
        headers: { "Idempotency-Key": retry.current.key },
        body,
      });
      retry.current = null;
      setResult(data);
      void refresh();
    } catch (e) {
      notify(e);
    } finally {
      setBusy(false);
    }
  };
  const rows =
    result?.result.rules.filter(
      (r) => ruleFilter === "all" || r.state === ruleFilter,
    ) ?? [];
  return (
    <main className="content-page">
      <div className="section-heading">
        <div>
          <span className="section-kicker">我的修读</span>
          <h1>看见已经走过的路。</h1>
          <p>按所选方案核对自己的课程记录，已覆盖与未知项分别列出。</p>
        </div>
        <button className="secondary" onClick={onChoose}>
          {plan ? plan.scope.major : "选择适用方案"}
        </button>
      </div>
      {!user ? (
        <div className="empty-state large">
          <h2>先登录，保存自己的修读记录</h2>
          <p>记录只对当前账号开放，管理员也不能读取他人的个人记录。</p>
          <button className="primary" onClick={onLogin}>
            登录
          </button>
        </div>
      ) : (
        <>
          <div className="study-grid">
            <section className="input-section">
              <h2>添加修读记录</h2>
              {!plan && (
                <p className="notice">核验时请只选择一份适用的培养方案。</p>
              )}
              <p className="small muted">
                每行使用“课程号,状态,学分”。学分可省略。状态支持通过、未通过、在修、未知。
              </p>
              <label htmlFor="records">课程记录</label>
              <textarea
                id="records"
                rows={9}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={
                  "例如（请替换为自己的真实记录）\n610004,通过,3\n610013,在修,2"
                }
              />
              <label className="file-select">
                或读取 CSV 文件
                <input
                  type="file"
                  accept=".csv,.txt"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (!f) return;
                    if (f.size > 256 * 1024) {
                      notify(new Error("记录文件需小于 256 KiB。"));
                      return;
                    }
                    setInput(await f.text());
                  }}
                />
              </label>
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={complete}
                  onChange={(e) => setComplete(e.target.checked)}
                />
                我提供的是完整修读记录
              </label>
              <p className="small muted">
                未勾选时，缺少记录会保留为未知。同状态重复记录只计一次，冲突记录需确认。
              </p>
              <button
                className="primary full"
                disabled={busy}
                onClick={() => void submit()}
              >
                {busy ? "正在核对…" : "核对并保存"}
              </button>
            </section>
            <section className="study-history">
              <h2>已保存的核验</h2>
              {history.map((s) => (
                <button
                  key={s.id}
                  onClick={async () => {
                    try {
                      setResult(await api<Snapshot>("/api/studies/" + s.id));
                    } catch (e) {
                      notify(e);
                    }
                  }}
                >
                  <strong>
                    {new Date(s.created_at).toLocaleString("zh-CN")}
                  </strong>
                  <span>
                    {s.input_rows} 行记录 · {s.rule_version_id.slice(0, 8)}
                  </span>
                </button>
              ))}
              {!history.length && (
                <p className="muted small">
                  保存后可以重新查看当时的方案版本与结果。
                </p>
              )}
            </section>
          </div>
          {result && (
            <section className="study-result" aria-live="polite">
              <div className="section-heading">
                <div>
                  <h2>本次核对结果</h2>
                  <p>
                    {result.result.scope &&
                      result.result.scope.admission_year +
                        " 级 " +
                        result.result.scope.major +
                        " · "}
                    方案版本 {result.rule_version_id.slice(0, 8)} ·
                    记录与规则固定为本次快照。
                  </p>
                </div>
                <button
                  className="secondary"
                  onClick={() => onSnapshot(result.id, result.rule_version_id)}
                >
                  带着结果继续提问
                </button>
              </div>
              <div className="credit-result">
                <strong>
                  {result.result.credited_unique_total}
                  <span>学分</span>
                </strong>
                <div>
                  明确通过且按课程去重的学分
                  <small>
                    输入 {result.result.input_rows} 行 ·{" "}
                    {result.result.unique_input_codes} 个课程号
                  </small>
                </div>
              </div>
              <div className="notice">
                当前仍有未确认的规则，整体结果保留为无法判断，不作毕业资格认定。
              </div>
              {!!result.result.diagnostics.length && (
                <details open className="info-disclosure">
                  <summary>需要核对的记录</summary>
                  <ul>
                    {result.result.diagnostics.map((d, i) => (
                      <li key={i}>
                        <strong>{d.code}</strong>
                        <span>{d.reason}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              <div className="table-toolbar">
                <h3>逐项要求</h3>
                <label>
                  <span className="sr-only">筛选核对状态</span>
                  <select
                    value={ruleFilter}
                    onChange={(e) => setRuleFilter(e.target.value)}
                  >
                    <option value="all">所有状态</option>
                    {Object.entries(states).map(([v, l]) => (
                      <option key={v} value={v}>
                        {l}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>要求与出处</th>
                      <th>明确计入 / 要求</th>
                      <th>状态</th>
                      <th>待确认</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.rule_id}>
                        <th>
                          {r.path.join(" / ")}
                          <small>
                            第 {r.locator.match(/page:(\d+)/)?.[1] ?? "?"} 页
                          </small>
                        </th>
                        <td>
                          {r.credited_credits +
                            " / " +
                            (r.required_credits ?? "未注明")}
                        </td>
                        <td>
                          <span
                            className={
                              "state-tag " +
                              (r.state === "covered"
                                ? "success"
                                : r.state === "unknown"
                                  ? "warning"
                                  : "")
                            }
                          >
                            {states[r.state] ?? r.state}
                          </span>
                        </td>
                        <td>
                          {r.gap_credits && r.gap_credits !== "0" && (
                            <strong>还差 {r.gap_credits} 学分</strong>
                          )}
                          {r.reasons.join("；")}
                          {!!r.outstanding_courses?.length && (
                            <details>
                              <summary>
                                需核对的课程（{r.outstanding_courses.length}）
                              </summary>
                              {r.outstanding_courses.map((c) => (
                                <p key={c.code}>
                                  {c.code} {c.name} · {c.credits} 学分 ·{" "}
                                  {c.status === "not_covered"
                                    ? "未覆盖"
                                    : "记录待核实"}
                                  <small>
                                    {position(c.locator)} · 建议{" "}
                                    {c.academic_year} 学年第 {c.semester} 学期
                                  </small>
                                </p>
                              ))}
                            </details>
                          )}
                          {!r.reasons.length &&
                            !r.outstanding_courses?.length &&
                            !r.gap_credits &&
                            r.state === "unknown" &&
                            "信息不足，暂不能计算差额"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <details className="info-disclosure">
                <summary>本次覆盖范围</summary>
                <ul>
                  {result.result.limitations.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </details>
            </section>
          )}
        </>
      )}
    </main>
  );
}
