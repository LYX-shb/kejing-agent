import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import type {
  Answer,
  Api,
  Citation,
  Comparison,
  Plan,
  Run,
  User,
} from "./types";
import { CompareView, StudyView } from "./WorkspaceViews";
import { AdminView } from "./AdminView";

type Tab = "chat" | "compare" | "study" | "admin";
type Conversation = { id: string; title: string };
const titles: Record<Tab, string> = {
  chat: "对话工作台",
  compare: "专业比较",
  study: "我的修读",
  admin: "资料管理",
};
const toolNames: Record<string, string> = {
  lookup_plan_rows: "核对原文行",
  search_curriculum: "查找原文",
  compare_programs: "比较完整课程",
  check_study_progress: "核对修读记录",
};
function answerSource(a: Answer) {
  if (a.mode === "agent") return "工具增强回答";
  if (a.mode === "verified_comparison") return "模型选工具 · 全表核对";
  if (a.mode === "verified_study") return "模型选工具 · 本人快照核对";
  if (a.stop_reason === "local_preview") return "待审资料 · 仅本机核对";
  if (a.stop_reason === "scope_guard") return "服务端检查 · 未调用模型";
  if (a.mode === "needs_info") return "需要补充信息";
  if (a.stop_reason && a.stop_reason !== "model_not_configured")
    return "模型未完成 · 已回退到本机证据";
  return "依据原文与规则工具";
}
function errorText(error: unknown) {
  return error instanceof Error ? error.message : "操作未完成，请稍后重试。";
}

export function App() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [tab, setTab] = useState<Tab>("chat");
  const [frozen, setFrozen] = useState<Comparison | null>(null);
  const historyRequest = useRef(0);
  const catalogRequest = useRef(0);
  const [preview, setPreview] = useState(false);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [scopeOpen, setScopeOpen] = useState(false);
  const [loginOpen, setLoginOpen] = useState(false);
  const [error, setError] = useState("");
  const [modelReady, setModelReady] = useState(false);
  const [history, setHistory] = useState<Conversation[]>([]);
  const [conversation, setConversation] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [studyId, setStudyId] = useState<string | null>(null);
  const retry = useRef<{ body: string; key: string } | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const authGeneration = useRef(0);
  const effectivePreview = preview && user?.role === "admin";
  const notify = useCallback((e: unknown) => setError(errorText(e)), []);

  const api: Api = useCallback(
    async <T,>(path: string, options: RequestInit = {}): Promise<T> => {
      const generation = authGeneration.current;
      const headers = new Headers(options.headers);
      if (token) headers.set("Authorization", "Bearer " + token);
      if (typeof options.body === "string")
        headers.set("Content-Type", "application/json");
      let response: Response;
      try {
        response = await fetch(path, {
          ...options,
          headers,
          signal: options.signal ?? AbortSignal.timeout(80000),
        });
      } catch {
        throw new Error(
          "连接未完成，请检查服务后重试。保存中的对话可在历史中查看。",
        );
      }
      if (generation !== authGeneration.current)
        throw new Error("账号已切换，请重新操作。");
      if (!response.ok) {
        if (response.status === 401) {
          authGeneration.current++;
          setToken(null);
          setUser(null);
          setPreview(false);
          setAnswers([]);
          setCitation(null);
          setFrozen(null);
          setSelected([]);
          setPlans([]);
          setQuestion("");
          setHistory([]);
          setConversation(null);
          setStudyId(null);
          setTab("chat");
        }
        const messages: Record<number, string> = {
          401: "登录已失效，请重新登录。",
          403: "当前账号没有此操作权限。",
          404: "该记录不存在或不属于当前账号。",
          409: "操作与当前状态冲突，请刷新版本后重试。",
          413: "文件超过 8 MiB，请换用较小文件。",
          422: "请检查输入格式与必填项。",
          429: "当前处理名额已满，请稍后重试。",
          503: "服务暂时不可用，请稍后重试。",
        };
        const id = response.headers.get("X-Request-ID");
        throw new Error(
          (messages[response.status] ?? "操作未完成，请稍后重试。") +
            (id ? " 请求编号 " + id : ""),
        );
      }
      if (response.status === 204) return undefined as T;
      const data = (await response.json()) as T;
      if (generation !== authGeneration.current)
        throw new Error("账号已切换，请重新操作。");
      return data;
    },
    [token],
  );

  const refreshPlans = useCallback(async () => {
    try {
      const serial = ++catalogRequest.current;
      const rows = await api<Plan[]>(
        "/api/plans" + (effectivePreview ? "?preview=true" : ""),
      );
      if (serial !== catalogRequest.current) return;
      setPlans(rows);
      setSelected((old) => {
        const keep = old.filter((id) =>
          rows.some((p) => p.rule_version_id === id),
        );
        return keep.length
          ? keep
          : rows.length === 1
            ? [rows[0].rule_version_id]
            : [];
      });
    } catch (e) {
      notify(e);
    }
  }, [api, effectivePreview, notify]);
  const refreshHistory = useCallback(async () => {
    if (!user) {
      setHistory([]);
      return;
    }
    try {
      setHistory(await api<Conversation[]>("/api/conversations?limit=50"));
    } catch (e) {
      notify(e);
    }
  }, [api, user, notify]);
  useEffect(() => {
    void refreshPlans();
  }, [refreshPlans]);
  useEffect(() => {
    void refreshHistory();
  }, [refreshHistory]);
  useEffect(() => {
    void api<{ model_configured: boolean }>("/api/chat/status")
      .then((s) => setModelReady(s.model_configured))
      .catch(notify);
  }, [api, notify]);
  useEffect(() => {
    if (answers.length || busy)
      bottom.current?.scrollIntoView({ behavior: "instant", block: "end" });
  }, [answers, busy]);
  const currentPlans = selected
    .map((id) => plans.find((p) => p.rule_version_id === id))
    .filter((p): p is Plan => !!p);
  const newConversation = () => {
    historyRequest.current++;
    setFrozen(null);
    setConversation(null);
    setAnswers([]);
    setCitation(null);
    setStudyId(null);
    setQuestion("");
    retry.current = null;
    setTab("chat");
  };
  const loadConversation = async (id: string) => {
    if (busy) return;
    try {
      const serial = ++historyRequest.current;
      const runs = await api<Run[]>("/api/chat/conversations/" + id);
      if (serial !== historyRequest.current) return;
      const turns = runs.flatMap((r) =>
        r.response && "answer" in r.response ? [r.response] : [],
      );
      const last = turns.at(-1);
      const ids = last?.pinned_versions?.map((p) => p.rule_version_id) ?? [];
      const accessible =
        ids.length > 0 &&
        ids.every((id) => plans.some((p) => p.rule_version_id === id));
      setAnswers(turns);
      setQuestion("");
      setFrozen(null);
      retry.current = null;
      setStudyId(accessible ? (last?.study_snapshot_id ?? null) : null);
      setSelected(accessible ? ids : []);
      setError(
        accessible ? "" : "历史方案不在当前可选范围，继续前请重新选择方案。",
      );
      setConversation(id);
      setCitation(null);
      setTab("chat");
    } catch (e) {
      notify(e);
    }
  };
  const ask = async (text = question) => {
    if (!text.trim() || busy) return;
    if (!selected.length) {
      setScopeOpen(true);
      setError("先选择要查询的专业与方案版本。");
      return;
    }
    historyRequest.current++;
    const body = JSON.stringify({
      question: text.trim(),
      rule_version_ids: selected,
      conversation_id: conversation,
      study_snapshot_id: studyId,
      preview: effectivePreview,
    });
    if (retry.current?.body !== body)
      retry.current = { body, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      let run = await api<Run>("/api/chat", {
        method: "POST",
        body,
        headers: { "Idempotency-Key": retry.current!.key },
      });
      for (let count = 0; run.status === "running" && count < 80; count++) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        run = await api<Run>("/api/chat/runs/" + run.run_id);
      }
      if (
        run.status !== "completed" ||
        !run.response ||
        !("answer" in run.response)
      )
        throw new Error("这次处理未完成，请刷新历史确认结果后重试。");
      const answer = run.response;
      setAnswers((old) => [...old, answer]);
      setQuestion("");
      retry.current = null;
      if (answer.conversation_id) setConversation(answer.conversation_id);
      void refreshHistory();
    } catch (e) {
      notify(e);
    } finally {
      setBusy(false);
    }
  };
  const logout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (e) {
      notify(e);
      return;
    }
    authGeneration.current++;
    setToken(null);
    setUser(null);
    setSelected([]);
    setPlans([]);
    setPreview(false);
    setStudyId(null);
    setHistory([]);
    newConversation();
  };
  return (
    <div className="shell">
      <aside className="sidebar">
        <button
          className="brand"
          onClick={newConversation}
          aria-label="课径首页"
        >
          <span className="brand-mark" aria-hidden="true">
            径
          </span>
          <span>
            <strong>课径</strong>
            <small>读懂专业，走好学程</small>
          </span>
        </button>
        <button className="new-chat" onClick={newConversation} disabled={busy}>
          ＋ 新对话
        </button>
        <nav aria-label="工作区">
          {(["chat", "compare", "study"] as Tab[]).map((key) => (
            <button
              key={key}
              aria-current={tab === key ? "page" : undefined}
              onClick={() => {
                setFrozen(null);
                setTab(key);
              }}
            >
              <span aria-hidden="true">
                {key === "chat" ? "◌" : key === "compare" ? "⇄" : "✓"}
              </span>
              {titles[key]}
            </button>
          ))}
        </nav>
        <div className="history-heading">最近对话</div>
        <div className="history-list">
          {history.map((c) => (
            <button
              key={c.id}
              title={c.title}
              className={conversation === c.id ? "chosen" : ""}
              onClick={() => void loadConversation(c.id)}
            >
              {c.title}
            </button>
          ))}
          {!history.length && (
            <p className="muted small">
              {user ? "对话会在这里保存。" : "登录后可保存对话与修读记录。"}
            </p>
          )}
        </div>
        <div className="sidebar-bottom">
          {user?.role === "admin" && (
            <button
              onClick={() => setTab("admin")}
              aria-current={tab === "admin" ? "page" : undefined}
            >
              资料管理
            </button>
          )}
          <div className="account">
            <span className="avatar">
              {user ? user.username.slice(0, 1).toUpperCase() : "访"}
            </span>
            <div>
              <strong>{user?.username ?? "访客"}</strong>
              <small>
                {user?.role === "admin"
                  ? "资料管理员"
                  : user
                    ? "个人工作区"
                    : "公开方案查询"}
              </small>
            </div>
            {user ? (
              <button
                className="text-button"
                disabled={busy}
                onClick={() => void logout()}
              >
                退出
              </button>
            ) : (
              <button
                className="text-button"
                onClick={() => setLoginOpen(true)}
              >
                登录
              </button>
            )}
          </div>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <button
            className="mobile-brand"
            aria-label="新对话"
            disabled={busy}
            onClick={newConversation}
          >
            课径
          </button>
          <span className="page-name">{titles[tab]}</span>
          <div className="header-actions">
            <span className={"mode-badge " + (modelReady ? "" : "quiet")}>
              {modelReady ? "工具增强问答" : "原文证据模式"}
            </span>
            <button
              className="scope-button"
              onClick={() => setScopeOpen(true)}
              aria-expanded={scopeOpen}
            >
              {currentPlans.length === 1
                ? currentPlans[0].scope.major
                : currentPlans.length
                  ? "已选 " + currentPlans.length + " 个方案"
                  : "选择培养方案"}
              <span aria-hidden="true">⌄</span>
            </button>
            {user ? (
              <button
                className="mobile-login"
                disabled={busy}
                onClick={() => void logout()}
              >
                退出
              </button>
            ) : (
              <button
                className="mobile-login"
                onClick={() => setLoginOpen(true)}
              >
                登录
              </button>
            )}
          </div>
        </header>
        {effectivePreview && (
          <div className="preview-banner">
            正在预览待审核资料。结果保留未确认事项，普通用户无法访问这些版本。
          </div>
        )}
        {error && (
          <div role="alert" className="error-banner">
            <span>{error}</span>
            <button aria-label="关闭提示" onClick={() => setError("")}>
              ×
            </button>
          </div>
        )}
        <div className="mobile-nav">
          {(["chat", "compare", "study"] as Tab[]).map((key) => (
            <button
              key={key}
              onClick={() => {
                setFrozen(null);
                setTab(key);
              }}
            >
              {titles[key]}
            </button>
          ))}
          {user?.role === "admin" && (
            <button onClick={() => setTab("admin")}>资料管理</button>
          )}
        </div>
        {user && history.length > 0 && (
          <div className="mobile-history">
            <label className="sr-only" htmlFor="mobile-conversations">
              历史对话
            </label>
            <select
              id="mobile-conversations"
              value={conversation ?? ""}
              disabled={busy}
              onChange={(e) => {
                if (e.target.value) void loadConversation(e.target.value);
              }}
            >
              <option value="">最近对话（{history.length}）</option>
              {history.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
            <button disabled={busy} onClick={newConversation}>
              新对话
            </button>
          </div>
        )}
        {tab === "chat" && (
          <div className={"chat-layout " + (citation ? "with-evidence" : "")}>
            <main className="chat-main">
              <div className="messages">
                {!answers.length && (
                  <section className="welcome">
                    <div className="welcome-emblem" aria-hidden="true">
                      课
                    </div>
                    <h1>
                      从培养方案，
                      <br />
                      看清下一步。
                    </h1>
                    <p>
                      了解专业之间的侧重，查清培养要求，
                      <br className="desktop-break" />
                      让每一次选择都有依据。
                    </p>
                    <div className="starter-list">
                      <button
                        onClick={() => {
                          setQuestion("这个专业有哪些核心课程？");
                          document.getElementById("question")?.focus();
                        }}
                      >
                        <span className="starter-icon">阅</span>
                        <span>
                          <strong>读懂培养要求</strong>
                          <small>核心课程、学分与修读安排</small>
                        </span>
                        <span aria-hidden="true">↗</span>
                      </button>
                      <button
                        onClick={() => {
                          setFrozen(null);
                          setTab("compare");
                        }}
                      >
                        <span className="starter-icon">比</span>
                        <span>
                          <strong>比较交叉专业</strong>
                          <small>共同基础与各自的课程侧重</small>
                        </span>
                        <span aria-hidden="true">↗</span>
                      </button>
                      <button onClick={() => setTab("study")}>
                        <span className="starter-icon">核</span>
                        <span>
                          <strong>查看修读进度</strong>
                          <small>已覆盖要求与暂时无法判断的部分</small>
                        </span>
                        <span aria-hidden="true">↗</span>
                      </button>
                    </div>
                    {!plans.length && (
                      <div className="empty-note">
                        还没有已发布方案。管理员可登录核对资料，或预览待审核版本。
                      </div>
                    )}
                  </section>
                )}
                {answers.map((a, index) => (
                  <section className="turn" key={a.run_id + "-" + index}>
                    <div className="user-message">{a.question}</div>
                    <div className="assistant-message">
                      <div className="answer-heading">
                        <span className="mini-mark">课</span>
                        <strong>课径</strong>
                        <span className="muted small">{answerSource(a)}</span>
                      </div>
                      {a.preview && (
                        <p className="notice">
                          管理员预览 · 本轮可能包含待审方案
                        </p>
                      )}
                      <div className="answer-text">
                        {a.answer.split("\n").map((p, i) => (
                          <p key={i}>{p}</p>
                        ))}
                      </div>
                      {!!a.citations.length && (
                        <div className="citations">
                          {a.citations.map((c, i) => (
                            <button
                              key={c.id}
                              onClick={() => setCitation(c)}
                              className={citation?.id === c.id ? "active" : ""}
                            >
                              <span>{i + 1}</span>
                              {a.pinned_versions?.find(
                                (p) => p.rule_version_id === c.rule_version_id,
                              )?.scope?.major ??
                                plans.find(
                                  (p) =>
                                    p.rule_version_id === c.rule_version_id,
                                )?.scope.major ??
                                "方案原文"}
                              {" · 第 " +
                                (c.locator.match(/page:(\d+)/)?.[1] ?? "?") +
                                " 页"}
                            </button>
                          ))}
                        </div>
                      )}
                      {a.artifacts.comparison && (
                        <button
                          className="inline-action"
                          onClick={() => {
                            setFrozen(a.artifacts.comparison ?? null);
                            setTab("compare");
                          }}
                        >
                          展开完整课程比较
                        </button>
                      )}
                      {a.artifacts.study && (
                        <p className="result-note">
                          本次去重后明确通过的课程学分为{" "}
                          {a.artifacts.study.credited_unique_total}
                          ，完整判断请查看修读面板。
                        </p>
                      )}
                      {!!a.tool_trace.length && (
                        <details className="tool-details">
                          <summary>
                            处理过程 · {a.tool_trace.length} 次工具调用
                          </summary>
                          <ol>
                            {a.tool_trace.map((t, i) => (
                              <li key={i}>
                                <strong>
                                  {toolNames[t.tool] ?? "受限工具"}
                                </strong>
                                <span>
                                  {t.status === "ok"
                                    ? "已完成"
                                    : t.status === "no_evidence"
                                      ? "没有匹配证据"
                                      : t.status === "needs_info"
                                        ? "需要补充信息"
                                        : "未执行成功"}
                                </span>
                                <small>{t.duration_ms} ms</small>
                              </li>
                            ))}
                          </ol>
                        </details>
                      )}
                    </div>
                  </section>
                ))}
                {busy && (
                  <div className="thinking" role="status">
                    <span className="loading-dot" />
                    正在核对方案和原文证据…
                  </div>
                )}
                <div ref={bottom} />
              </div>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  void ask();
                }}
              >
                <label className="sr-only" htmlFor="question">
                  向课径提问
                </label>
                <textarea
                  id="question"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  maxLength={2000}
                  placeholder="问问课程、专业差异，或你的修读进度…"
                  rows={2}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      void ask();
                    }
                  }}
                />
                {studyId && (
                  <button
                    className="text-button"
                    type="button"
                    onClick={() => setStudyId(null)}
                  >
                    已附本次核验 · 移除
                  </button>
                )}
                <div className="composer-footer">
                  <span>
                    {currentPlans.length
                      ? currentPlans
                          .map(
                            (p) =>
                              p.scope.admission_year + " 级 " + p.scope.major,
                          )
                          .join(" / ")
                      : "先选择专业与适用届别"}
                  </span>
                  <button
                    className="send-button"
                    type="submit"
                    disabled={busy || !question.trim()}
                    aria-label="发送问题"
                  >
                    {busy ? "处理中" : "发送"} <span aria-hidden="true">↑</span>
                  </button>
                </div>
                <p className="composer-note">
                  {modelReady &&
                  !currentPlans.some((p) => p.review_status !== "approved")
                    ? "提问和相关上下文可能发送至模型服务，请勿输入密码、学号或成绩明细。"
                    : "依据已提供的培养方案与记录核对。未知条件会保留，不代替学校认定。"}
                </p>
              </form>
            </main>
            {citation && (
              <aside className="evidence-panel" aria-label="原文证据">
                <div className="panel-heading">
                  <h2>原文证据</h2>
                  <button
                    onClick={() => setCitation(null)}
                    aria-label="关闭原文证据"
                  >
                    ×
                  </button>
                </div>
                <span className="evidence-page">
                  {"第 " +
                    (citation.locator.match(/page:(\d+)/)?.[1] ?? "?") +
                    " 页"}
                </span>
                <h3>
                  {plans.find(
                    (p) => p.rule_version_id === citation.rule_version_id,
                  )?.scope.major ?? "培养方案"}
                </h3>
                <p className="small">
                  {citation.locator.replace(
                    /page:(\d+)\/line:(\d+)/,
                    "第 $1 页第 $2 行",
                  )}{" "}
                  · 版本 {citation.rule_version_id.slice(0, 8)}
                </p>
                <pre>{citation.text}</pre>
                <p className="small muted">
                  证据与本次固定版本关联，资料更新后仍可追溯。
                </p>
              </aside>
            )}
          </div>
        )}
        {tab === "compare" && (
          <CompareView
            api={api}
            frozen={frozen}
            onCurrent={() => setFrozen(null)}
            plans={currentPlans}
            preview={effectivePreview}
            onChoose={() => setScopeOpen(true)}
            notify={notify}
          />
        )}
        {tab === "study" && (
          <StudyView
            key={
              (user?.id ?? "guest") +
              ":" +
              (currentPlans[0]?.rule_version_id ?? "none")
            }
            api={api}
            plan={currentPlans.length === 1 ? currentPlans[0] : undefined}
            preview={effectivePreview}
            user={user}
            onChoose={() => setScopeOpen(true)}
            onLogin={() => setLoginOpen(true)}
            notify={notify}
            onSnapshot={(id, version) => {
              if (!plans.some((x) => x.rule_version_id === version)) {
                setError("原核验版本当前不可选，请先确认可访问的方案。");
                return;
              }
              newConversation();
              setSelected([version]);
              setStudyId(id);
              setTab("chat");
              setQuestion(
                "根据这份修读记录，哪些要求已经覆盖，哪些还无法判断？",
              );
            }}
          />
        )}
        {tab === "admin" && user?.role === "admin" && (
          <AdminView
            api={api}
            plans={plans}
            notify={notify}
            refresh={refreshPlans}
          />
        )}
      </div>
      {scopeOpen && (
        <div className="modal-scrim" onClick={() => setScopeOpen(false)}>
          <section
            className="modal scope-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="scope-title"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => dialogKeys(e, () => setScopeOpen(false))}
          >
            <div className="panel-heading">
              <div>
                <h2 id="scope-title">选择培养方案</h2>
                <p className="muted small">可同时选择最多 4 个方案进行比较。</p>
              </div>
              <button
                autoFocus
                onClick={() => setScopeOpen(false)}
                aria-label="关闭方案选择"
              >
                ×
              </button>
            </div>
            {user?.role === "admin" && (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={preview}
                  onChange={(e) => {
                    setFrozen(null);
                    setPlans([]);
                    setSelected([]);
                    setStudyId(null);
                    setPreview(e.target.checked);
                  }}
                />
                预览待审核资料
              </label>
            )}
            <div className="plan-options">
              {plans.map((p) => (
                <label
                  className={
                    "plan-option " +
                    (selected.includes(p.rule_version_id) ? "selected" : "")
                  }
                  key={p.rule_version_id}
                >
                  <input
                    type="checkbox"
                    checked={selected.includes(p.rule_version_id)}
                    onChange={(e) => {
                      if (e.target.checked && selected.length >= 4) {
                        setError("最多同时选择 4 个方案。");
                        return;
                      }
                      setFrozen(null);
                      setError("");
                      setSelected((old) =>
                        e.target.checked
                          ? [...old, p.rule_version_id]
                          : old.filter((id) => id !== p.rule_version_id),
                      );
                      setStudyId(null);
                    }}
                  />
                  <span>
                    <strong>{p.scope.major}</strong>
                    <small>
                      {p.scope.admission_year + " 级 · " + p.scope.school}
                    </small>
                    <small>{p.scope.source_version}</small>
                  </span>
                  <span
                    className={
                      "state-tag " +
                      (p.review_status === "pending" ? "warning" : "")
                    }
                  >
                    {p.review_status === "pending" ? "待审" : "已审"}
                  </span>
                </label>
              ))}
              {!plans.length && (
                <p className="empty-state">
                  暂无可选方案。
                  {user?.role === "admin"
                    ? "可开启待审预览或在资料管理中导入。"
                    : "管理员发布后会在这里显示。"}
                </p>
              )}
            </div>
            <button
              className="primary full"
              onClick={() => setScopeOpen(false)}
            >
              {"使用所选方案" +
                (selected.length ? "（" + selected.length + "）" : "")}
            </button>
          </section>
        </div>
      )}
      {loginOpen && (
        <LoginDialog
          api={api}
          close={() => setLoginOpen(false)}
          onLogin={(t, u) => {
            authGeneration.current++;
            newConversation();
            setHistory([]);
            setToken(t);
            setUser(u);
            setLoginOpen(false);
            setError("");
          }}
          notify={notify}
        />
      )}
    </div>
  );
}
function LoginDialog({
  api,
  close,
  onLogin,
  notify,
}: {
  api: Api;
  close: () => void;
  onLogin: (token: string, user: User) => void;
  notify: (e: unknown) => void;
}) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [loginError, setLoginError] = useState("");
  return (
    <div className="modal-scrim">
      <form
        className="modal login-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="login-title"
        onKeyDown={(e) => dialogKeys(e, close)}
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setLoginError("");
          try {
            const data = await api<{ access_token: string; user: User }>(
              "/api/auth/login",
              {
                method: "POST",
                body: JSON.stringify({ username: name, password }),
              },
            );
            setPassword("");
            onLogin(data.access_token, data.user);
          } catch (err) {
            setLoginError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="panel-heading">
          <h2 id="login-title">登录课径</h2>
          <button type="button" onClick={close} aria-label="关闭登录">
            ×
          </button>
        </div>
        <p className="muted">保存对话、管理自己的修读记录。</p>
        {loginError && (
          <p role="alert" className="error-text">
            {loginError}
          </p>
        )}
        <label>
          账号
          <input
            autoFocus
            autoComplete="username"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            minLength={3}
          />
        </label>
        <label>
          密码
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            minLength={12}
          />
        </label>
        <button className="primary full" type="submit" disabled={busy}>
          {busy ? "正在登录…" : "登录"}
        </button>
        <p className="small muted">
          使用由本地管理员创建的账号。登录凭证仅保留在当前页面内存中。
        </p>
      </form>
    </div>
  );
}

function dialogKeys(e: KeyboardEvent<HTMLElement>, close: () => void) {
  if (e.key === "Escape") {
    e.preventDefault();
    close();
    return;
  }
  if (e.key !== "Tab") return;
  const nodes = Array.from(
    e.currentTarget.querySelectorAll<HTMLElement>(
      'button:not([disabled]),input:not([disabled]),select,textarea,[tabindex="0"]',
    ),
  );
  const first = nodes[0],
    last = nodes[nodes.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last?.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first?.focus();
  }
}
