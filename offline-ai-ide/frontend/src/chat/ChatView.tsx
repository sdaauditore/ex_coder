import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileCode2,
  Loader2,
  MessageSquarePlus,
  Paperclip,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  X,
} from "lucide-react";
import type { UseModelsResult } from "../hooks/useModels";
import { streamChatCompletion } from "../services/chat";
import { useIDE } from "../state/IDEContext";
import { AGENT_MODES } from "../types/ide";
import { MarkdownRenderer } from "./MarkdownRenderer";

interface ChatViewProps {
  modelsState: UseModelsResult;
}

const CONTEXT_BUDGETS = [
  { value: 8000, label: "8k chars" },
  { value: 14000, label: "14k chars" },
  { value: 24000, label: "24k chars" },
  { value: 36000, label: "36k chars" },
];

export function ChatView({ modelsState }: ChatViewProps) {
  const { state, activeProject, activeConversation, dispatch } = useIDE();
  const [draft, setDraft] = useState("");
  const [attachedPaths, setAttachedPaths] = useState<string[]>([]);
  const [includeActiveFile, setIncludeActiveFile] = useState(true);
  const [filePickerOpen, setFilePickerOpen] = useState(false);
  const [fileFilter, setFileFilter] = useState("");
  const [contextMenuOpen, setContextMenuOpen] = useState(false);
  const [includeRelevant, setIncludeRelevant] = useState(true);
  const [includeArchitecture, setIncludeArchitecture] = useState(true);
  const [contextBudget, setContextBudget] = useState(14000);
  const [errorContext, setErrorContext] = useState("");
  const [showErrorInput, setShowErrorInput] = useState(false);
  const [expandedContextMsg, setExpandedContextMsg] = useState<Record<string, boolean>>({});
  const [isStreaming, setIsStreaming] = useState(false);

  const streamAbortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const activeFilePath = state.groups[state.activeGroup].activeTab;
  const selectedModel = modelsState.defaultModel;
  const isOllamaRunning = Boolean(modelsState.provider?.running);

  const effectiveAttachedPaths = useMemo(() => {
    const out = new Set<string>(attachedPaths);
    if (includeActiveFile && activeFilePath && activeProject.files[activeFilePath]) {
      out.add(activeFilePath);
    }
    return Array.from(out).filter((p) => {
      const f = activeProject.files[p];
      return f && !f.deleted;
    });
  }, [attachedPaths, includeActiveFile, activeFilePath, activeProject.files]);

  const pickerCandidates = useMemo(() => {
    const q = fileFilter.trim().toLowerCase();
    return Object.values(activeProject.files)
      .filter((f) => !f.deleted && (!q || f.path.toLowerCase().includes(q)))
      .sort((a, b) => a.path.localeCompare(b.path))
      .slice(0, 40);
  }, [activeProject.files, fileFilter]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeConversation?.messages.length, isStreaming]);

  useEffect(() => {
    return () => streamAbortRef.current?.abort();
  }, []);

  const stopGeneration = () => {
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    setIsStreaming(false);
    modelsState.setLocalGeneration("idle", selectedModel);
  };

  const toggleAttachPath = (path: string) => {
    if (path === activeFilePath && includeActiveFile) {
      setIncludeActiveFile(false);
      setAttachedPaths((prev) => prev.filter((p) => p !== path));
      return;
    }
    setAttachedPaths((prev) =>
      prev.includes(path) ? prev.filter((p) => p !== path) : [...prev, path],
    );
  };

  const submit = async (overridePrompt?: string) => {
    const text = (overridePrompt ?? draft).trim();
    if (!text || isStreaming) return;

    const assistantMsgId = `msg-ai-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;

    // Pass loaded content for attached files (captures unsaved editor changes!),
    // or pass null so the backend reads the file safely from disk.
    const filePayloads = effectiveAttachedPaths.map((path) => {
      const file = activeProject.files[path];
      const hasContent = file && (activeProject.source !== "backend-disk" || file.loaded);
      return { path, content: hasContent ? file.content : null };
    });

    const priorMessages = (activeConversation?.messages ?? [])
      .filter((m) => (m.role === "user" || m.role === "assistant") && m.content.trim())
      .slice(-16)
      .map((m) => ({ role: m.role as "user" | "assistant", content: m.content }));

    const requestMessages = [...priorMessages, { role: "user" as const, content: text }];

    dispatch({
      type: "START_MODEL_CHAT",
      userContent: text,
      attachedFile: effectiveAttachedPaths[0] ?? null,
      attachedFiles: effectiveAttachedPaths,
      model: selectedModel,
      assistantMessageId: assistantMsgId,
    });
    if (!overridePrompt) setDraft("");
    setFilePickerOpen(false);
    setContextMenuOpen(false);

    if (!isOllamaRunning) {
      const errorMsg =
        modelsState.provider?.error ??
        "Ollama service is not running on localhost:11434. Open Model Management to check status.";
      dispatch({
        type: "UPDATE_ASSISTANT_MESSAGE",
        messageId: assistantMsgId,
        status: "error",
        error: errorMsg,
      });
      dispatch({ type: "ADD_LOG", level: "error", source: "ollama", message: errorMsg });
      dispatch({
        type: "ADD_TOOL_RUN",
        entry: {
          tool: "assistant.chat",
          target: selectedModel ?? "none",
          status: "unavailable",
          durationMs: 0,
        },
      });
      return;
    }

    if (!selectedModel) {
      const errorMsg =
        "No default model selected. Open Model Management to pick an installed Ollama model.";
      dispatch({
        type: "UPDATE_ASSISTANT_MESSAGE",
        messageId: assistantMsgId,
        status: "error",
        error: errorMsg,
      });
      dispatch({ type: "ADD_LOG", level: "warn", source: "models", message: errorMsg });
      return;
    }

    const controller = new AbortController();
    streamAbortRef.current = controller;
    setIsStreaming(true);
    modelsState.setLocalGeneration("loading", selectedModel);
    const startTs = performance.now();

    try {
      await streamChatCompletion(
        {
          messages: requestMessages,
          model: selectedModel,
          mode: state.agentMode,
          attached_files: filePayloads,
          error_context: errorContext.trim() || null,
          include_project_context: includeRelevant,
          include_architecture: includeArchitecture,
          max_context_chars: contextBudget,
        },
        (event) => {
          if (event.type === "context" && event.sources) {
            dispatch({
              type: "UPDATE_ASSISTANT_MESSAGE",
              messageId: assistantMsgId,
              contextSources: event.sources,
              contextChars: event.total_chars ?? 0,
            });
          } else if (event.type === "status") {
            const st = event.state === "generating" ? "streaming" : "loading";
            modelsState.setLocalGeneration(event.state ?? "loading", selectedModel);
            dispatch({ type: "UPDATE_ASSISTANT_MESSAGE", messageId: assistantMsgId, status: st });
          } else if (event.type === "delta" && event.content) {
            modelsState.setLocalGeneration("generating", selectedModel);
            dispatch({
              type: "UPDATE_ASSISTANT_MESSAGE",
              messageId: assistantMsgId,
              status: "streaming",
              appendDelta: event.content,
            });
          } else if (event.type === "done") {
            const elapsed = Math.round(performance.now() - startTs);
            modelsState.setLocalGeneration("idle", selectedModel, {
              last_tokens_per_sec: event.tokens_per_sec ?? null,
              last_duration_ms: event.eval_duration_ms ?? elapsed,
            });
            dispatch({
              type: "UPDATE_ASSISTANT_MESSAGE",
              messageId: assistantMsgId,
              status: "done",
              tokensPerSec: event.tokens_per_sec,
              durationMs: event.eval_duration_ms ?? elapsed,
            });
            dispatch({
              type: "ADD_ACTIVITY",
              item: {
                title: "Response generated",
                detail: `${selectedModel}${event.tokens_per_sec ? ` · ${event.tokens_per_sec} tok/s` : ""}`,
                status: "completed",
              },
            });
            dispatch({
              type: "ADD_TOOL_RUN",
              entry: {
                tool: "assistant.chat",
                target: selectedModel,
                status: "ok",
                durationMs: elapsed,
              },
            });
          } else if (event.type === "error") {
            const errText = event.error ?? "Model generation failed.";
            modelsState.setLocalGeneration("error", selectedModel, { last_error: errText });
            dispatch({
              type: "UPDATE_ASSISTANT_MESSAGE",
              messageId: assistantMsgId,
              status: "error",
              error: errText,
            });
            dispatch({ type: "ADD_LOG", level: "error", source: "ollama", message: errText });
            dispatch({
              type: "ADD_TOOL_RUN",
              entry: {
                tool: "assistant.chat",
                target: selectedModel,
                status: "error",
                durationMs: Math.round(performance.now() - startTs),
              },
            });
          }
        },
        controller.signal,
      );
    } catch (err) {
      if (controller.signal.aborted) {
        dispatch({
          type: "UPDATE_ASSISTANT_MESSAGE",
          messageId: assistantMsgId,
          status: "done",
        });
        dispatch({ type: "ADD_LOG", level: "info", source: "ollama", message: "Generation cancelled by user." });
      } else {
        const errText = err instanceof Error ? err.message : "Failed to reach backend chat stream.";
        modelsState.setLocalGeneration("error", selectedModel, { last_error: errText });
        dispatch({
          type: "UPDATE_ASSISTANT_MESSAGE",
          messageId: assistantMsgId,
          status: "error",
          error: errText,
        });
        dispatch({ type: "ADD_LOG", level: "error", source: "ollama", message: errText });
      }
    } finally {
      setIsStreaming(false);
      streamAbortRef.current = null;
      void modelsState.refresh();
    }
  };

  const quickPrompts = [
    {
      label: "Explain active file",
      prompt: activeFilePath
        ? `Explain how ${activeFilePath} works, including its main functions and edge cases.`
        : "Explain the purpose of this project.",
    },
    {
      label: "Project architecture",
      prompt: "Summarize the architecture and main modules of this project.",
    },
    {
      label: "Suggest improvements",
      prompt: activeFilePath
        ? `Suggest concrete code improvements for ${activeFilePath} using code blocks (do not apply automatically).`
        : "Suggest practical improvements for the project structure.",
    },
  ];

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Header */}
      <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-border-subtle px-3">
        <span className="truncate text-xs font-medium text-ink">
          {activeConversation?.title ?? "New conversation"}
        </span>
        <div className="flex shrink-0 items-center gap-1">
          <span
            title="Read-only assistant: suggests edits without modifying files automatically"
            className="hidden items-center gap-1 rounded border border-ok/30 bg-ok/10 px-1.5 py-0.5 text-[9.5px] font-medium text-ok sm:inline-flex"
          >
            <ShieldCheck className="h-2.5 w-2.5" aria-hidden="true" />
            Read-only
          </span>
          <button
            type="button"
            onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" })}
            title="Manage Local Models (Ollama)"
            aria-label="Manage Local Models"
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => dispatch({ type: "NEW_CONVERSATION" })}
            title="Start New Conversation"
            aria-label="Start New Conversation"
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Messages */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {!isOllamaRunning && (
          <div className="flex items-start gap-2 rounded-lg border border-warn/35 bg-warn/10 px-3 py-2 text-[11px] text-ink">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="font-medium text-warn">Local Ollama service not detected</p>
              <p className="mt-0.5 text-ink-secondary">
                {modelsState.provider?.installed
                  ? "Run 'ollama serve' to start local inference."
                  : "Install Ollama locally (e.g. winget install Ollama.Ollama) and pull a coding model."}
              </p>
              <button
                type="button"
                onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" })}
                className="mt-1.5 font-medium text-accent hover:underline"
              >
                Open Model Management →
              </button>
            </div>
          </div>
        )}

        {!activeConversation || activeConversation.messages.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-3 px-3 py-6 text-center">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/10 text-accent">
              <Bot className="h-4.5 w-4.5" aria-hidden="true" />
            </span>
            <div>
              <p className="text-xs font-medium text-ink">Offline Coding Assistant</p>
              <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
                Explains code, generates functions, diagnoses errors, and answers architecture
                questions using relevant project context on <code className="font-mono">localhost</code>.
              </p>
            </div>

            <div className="flex w-full flex-col gap-1.5 pt-1">
              {quickPrompts.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => setDraft(item.prompt)}
                  className="rounded-md border border-border-subtle bg-canvas/70 px-3 py-1.5 text-left text-[11px] text-ink-secondary transition-colors hover:border-accent/50 hover:text-ink"
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          activeConversation.messages.map((msg) => {
            if (msg.role === "system") {
              return (
                <div
                  key={msg.id}
                  className="rounded-lg border border-border-subtle bg-canvas/70 px-3 py-2 text-[11px] leading-relaxed text-ink-muted"
                >
                  {msg.content}
                </div>
              );
            }

            if (msg.role === "assistant") {
              const ctxOpen = Boolean(expandedContextMsg[msg.id]);
              return (
                <div
                  key={msg.id}
                  className="rounded-lg border border-border-subtle bg-canvas/80 px-3 py-2.5 text-xs text-ink"
                >
                  <div className="mb-1.5 flex items-center justify-between gap-2 text-[10px] text-ink-muted">
                    <span className="flex items-center gap-1.5 font-mono text-ink-secondary">
                      <Bot className="h-3 w-3 text-accent" aria-hidden="true" />
                      {msg.model ?? "assistant"}
                    </span>
                    <span className="font-mono">
                      {msg.status === "loading" && "Loading model…"}
                      {msg.status === "streaming" && "Generating…"}
                      {msg.status === "done" && msg.tokensPerSec ? `${msg.tokensPerSec} tok/s` : ""}
                    </span>
                  </div>

                  {/* Transparent Context Sources */}
                  {msg.contextSources && msg.contextSources.length > 0 && (
                    <div className="mb-2">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedContextMsg((prev) => ({
                            ...prev,
                            [msg.id]: !prev[msg.id],
                          }))
                        }
                        className="inline-flex items-center gap-1 rounded border border-border-subtle bg-surface px-1.5 py-0.5 text-[10px] text-ink-muted hover:text-ink"
                      >
                        {ctxOpen ? (
                          <ChevronDown className="h-2.5 w-2.5" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="h-2.5 w-2.5" aria-hidden="true" />
                        )}
                        Context: {msg.contextSources.length} source
                        {msg.contextSources.length === 1 ? "" : "s"}
                        {msg.contextChars ? ` · ${(msg.contextChars / 1000).toFixed(1)}k chars` : ""}
                      </button>
                      {ctxOpen && (
                        <ul className="mt-1 space-y-0.5 rounded border border-border-subtle bg-surface/60 p-1.5 font-mono text-[10px] text-ink-muted">
                          {msg.contextSources.map((src, i) => (
                            <li key={i} className="flex items-center justify-between gap-2">
                              <span className="truncate">
                                [{src.kind}] {src.label}
                              </span>
                              <span className="shrink-0">
                                {src.chars}c{src.truncated ? "*" : ""}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}

                  {msg.status === "loading" && !msg.content && (
                    <div className="flex items-center gap-2 py-1 text-[11px] text-ink-muted">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" aria-hidden="true" />
                      Loading local model into memory…
                    </div>
                  )}

                  {msg.content && <MarkdownRenderer content={msg.content} />}

                  {msg.status === "error" && msg.error && (
                    <div className="mt-1.5 rounded border border-err/40 bg-err/10 px-2.5 py-1.5 text-[11px] text-err">
                      {msg.error}
                    </div>
                  )}
                </div>
              );
            }

            const chips =
              msg.attachedFiles && msg.attachedFiles.length > 0
                ? msg.attachedFiles
                : msg.attachedFile
                  ? [msg.attachedFile]
                  : [];

            return (
              <div
                key={msg.id}
                className="rounded-lg border border-accent/25 bg-accent-soft/60 px-3 py-2.5 text-xs text-ink"
              >
                <div className="mb-1 flex flex-wrap items-center justify-between gap-1 text-[10px] text-ink-muted">
                  <span className="font-semibold text-accent uppercase">{msg.mode ?? "ask"}</span>
                  <span>
                    {new Date(msg.timestamp).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                </div>
                {chips.length > 0 && (
                  <div className="mb-1.5 flex flex-wrap gap-1">
                    {chips.map((fp) => (
                      <span
                        key={fp}
                        className="inline-flex items-center gap-1 rounded border border-border-subtle bg-canvas/70 px-1.5 py-0.5 font-mono text-[10px] text-ink-secondary"
                      >
                        <FileCode2 className="h-3 w-3 text-accent" aria-hidden="true" />
                        <span>{fp.split("/").pop()}</span>
                      </span>
                    ))}
                  </div>
                )}
                <p className="whitespace-pre-wrap break-words leading-relaxed">{msg.content}</p>
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      {/* Composer */}
      <div className="relative shrink-0 border-t border-border-subtle bg-surface p-2.5">
        {/* Multi-file attachment picker popover */}
        {filePickerOpen && (
          <div className="animate-ide-in mb-2 rounded-lg border border-border-strong bg-canvas p-2 shadow-xl">
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <input
                autoFocus
                type="text"
                value={fileFilter}
                onChange={(event) => setFileFilter(event.target.value)}
                placeholder="Filter project files to attach…"
                className="flex-1 rounded border border-border-subtle bg-surface px-2 py-1 text-[11px] text-ink focus:border-accent focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setFilePickerOpen(false)}
                className="rounded p-1 text-ink-muted hover:text-ink"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
            <ul className="max-h-40 space-y-0.5 overflow-y-auto">
              {pickerCandidates.map((file) => {
                const checked = effectiveAttachedPaths.includes(file.path);
                return (
                  <li key={file.path}>
                    <button
                      type="button"
                      onClick={() => toggleAttachPath(file.path)}
                      className={`flex w-full items-center justify-between gap-2 rounded px-2 py-1 text-left text-[11px] ${
                        checked
                          ? "bg-accent-soft text-ink"
                          : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
                      }`}
                    >
                      <span className="truncate font-mono">{file.path}</span>
                      {checked && <span className="shrink-0 text-[10px] text-accent">Attached</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {/* Context settings popover */}
        {contextMenuOpen && (
          <div className="animate-ide-in mb-2 space-y-2 rounded-lg border border-border-strong bg-canvas p-2.5 text-[11px] shadow-xl">
            <div className="flex items-center justify-between font-semibold text-ink">
              <span>Context Management</span>
              <button
                type="button"
                onClick={() => setContextMenuOpen(false)}
                className="text-ink-muted hover:text-ink"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
            <label className="flex items-center justify-between gap-2 text-ink-secondary">
              <span>Auto-select relevant project files</span>
              <input
                type="checkbox"
                checked={includeRelevant}
                onChange={(e) => setIncludeRelevant(e.target.checked)}
              />
            </label>
            <label className="flex items-center justify-between gap-2 text-ink-secondary">
              <span>Include architecture outline</span>
              <input
                type="checkbox"
                checked={includeArchitecture}
                onChange={(e) => setIncludeArchitecture(e.target.checked)}
              />
            </label>
            <label className="flex items-center justify-between gap-2 text-ink-secondary">
              <span>Context budget</span>
              <select
                value={contextBudget}
                onChange={(e) => setContextBudget(Number(e.target.value))}
                className="rounded border border-border-subtle bg-surface px-1.5 py-0.5 text-[10px] text-ink"
              >
                {CONTEXT_BUDGETS.map((b) => (
                  <option key={b.value} value={b.value}>
                    {b.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center justify-between gap-2 text-ink-secondary">
              <span>Attach error / traceback</span>
              <input
                type="checkbox"
                checked={showErrorInput}
                onChange={(e) => setShowErrorInput(e.target.checked)}
              />
            </label>
          </div>
        )}

        <div className="rounded-lg border border-border-strong bg-canvas p-2 focus-within:border-accent">
          {/* Attached file chips */}
          <div className="mb-1.5 flex flex-wrap items-center gap-1">
            {effectiveAttachedPaths.map((fp) => (
              <span
                key={fp}
                className="inline-flex max-w-full items-center gap-1 rounded border border-border-subtle bg-surface-elevated px-1.5 py-0.5 font-mono text-[10px] text-ink-secondary"
              >
                <FileCode2 className="h-3 w-3 shrink-0 text-accent" aria-hidden="true" />
                <span className="truncate">{fp.split("/").pop()}</span>
                <button
                  type="button"
                  aria-label={`Detach ${fp}`}
                  onClick={() => toggleAttachPath(fp)}
                  className="rounded hover:text-ink"
                >
                  <X className="h-2.5 w-2.5" aria-hidden="true" />
                </button>
              </span>
            ))}
            <button
              type="button"
              onClick={() => {
                setFilePickerOpen((v) => !v);
                setContextMenuOpen(false);
              }}
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-ink-muted hover:bg-surface-hover hover:text-ink"
            >
              <Paperclip className="h-3 w-3" aria-hidden="true" />
              Add File
            </button>
            <button
              type="button"
              onClick={() => {
                setContextMenuOpen((v) => !v);
                setFilePickerOpen(false);
              }}
              title="Context budget & options"
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-ink-muted hover:bg-surface-hover hover:text-ink"
            >
              <SlidersHorizontal className="h-3 w-3" aria-hidden="true" />
              Context
            </button>
          </div>

          {showErrorInput && (
            <textarea
              rows={2}
              value={errorContext}
              onChange={(event) => setErrorContext(event.target.value)}
              placeholder="Paste compiler error or stack trace to explain…"
              className="mb-1.5 w-full resize-none rounded border border-err/30 bg-err/5 px-2 py-1 font-mono text-[10.5px] text-ink placeholder:text-ink-muted focus:border-err/60 focus:outline-none"
            />
          )}

          <textarea
            rows={3}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void submit();
              }
            }}
            placeholder={
              selectedModel
                ? `Ask ${selectedModel}… (Enter to send)`
                : "Select a local Ollama model to chat…"
            }
            aria-label="AI chat prompt"
            className="w-full resize-none bg-transparent text-xs leading-relaxed text-ink placeholder:text-ink-muted focus:outline-none"
          />

          <div className="mt-2 flex items-center justify-between gap-2 border-t border-border-subtle pt-2">
            <div className="flex min-w-0 items-center gap-1.5">
              <select
                aria-label="Chat agent mode"
                value={state.agentMode}
                onChange={(event) =>
                  dispatch({
                    type: "SET_AGENT_MODE",
                    mode: event.target.value as typeof state.agentMode,
                  })
                }
                className="rounded border border-border-subtle bg-surface-elevated px-1.5 py-0.5 text-[10px] font-medium text-ink focus:outline-none"
              >
                {AGENT_MODES.map((m) => (
                  <option key={m.id} value={m.id} className="bg-surface">
                    {m.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" })}
                className="truncate font-mono text-[10px] text-ink-muted hover:text-accent"
                title="Click to manage models"
              >
                {selectedModel ?? "No model"}
              </button>
            </div>

            {isStreaming ? (
              <button
                type="button"
                onClick={stopGeneration}
                aria-label="Stop generation"
                className="inline-flex h-6 items-center gap-1 rounded-md border border-err/50 bg-err/15 px-2 text-[11px] font-medium text-err hover:bg-err/25"
              >
                <Square className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                Stop
              </button>
            ) : (
              <button
                type="button"
                disabled={!draft.trim()}
                onClick={() => void submit()}
                aria-label="Send message"
                className="inline-flex h-6 items-center gap-1 rounded-md bg-accent px-2 text-[11px] font-medium text-canvas transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Send className="h-3 w-3" aria-hidden="true" />
                Send
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
