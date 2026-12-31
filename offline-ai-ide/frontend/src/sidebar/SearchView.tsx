import { useEffect, useMemo, useState } from "react";
import { FileCode2, Loader2, Search } from "lucide-react";
import {
  searchWorkspaceContent,
  searchWorkspaceFiles,
  type ContentSearchGroup,
  type FileSearchResult,
} from "../services/fs";
import { useIDE } from "../state/IDEContext";

type SearchMode = "content" | "files";

export function SearchView() {
  const { activeProject, dispatch } = useIDE();
  const [mode, setMode] = useState<SearchMode>("content");
  const [query, setQuery] = useState("");
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [wholeWord, setWholeWord] = useState(false);
  const [useRegex, setUseRegex] = useState(false);

  const [diskGroups, setDiskGroups] = useState<ContentSearchGroup[]>([]);
  const [diskFiles, setDiskFiles] = useState<FileSearchResult[]>([]);
  const [diskTotal, setDiskTotal] = useState(0);
  const [diskLoading, setDiskLoading] = useState(false);
  const [diskError, setDiskError] = useState<string | null>(null);

  const isDisk = activeProject.source === "backend-disk";

  // Backend-powered search for real disk workspaces.
  useEffect(() => {
    if (!isDisk) return;
    if (!query.trim()) {
      setDiskGroups([]);
      setDiskFiles([]);
      setDiskTotal(0);
      setDiskError(null);
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(() => {
      setDiskLoading(true);
      setDiskError(null);
      const run =
        mode === "files"
          ? searchWorkspaceFiles(query, 100).then((items) => {
              if (!cancelled) {
                setDiskFiles(items);
                setDiskTotal(items.length);
              }
            })
          : searchWorkspaceContent({
              q: query,
              case_sensitive: caseSensitive,
              whole_word: wholeWord,
              regex: useRegex,
              limit: 200,
            }).then((resp) => {
              if (!cancelled) {
                setDiskGroups(resp.groups);
                setDiskTotal(resp.total_matches);
              }
            });

      void run
        .catch((err) => {
          if (!cancelled) {
            setDiskError(err instanceof Error ? err.message : "Search failed.");
          }
        })
        .finally(() => {
          if (!cancelled) setDiskLoading(false);
        });
    }, 180);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [isDisk, mode, query, caseSensitive, wholeWord, useRegex]);

  // Client-side search for local-workspace fallback projects.
  const localContent = useMemo(() => {
    if (isDisk || mode !== "content" || !query) {
      return { groups: [] as ContentSearchGroup[], total: 0, error: null as string | null };
    }
    let regex: RegExp;
    try {
      const source = useRegex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const wrapped = wholeWord ? `\\b${source}\\b` : source;
      regex = new RegExp(wrapped, caseSensitive ? "g" : "gi");
    } catch (err) {
      return {
        groups: [] as ContentSearchGroup[],
        total: 0,
        error: err instanceof Error ? err.message : "Invalid regular expression.",
      };
    }

    const out: ContentSearchGroup[] = [];
    let count = 0;
    for (const file of Object.values(activeProject.files)) {
      if (file.deleted) continue;
      const lines = file.content.split(/\r?\n/);
      const matches: ContentSearchGroup["matches"] = [];
      for (let i = 0; i < lines.length; i += 1) {
        regex.lastIndex = 0;
        const m = regex.exec(lines[i]);
        if (m) {
          matches.push({ line: i + 1, column: m.index + 1, text: lines[i].trim() || "(blank line)" });
          count += 1;
          if (matches.length >= 25) break;
        }
      }
      if (matches.length > 0) out.push({ path: file.path, matches });
    }
    return { groups: out.sort((a, b) => a.path.localeCompare(b.path)), total: count, error: null };
  }, [isDisk, mode, query, caseSensitive, wholeWord, useRegex, activeProject.files]);

  const localFiles = useMemo(() => {
    if (isDisk || mode !== "files") return [];
    const q = query.trim().toLowerCase();
    return Object.values(activeProject.files)
      .filter((f) => !f.deleted && (!q || f.path.toLowerCase().includes(q)))
      .sort((a, b) => a.path.localeCompare(b.path))
      .map((f) => ({ path: f.path, name: f.path.split("/").pop() ?? f.path, size_bytes: f.content.length }));
  }, [isDisk, mode, query, activeProject.files]);

  const groups = isDisk ? diskGroups : localContent.groups;
  const files = isDisk ? diskFiles : localFiles;
  const totalCount = isDisk
    ? diskTotal
    : mode === "files"
      ? localFiles.length
      : localContent.total;
  const error = isDisk ? diskError : localContent.error;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border-subtle px-3">
        <span className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
          Search
        </span>
        {query && !error && (
          <span className="inline-flex items-center gap-1 text-[10px] text-ink-muted">
            {diskLoading && <Loader2 className="h-3 w-3 animate-spin text-accent" aria-hidden="true" />}
            {totalCount} result{totalCount === 1 ? "" : "s"}
          </span>
        )}
      </div>

      <div className="shrink-0 space-y-2 border-b border-border-subtle p-2.5">
        <div className="grid grid-cols-2 gap-1 rounded-md border border-border-subtle bg-canvas p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setMode("content")}
            className={`rounded py-1 font-medium transition-colors ${
              mode === "content" ? "bg-surface-elevated text-ink" : "text-ink-muted hover:text-ink"
            }`}
          >
            Source Code
          </button>
          <button
            type="button"
            onClick={() => setMode("files")}
            className={`rounded py-1 font-medium transition-colors ${
              mode === "files" ? "bg-surface-elevated text-ink" : "text-ink-muted hover:text-ink"
            }`}
          >
            File Names
          </button>
        </div>

        <div className="flex items-center gap-1.5 rounded-md border border-border-subtle bg-canvas px-2 py-1.5 focus-within:border-accent">
          <Search className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={
              mode === "files" ? "Search files by name…" : "Search inside source code…"
            }
            aria-label={mode === "files" ? "Search files by name" : "Search across source code"}
            className="w-full bg-transparent text-xs text-ink placeholder:text-ink-muted focus:outline-none"
          />
        </div>

        {mode === "content" && (
          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-pressed={caseSensitive}
              onClick={() => setCaseSensitive((v) => !v)}
              title="Match Case"
              className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                caseSensitive
                  ? "border-accent bg-accent-soft text-accent"
                  : "border-border-subtle text-ink-muted hover:text-ink"
              }`}
            >
              Aa
            </button>
            <button
              type="button"
              aria-pressed={wholeWord}
              onClick={() => setWholeWord((v) => !v)}
              title="Match Whole Word"
              className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                wholeWord
                  ? "border-accent bg-accent-soft text-accent"
                  : "border-border-subtle text-ink-muted hover:text-ink"
              }`}
            >
              ab
            </button>
            <button
              type="button"
              aria-pressed={useRegex}
              onClick={() => setUseRegex((v) => !v)}
              title="Use Regular Expression"
              className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                useRegex
                  ? "border-accent bg-accent-soft text-accent"
                  : "border-border-subtle text-ink-muted hover:text-ink"
              }`}
            >
              .*
            </button>
          </div>
        )}

        {error && <p className="text-[11px] text-err">{error}</p>}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
        {!query ? (
          <p className="px-2 py-6 text-center text-xs text-ink-muted">
            {mode === "files"
              ? `Search filenames in ${activeProject.name}.`
              : `Search source code in ${activeProject.name}.`}
          </p>
        ) : mode === "files" ? (
          files.length === 0 ? (
            <p className="px-2 py-6 text-center text-xs text-ink-muted">No matching files.</p>
          ) : (
            <ul className="space-y-0.5">
              {files.map((item) => (
                <li key={item.path}>
                  <button
                    type="button"
                    onClick={() => dispatch({ type: "OPEN_FILE", path: item.path })}
                    className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs text-ink-secondary hover:bg-surface-hover hover:text-ink"
                  >
                    <FileCode2 className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                    <span className="truncate">{item.path}</span>
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : groups.length === 0 && !error && !diskLoading ? (
          <p className="px-2 py-6 text-center text-xs text-ink-muted">No matches found.</p>
        ) : (
          groups.map((group) => (
            <div key={group.path} className="mb-2">
              <button
                type="button"
                onClick={() => dispatch({ type: "OPEN_FILE", path: group.path })}
                className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs font-medium text-ink hover:bg-surface-hover"
              >
                <FileCode2 className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                <span className="truncate">{group.path}</span>
                <span className="ml-auto shrink-0 rounded bg-surface-elevated px-1 font-mono text-[10px] text-ink-muted">
                  {group.matches.length}
                </span>
              </button>
              <div className="mt-0.5 space-y-0.5 pl-4">
                {group.matches.map((match) => (
                  <button
                    key={`${group.path}:${match.line}:${match.column}`}
                    type="button"
                    onClick={() =>
                      dispatch({
                        type: "OPEN_FILE",
                        path: group.path,
                        reveal: { line: match.line, column: match.column },
                      })
                    }
                    className="flex w-full items-center gap-2 rounded px-1.5 py-0.5 text-left text-[11px] text-ink-secondary hover:bg-surface-hover hover:text-ink"
                  >
                    <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                      {match.line}
                    </span>
                    <span className="truncate font-mono">{match.text}</span>
                  </button>
                ))}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
