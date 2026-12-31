import { useCallback, useEffect, useState } from "react";
import {
  BrainCircuit,
  Database,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import {
  addMemoryEntry,
  clearProjectMemory,
  deleteMemoryEntry,
  fetchIndexStatus,
  fetchMemoryEntries,
  runProjectIndex,
  searchProjectIndex,
  updateMemoryEntry,
  type IndexedSymbolDTO,
  type IndexRunResultDTO,
  type IndexSummaryDTO,
  type MemoryEntryDTO,
} from "../services/intelligence";
import { useIDE } from "../state/IDEContext";

const CATEGORY_LABELS: Record<string, string> = {
  architecture: "Architecture",
  important_file: "Important File",
  user_instruction: "User Instruction",
  convention: "Convention",
  decision: "Decision",
  completed_task: "Completed Task",
  known_issue: "Known Issue",
};

export function MemoryPanel() {
  const { activeProject, dispatch } = useIDE();
  const [summary, setSummary] = useState<IndexSummaryDTO | null>(null);
  const [lastRun, setLastRun] = useState<IndexRunResultDTO | null>(null);
  const [indexing, setIndexing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [symbolQuery, setSymbolQuery] = useState("");
  const [symbols, setSymbols] = useState<IndexedSymbolDTO[]>([]);

  const [categories, setCategories] = useState<string[]>(Object.keys(CATEGORY_LABELS));
  const [entries, setEntries] = useState<MemoryEntryDTO[]>([]);
  const [filterCat, setFilterCat] = useState<string>("");
  const [memQuery, setMemQuery] = useState("");

  const [newCat, setNewCat] = useState("convention");
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [confirmClear, setConfirmClear] = useState(false);

  const isDisk = activeProject.source === "backend-disk";

  const refreshAll = useCallback(async () => {
    if (!isDisk) return;
    setError(null);
    try {
      const [sum, mem] = await Promise.all([
        fetchIndexStatus(),
        fetchMemoryEntries(filterCat || undefined, memQuery || undefined),
      ]);
      setSummary(sum);
      setCategories(mem.categories);
      setEntries(mem.entries);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load project intelligence.");
    }
  }, [isDisk, filterCat, memQuery]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    if (!isDisk || !symbolQuery.trim()) {
      setSymbols([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void searchProjectIndex(symbolQuery)
        .then((res) => setSymbols(res.symbols))
        .catch(() => setSymbols([]));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [isDisk, symbolQuery]);

  const handleIndex = async (incremental: boolean) => {
    setIndexing(true);
    setError(null);
    try {
      const res = await runProjectIndex(incremental);
      setLastRun(res);
      await refreshAll();
      dispatch({
        type: "ADD_LOG",
        level: "info",
        source: "index",
        message: `${incremental ? "Incremental" : "Full"} index complete: ${res.files_indexed} updated, ${res.files_skipped_unchanged} unchanged, ${res.total_symbols} symbols (${res.duration_ms}ms).`,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Indexing failed.");
    } finally {
      setIndexing(false);
    }
  };

  const handleAddMemory = async () => {
    if (!newTitle.trim() || !newContent.trim()) return;
    setError(null);
    try {
      await addMemoryEntry({ category: newCat, title: newTitle, content: newContent });
      setNewTitle("");
      setNewContent("");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save memory.");
    }
  };

  const handleSaveEdit = async () => {
    if (editingId === null || !editTitle.trim() || !editContent.trim()) return;
    try {
      await updateMemoryEntry(editingId, { title: editTitle, content: editContent });
      setEditingId(null);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update memory.");
    }
  };

  if (!isDisk) {
    return (
      <div className="rounded-lg border border-warn/35 bg-warn/10 p-4 text-xs text-ink-secondary">
        Open a real project folder from disk to build an offline SQLite index and persistent project
        memory.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {error && (
        <div role="alert" className="rounded-md border border-err/40 bg-err/10 px-3 py-2 text-xs text-err">
          {error}
        </div>
      )}

      {/* Project Index Section */}
      <section className="space-y-3 rounded-lg border border-border-subtle bg-canvas/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-accent" aria-hidden="true" />
            <div>
              <h3 className="text-sm font-semibold text-ink">Offline Project Index</h3>
              <p className="font-mono text-[10px] text-ink-muted">
                Tree-sitter:{" "}
                {summary?.engines.tree_sitter.available
                  ? summary.engines.tree_sitter.languages.join(", ")
                  : "unavailable"}{" "}
                · ripgrep: {summary?.engines.ripgrep.available ? "installed" : "Python fallback"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={indexing}
              onClick={() => void handleIndex(true)}
              className="inline-flex h-7 items-center gap-1.5 rounded-md bg-accent px-2.5 text-xs font-medium text-canvas hover:bg-accent-hover disabled:opacity-50"
            >
              {indexing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              Index Incrementally
            </button>
            <button
              type="button"
              disabled={indexing}
              onClick={() => void handleIndex(false)}
              className="h-7 rounded-md border border-border-subtle bg-surface-elevated px-2.5 text-xs text-ink hover:border-accent/60 disabled:opacity-50"
            >
              Full Re-index
            </button>
          </div>
        </div>

        <dl className="grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Indexed Files</dt>
            <dd className="mt-0.5 font-mono text-ink">{summary?.file_count ?? 0}</dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Symbols</dt>
            <dd className="mt-0.5 font-mono text-accent">{summary?.symbol_count ?? 0}</dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Frameworks</dt>
            <dd className="mt-0.5 truncate font-mono text-ink">
              {summary?.frameworks.length ? summary.frameworks.join(", ") : "—"}
            </dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Dep / Config Files</dt>
            <dd className="mt-0.5 font-mono text-ink">
              {summary?.dependency_files.length ?? 0} / {summary?.config_files.length ?? 0}
            </dd>
          </div>
        </dl>

        {lastRun && (
          <div className="rounded border border-ok/30 bg-ok/10 px-2.5 py-1.5 font-mono text-[10.5px] text-ok">
            Last run ({lastRun.incremental ? "incremental" : "full"}): {lastRun.files_indexed}{" "}
            updated, {lastRun.files_skipped_unchanged} unchanged, {lastRun.files_removed} removed ·{" "}
            {lastRun.duration_ms}ms · parsers: {lastRun.parsers_used.join(", ") || "none"}
          </div>
        )}

        {summary && Object.keys(summary.languages).length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(summary.languages).map(([lang, count]) => (
              <span
                key={lang}
                className="rounded border border-border-subtle bg-surface px-2 py-0.5 font-mono text-[10px] text-ink-secondary"
              >
                {lang}: {count}
              </span>
            ))}
          </div>
        )}

        {/* Indexed Symbol Search */}
        <div className="space-y-2 pt-1">
          <div className="flex items-center gap-2 rounded-md border border-border-subtle bg-surface px-2.5 py-1.5 focus-within:border-accent">
            <Search className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
            <input
              type="text"
              value={symbolQuery}
              onChange={(e) => setSymbolQuery(e.target.value)}
              placeholder="Search indexed classes, functions, methods…"
              className="w-full bg-transparent text-xs text-ink placeholder:text-ink-muted focus:outline-none"
            />
          </div>
          {symbols.length > 0 && (
            <ul className="max-h-40 divide-y divide-border-subtle/50 overflow-y-auto rounded border border-border-subtle bg-surface">
              {symbols.map((sym, idx) => (
                <li key={`${sym.path}:${sym.line}:${sym.name}:${idx}`}>
                  <button
                    type="button"
                    onClick={() => {
                      dispatch({
                        type: "OPEN_FILE",
                        path: sym.path,
                        reveal: { line: sym.line, column: 1 },
                      });
                      dispatch({ type: "SET_SETTINGS_OPEN", open: false });
                    }}
                    className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left text-[11px] hover:bg-surface-hover"
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="rounded bg-accent-soft px-1 font-mono text-[9.5px] text-accent">
                        {sym.kind}
                      </span>
                      <span className="truncate font-mono font-medium text-ink">{sym.name}</span>
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                      {sym.path}:{sym.line}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {/* Persistent Project Memory Section */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BrainCircuit className="h-4 w-4 text-accent" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-ink">
              Persistent Project Memory ({entries.length})
            </h3>
          </div>

          {confirmClear ? (
            <div className="flex items-center gap-1.5 text-xs">
              <button
                type="button"
                onClick={() => {
                  void clearProjectMemory(filterCat || undefined).then(() => {
                    setConfirmClear(false);
                    void refreshAll();
                  });
                }}
                className="rounded bg-err px-2 py-1 text-[11px] font-medium text-canvas"
              >
                Confirm Clear
              </button>
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="rounded border border-border-subtle bg-surface px-2 py-1 text-[11px] text-ink-secondary"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              disabled={entries.length === 0}
              onClick={() => setConfirmClear(true)}
              className="rounded border border-border-subtle bg-surface-elevated px-2.5 py-1 text-[11px] text-ink-muted hover:border-err/50 hover:text-err disabled:opacity-40"
            >
              Clear {filterCat ? CATEGORY_LABELS[filterCat] : "All"} Memory
            </button>
          )}
        </div>

        {/* Add New Memory Form */}
        <div className="space-y-2 rounded-lg border border-border-subtle bg-canvas/60 p-3">
          <div className="flex flex-wrap gap-2">
            <select
              aria-label="Memory category"
              value={newCat}
              onChange={(e) => setNewCat(e.target.value)}
              className="rounded border border-border-subtle bg-surface px-2 py-1 text-xs text-ink"
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {CATEGORY_LABELS[cat] ?? cat}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Title (e.g. Error handling convention)"
              className="flex-1 rounded border border-border-subtle bg-surface px-2.5 py-1 text-xs text-ink focus:border-accent focus:outline-none"
            />
          </div>
          <textarea
            rows={2}
            value={newContent}
            onChange={(e) => setNewContent(e.target.value)}
            placeholder="Details persisted in SQLite and retrieved automatically before agent tasks…"
            className="w-full resize-none rounded border border-border-subtle bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none"
          />
          <button
            type="button"
            disabled={!newTitle.trim() || !newContent.trim()}
            onClick={() => void handleAddMemory()}
            className="inline-flex items-center gap-1.5 rounded bg-accent px-2.5 py-1 text-xs font-medium text-canvas hover:bg-accent-hover disabled:opacity-40"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Add Memory
          </button>
        </div>

        {/* Filter */}
        <div className="flex flex-wrap gap-2">
          <select
            aria-label="Filter memory category"
            value={filterCat}
            onChange={(e) => setFilterCat(e.target.value)}
            className="rounded border border-border-subtle bg-canvas px-2 py-1 text-xs text-ink"
          >
            <option value="">All Categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {CATEGORY_LABELS[cat] ?? cat}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={memQuery}
            onChange={(e) => setMemQuery(e.target.value)}
            placeholder="Filter memory entries…"
            className="flex-1 rounded border border-border-subtle bg-canvas px-2.5 py-1 text-xs text-ink focus:border-accent focus:outline-none"
          />
        </div>

        {/* Memory List */}
        {entries.length === 0 ? (
          <p className="rounded-lg border border-border-subtle bg-canvas/40 py-6 text-center text-xs text-ink-muted">
            No project memory entries yet. Index the project or add conventions/instructions above.
          </p>
        ) : (
          <ul className="space-y-2">
            {entries.map((entry) => (
              <li
                key={entry.id}
                className="rounded-lg border border-border-subtle bg-canvas/60 p-3 text-xs"
              >
                {editingId === entry.id ? (
                  <div className="space-y-2">
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="w-full rounded border border-accent bg-surface px-2 py-1 text-xs text-ink"
                    />
                    <textarea
                      rows={2}
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                      className="w-full rounded border border-accent bg-surface px-2 py-1 text-xs text-ink"
                    />
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => void handleSaveEdit()}
                        className="rounded bg-ok px-2 py-0.5 text-[11px] font-medium text-canvas"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded border border-border-subtle px-2 py-0.5 text-[11px] text-ink-secondary"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded border border-accent/35 bg-accent-soft px-1.5 py-0.5 text-[9.5px] font-medium text-accent">
                          {CATEGORY_LABELS[entry.category] ?? entry.category}
                        </span>
                        <span className="font-semibold text-ink">{entry.title}</span>
                        <span className="font-mono text-[9.5px] text-ink-muted">
                          ({entry.source})
                        </span>
                      </div>
                      <p className="mt-1 whitespace-pre-wrap text-[11px] leading-relaxed text-ink-secondary">
                        {entry.content}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        title="Edit memory"
                        onClick={() => {
                          setEditingId(entry.id);
                          setEditTitle(entry.title);
                          setEditContent(entry.content);
                        }}
                        className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        title="Delete memory"
                        onClick={() => void deleteMemoryEntry(entry.id).then(refreshAll)}
                        className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-err"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
