import { useCallback, useEffect, useRef, useState } from "react";
import {
  Ban,
  ChevronRight,
  Clock,
  Loader2,
  Plus,
  Square,
  Terminal as TerminalIcon,
  Trash2,
  X,
} from "lucide-react";
import {
  buildTerminalWsUrl,
  closeTerminalSession,
  createTerminalSession,
  fetchAvailableShells,
  fetchTerminalSessions,
  terminateTerminalCommand,
  updateTerminalSession,
  type ShellInfo,
  type ShellType,
  type TerminalEvent,
  type TerminalSessionDTO,
} from "../services/terminal";
import { useIDE } from "../state/IDEContext";

interface RenderedEntry {
  id: string;
  kind: "command" | "stdout" | "stderr" | "meta" | "error";
  text: string;
  exitCode?: number | null;
  status?: string;
}

const SHELL_BADGE: Record<ShellType, string> = {
  powershell: "PS",
  cmd: "CMD",
  bash: "SH",
};

const TIMEOUT_OPTIONS = [30, 60, 120, 300, 600];

function eventsToEntries(events: TerminalEvent[], idPrefix: string): RenderedEntry[] {
  const out: RenderedEntry[] = [];
  events.forEach((ev, idx) => {
    const id = `${idPrefix}-${idx}`;
    if (ev.type === "command_start") {
      out.push({
        id,
        kind: "command",
        text: `${ev.cwd ?? ""} > ${ev.command ?? ""}`,
      });
    } else if (ev.type === "stdout" && ev.data) {
      out.push({ id, kind: "stdout", text: ev.data });
    } else if (ev.type === "stderr" && ev.data) {
      out.push({ id, kind: "stderr", text: ev.data });
    } else if (ev.type === "command_end") {
      out.push({
        id,
        kind: "meta",
        text: `Process finished (${ev.status ?? "done"})`,
        exitCode: ev.exit_code,
        status: ev.status,
      });
    } else if (ev.type === "error") {
      out.push({ id, kind: "error", text: ev.message ?? "Terminal error." });
    }
  });
  return out;
}

export function TerminalPanel() {
  const { activeProject, dispatch } = useIDE();
  const [shells, setShells] = useState<ShellInfo[]>([]);
  const [sessions, setSessions] = useState<TerminalSessionDTO[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [selectedShell, setSelectedShell] = useState<ShellType>("powershell");
  const [entriesBySession, setEntriesBySession] = useState<Record<string, RenderedEntry[]>>({});
  const [cmdHistoryBySession, setCmdHistoryBySession] = useState<Record<string, string[]>>({});
  const [historyCursor, setHistoryCursor] = useState<number>(-1);
  const [inputValue, setInputValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const scrollEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const activeSession = sessions.find((s) => s.session_id === activeId) ?? null;
  const activeEntries = activeId ? entriesBySession[activeId] ?? [] : [];

  const appendEntry = useCallback((sessionId: string, entry: RenderedEntry) => {
    setEntriesBySession((prev) => ({
      ...prev,
      [sessionId]: [...(prev[sessionId] ?? []).slice(-499), entry],
    }));
  }, []);

  const loadInitial = useCallback(async () => {
    setError(null);
    try {
      const [shellList, sessionList] = await Promise.all([
        fetchAvailableShells(),
        fetchTerminalSessions(),
      ]);
      setShells(shellList);
      const firstAvail = shellList.find((s) => s.available);
      if (firstAvail) setSelectedShell(firstAvail.id);
      setSessions(sessionList);
      if (sessionList.length > 0 && !activeId) {
        setActiveId(sessionList[0].session_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reach terminal backend.");
    }
  }, [activeId]);

  useEffect(() => {
    void loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Connect WebSocket for the currently active terminal tab.
  useEffect(() => {
    wsRef.current?.close();
    wsRef.current = null;
    setWsConnected(false);

    if (!activeId) return;

    const ws = new WebSocket(buildTerminalWsUrl(activeId));
    wsRef.current = ws;

    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);

    ws.onmessage = (msgEvent) => {
      let ev: TerminalEvent;
      try {
        ev = JSON.parse(String(msgEvent.data)) as TerminalEvent;
      } catch {
        return;
      }

      if (ev.type === "session" && ev.session) {
        const dto = ev.session;
        setSessions((prev) =>
          prev.map((s) => (s.session_id === dto.session_id ? dto : s)),
        );
      } else if (ev.type === "history" && ev.events) {
        setEntriesBySession((prev) => ({
          ...prev,
          [activeId]: eventsToEntries(ev.events ?? [], `replay-${activeId}`),
        }));
      } else if (ev.type === "command_start") {
        setSessions((prev) =>
          prev.map((s) =>
            s.session_id === activeId
              ? { ...s, status: "running", last_command: ev.command ?? s.last_command, last_exit_code: null }
              : s,
          ),
        );
        appendEntry(activeId, {
          id: `cs-${Date.now()}-${Math.random()}`,
          kind: "command",
          text: `${ev.cwd ?? ""} > ${ev.command ?? ""}`,
        });
      } else if (ev.type === "stdout" && ev.data) {
        appendEntry(activeId, {
          id: `out-${Date.now()}-${Math.random()}`,
          kind: "stdout",
          text: ev.data,
        });
      } else if (ev.type === "stderr" && ev.data) {
        appendEntry(activeId, {
          id: `err-${Date.now()}-${Math.random()}`,
          kind: "stderr",
          text: ev.data,
        });
      } else if (ev.type === "cwd" && ev.cwd) {
        setSessions((prev) =>
          prev.map((s) =>
            s.session_id === activeId ? { ...s, cwd: ev.cwd ?? s.cwd } : s,
          ),
        );
      } else if (ev.type === "command_end") {
        setSessions((prev) =>
          prev.map((s) =>
            s.session_id === activeId
              ? {
                  ...s,
                  status: ev.status ?? "idle",
                  last_exit_code: ev.exit_code ?? null,
                  cwd: ev.cwd ?? s.cwd,
                }
              : s,
          ),
        );
        appendEntry(activeId, {
          id: `ce-${Date.now()}-${Math.random()}`,
          kind: "meta",
          text: `Process finished (${ev.status ?? "idle"})`,
          exitCode: ev.exit_code,
          status: ev.status,
        });
      } else if (ev.type === "error") {
        appendEntry(activeId, {
          id: `er-${Date.now()}-${Math.random()}`,
          kind: "error",
          text: ev.message ?? "Terminal error.",
        });
      }
    };

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [activeId, appendEntry]);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "auto" });
  }, [activeEntries.length, activeId]);

  const handleNewSession = async (shell?: ShellType) => {
    setError(null);
    const targetShell = shell ?? selectedShell;
    try {
      const created = await createTerminalSession({ shell: targetShell });
      setSessions((prev) => [...prev, created]);
      setActiveId(created.session_id);
      dispatch({
        type: "ADD_LOG",
        level: "info",
        source: "terminal",
        message: `Started ${created.title} in ${created.cwd}.`,
      });
      dispatch({
        type: "ADD_TOOL_RUN",
        entry: { tool: "terminal.create", target: created.shell, status: "ok", durationMs: 0 },
      });
      window.setTimeout(() => inputRef.current?.focus(), 40);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to start terminal session.";
      setError(msg);
      dispatch({ type: "ADD_LOG", level: "error", source: "terminal", message: msg });
    }
  };

  const handleCloseSession = async (sessionId: string) => {
    await closeTerminalSession(sessionId);
    setSessions((prev) => {
      const remaining = prev.filter((s) => s.session_id !== sessionId);
      if (activeId === sessionId) {
        setActiveId(remaining[remaining.length - 1]?.session_id ?? null);
      }
      return remaining;
    });
    setEntriesBySession((prev) => {
      const next = { ...prev };
      delete next[sessionId];
      return next;
    });
  };

  const handleSubmit = () => {
    if (!activeSession || !wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;

    if (activeSession.status === "running") {
      // Forward interactive stdin to the active subprocess.
      wsRef.current.send(JSON.stringify({ type: "stdin", data: `${inputValue}\n` }));
      appendEntry(activeSession.session_id, {
        id: `stdin-${Date.now()}`,
        kind: "stdout",
        text: `${inputValue}\n`,
      });
      setInputValue("");
      return;
    }

    const cmd = inputValue.trim();
    if (!cmd) return;

    wsRef.current.send(
      JSON.stringify({
        type: "exec",
        command: cmd,
        timeout_seconds: activeSession.timeout_seconds,
      }),
    );

    setCmdHistoryBySession((prev) => ({
      ...prev,
      [activeSession.session_id]: [
        ...(prev[activeSession.session_id] ?? []).slice(-49),
        cmd,
      ],
    }));
    setHistoryCursor(-1);
    setInputValue("");
  };

  const handleTerminate = () => {
    if (!activeSession) return;
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "terminate" }));
    } else {
      void terminateTerminalCommand(activeSession.session_id);
    }
  };

  const handleTimeoutChange = async (seconds: number) => {
    if (!activeSession) return;
    try {
      const updated = await updateTerminalSession(activeSession.session_id, {
        timeout_seconds: seconds,
      });
      setSessions((prev) =>
        prev.map((s) => (s.session_id === updated.session_id ? updated : s)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update timeout.");
    }
  };

  const shortCwd = activeSession?.cwd ?? activeProject.rootPath;

  return (
    <div className="flex h-full min-h-0 flex-row bg-canvas font-mono text-xs">
      {/* Main Terminal Stream Area */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {/* Session toolbar */}
        <div className="flex h-8 shrink-0 items-center justify-between gap-2 border-b border-border-subtle bg-surface/60 px-2.5 text-[11px]">
          <div className="flex min-w-0 items-center gap-2">
            {activeSession ? (
              <>
                <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[10px] font-semibold text-accent">
                  {SHELL_BADGE[activeSession.shell]}
                </span>
                <span className="truncate text-ink-secondary" title={activeSession.cwd}>
                  {shortCwd}
                </span>
                <span
                  className={`inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
                    activeSession.status === "running"
                      ? "bg-accent/15 text-accent"
                      : activeSession.status === "timed_out" || activeSession.status === "error"
                        ? "bg-err/15 text-err"
                        : activeSession.status === "terminated"
                          ? "bg-warn/15 text-warn"
                          : "bg-surface-elevated text-ink-muted"
                  }`}
                >
                  {activeSession.status === "running" && (
                    <Loader2 className="h-2.5 w-2.5 animate-spin" aria-hidden="true" />
                  )}
                  {activeSession.status}
                </span>
                {activeSession.last_exit_code !== null && (
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] ${
                      activeSession.last_exit_code === 0
                        ? "bg-ok/15 text-ok"
                        : "bg-err/15 text-err"
                    }`}
                  >
                    exit {activeSession.last_exit_code}
                  </span>
                )}
              </>
            ) : (
              <span className="text-ink-muted">No active terminal session</span>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {activeSession && (
              <>
                <label className="hidden items-center gap-1 text-[10px] text-ink-muted sm:flex" title="Command execution timeout">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  <select
                    aria-label="Command timeout"
                    value={Math.round(activeSession.timeout_seconds)}
                    onChange={(event) => void handleTimeoutChange(Number(event.target.value))}
                    className="rounded border border-border-subtle bg-canvas px-1 py-0.5 text-[10px] text-ink-secondary focus:outline-none"
                  >
                    {TIMEOUT_OPTIONS.map((sec) => (
                      <option key={sec} value={sec}>
                        {sec}s
                      </option>
                    ))}
                  </select>
                </label>

                {activeSession.status === "running" && (
                  <button
                    type="button"
                    onClick={handleTerminate}
                    title="Terminate running process"
                    aria-label="Terminate running process"
                    className="inline-flex items-center gap-1 rounded border border-err/50 bg-err/15 px-1.5 py-0.5 text-[10px] font-medium text-err hover:bg-err/25"
                  >
                    <Square className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                    Kill
                  </button>
                )}

                <button
                  type="button"
                  title="Clear output"
                  aria-label="Clear terminal output"
                  onClick={() =>
                    setEntriesBySession((prev) => ({ ...prev, [activeSession.session_id]: [] }))
                  }
                  className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
                >
                  <Trash2 className="h-3 w-3" aria-hidden="true" />
                </button>
              </>
            )}

            <select
              aria-label="Select shell for new terminal"
              value={selectedShell}
              onChange={(event) => setSelectedShell(event.target.value as ShellType)}
              className="rounded border border-border-subtle bg-canvas px-1.5 py-0.5 text-[10px] text-ink focus:outline-none"
            >
              {shells.map((s) => (
                <option key={s.id} value={s.id} disabled={!s.available}>
                  {s.label}
                  {!s.available ? " (unavailable)" : ""}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => void handleNewSession()}
              title="New Terminal Session"
              aria-label="New Terminal Session"
              className="inline-flex items-center gap-1 rounded bg-accent px-2 py-0.5 text-[10.5px] font-medium text-canvas hover:bg-accent-hover"
            >
              <Plus className="h-3 w-3" aria-hidden="true" />
              New
            </button>
          </div>
        </div>

        {error && (
          <div role="alert" className="flex items-center gap-2 border-b border-err/40 bg-err/10 px-3 py-1.5 text-[11px] text-err">
            <Ban className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {/* Output stream */}
        <div
          onClick={() => inputRef.current?.focus()}
          className="min-h-0 flex-1 overflow-y-auto px-3 py-2 text-[11.5px] leading-relaxed"
        >
          {!activeSession ? (
            <div className="flex h-full flex-col items-center justify-center gap-2.5 text-center font-sans text-xs text-ink-muted">
              <TerminalIcon className="h-5 w-5 text-accent" aria-hidden="true" />
              <p>Click <strong>New</strong> to start a real local shell inside your workspace.</p>
              <p className="text-[11px]">
                Supports PowerShell, Windows CMD, and Bash (confined to workspace root).
              </p>
            </div>
          ) : activeEntries.length === 0 ? (
            <div className="text-[11px] text-ink-muted">
              {activeSession.title} ready ({wsConnected ? "stream connected" : "connecting…"}) in{" "}
              <span className="text-ink-secondary">{activeSession.cwd}</span>. Type a command below.
            </div>
          ) : (
            activeEntries.map((entry) => {
              if (entry.kind === "command") {
                return (
                  <div
                    key={entry.id}
                    className="mt-2 border-l-2 border-accent/60 pl-2 font-semibold text-ink first:mt-0"
                  >
                    {entry.text}
                  </div>
                );
              }
              if (entry.kind === "stderr") {
                return (
                  <pre
                    key={entry.id}
                    className="whitespace-pre-wrap break-words text-err/90"
                  >
                    {entry.text}
                  </pre>
                );
              }
              if (entry.kind === "meta") {
                return (
                  <div
                    key={entry.id}
                    className={`my-1 text-[10px] ${
                      entry.exitCode === 0 ? "text-ok/80" : "text-warn"
                    }`}
                  >
                    [{entry.text} · exit {entry.exitCode ?? "?"}]
                  </div>
                );
              }
              if (entry.kind === "error") {
                return (
                  <div key={entry.id} className="my-1 text-[11px] text-err">
                    [error] {entry.text}
                  </div>
                );
              }
              return (
                <pre
                  key={entry.id}
                  className="whitespace-pre-wrap break-words text-ink-secondary"
                >
                  {entry.text}
                </pre>
              );
            })
          )}
          <div ref={scrollEndRef} />
        </div>

        {/* Command / Stdin input */}
        {activeSession && (
          <div className="flex h-8 shrink-0 items-center gap-1.5 border-t border-border-subtle bg-surface/50 px-2.5">
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
            <input
              ref={inputRef}
              type="text"
              value={inputValue}
              onChange={(event) => setInputValue(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  handleSubmit();
                } else if (event.key === "c" && event.ctrlKey && !inputValue && activeSession.status === "running") {
                  event.preventDefault();
                  handleTerminate();
                } else if (event.key === "ArrowUp") {
                  const list = cmdHistoryBySession[activeSession.session_id] ?? [];
                  if (list.length === 0) return;
                  event.preventDefault();
                  const nextCursor = historyCursor === -1 ? list.length - 1 : Math.max(0, historyCursor - 1);
                  setHistoryCursor(nextCursor);
                  setInputValue(list[nextCursor] ?? "");
                } else if (event.key === "ArrowDown") {
                  const list = cmdHistoryBySession[activeSession.session_id] ?? [];
                  if (historyCursor === -1) return;
                  event.preventDefault();
                  const nextCursor = historyCursor + 1;
                  if (nextCursor >= list.length) {
                    setHistoryCursor(-1);
                    setInputValue("");
                  } else {
                    setHistoryCursor(nextCursor);
                    setInputValue(list[nextCursor] ?? "");
                  }
                }
              }}
              placeholder={
                activeSession.status === "running"
                  ? "Process running… type stdin + Enter, or press Ctrl+C / Kill"
                  : `Run command in ${activeSession.title}…`
              }
              aria-label="Terminal command input"
              className="w-full bg-transparent text-xs text-ink placeholder:text-ink-muted focus:outline-none"
            />
          </div>
        )}
      </div>

      {/* Right-hand terminal tabs sidebar */}
      {sessions.length > 0 && (
        <aside
          aria-label="Terminal sessions"
          className="flex w-40 shrink-0 flex-col border-l border-border-subtle bg-surface/50 p-1"
        >
          <div className="px-2 py-1 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
            Sessions ({sessions.length})
          </div>
          <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto">
            {sessions.map((sess) => {
              const isActive = sess.session_id === activeId;
              return (
                <li
                  key={sess.session_id}
                  className={`group flex items-center justify-between gap-1 rounded px-2 py-1 text-[11px] transition-colors ${
                    isActive
                      ? "bg-accent-soft text-ink"
                      : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setActiveId(sess.session_id)}
                    className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                  >
                    {sess.status === "running" ? (
                      <Loader2 className="h-3 w-3 shrink-0 animate-spin text-accent" aria-hidden="true" />
                    ) : (
                      <span className="shrink-0 font-mono text-[9px] font-bold text-accent">
                        {SHELL_BADGE[sess.shell]}
                      </span>
                    )}
                    <span className="truncate">{sess.title}</span>
                  </button>
                  <button
                    type="button"
                    title="Close session"
                    aria-label={`Close ${sess.title}`}
                    onClick={() => void handleCloseSession(sess.session_id)}
                    className="hidden rounded p-0.5 text-ink-muted hover:text-err group-hover:inline-flex"
                  >
                    <X className="h-3 w-3" aria-hidden="true" />
                  </button>
                </li>
              );
            })}
          </ul>
        </aside>
      )}
    </div>
  );
}
