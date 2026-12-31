import { useCallback, useEffect, useState } from "react";
import {
  BookmarkPlus,
  GitCommitHorizontal,
  History,
  Loader2,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { DiffViewer } from "../components/DiffViewer";
import { Modal } from "../components/Modal";
import {
  createCheckpoint,
  fetchCheckpoints,
  fetchGitDiff,
  fetchGitLog,
  fetchGitStatus,
  gitCommit,
  gitRevertFile,
  gitStage,
  gitUnstage,
  restoreCheckpoint,
  runAiCodeReview,
  type CodeReviewResultDTO,
  type GitCheckpointDTO,
  type GitCommitDTO,
  type GitFileEntry,
  type GitStatusDTO,
} from "../services/git";
import { useIDE } from "../state/IDEContext";

export function GitView() {
  const { activeProject, dispatch, refreshDiskTree } = useIDE();
  const isDisk = activeProject.source === "backend-disk";

  const [status, setStatus] = useState<GitStatusDTO | null>(null);
  const [commits, setCommits] = useState<GitCommitDTO[]>([]);
  const [checkpoints, setCheckpoints] = useState<GitCheckpointDTO[]>([]);
  const [commitMessage, setCommitMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmRevert, setConfirmRevert] = useState<string | null>(null);
  const [confirmRestoreCp, setConfirmRestoreCp] = useState<string | null>(null);

  const [diffModal, setDiffModal] = useState<{
    title: string;
    diff: string;
  } | null>(null);

  const [reviewing, setReviewing] = useState(false);
  const [reviewResult, setReviewResult] = useState<CodeReviewResultDTO | null>(null);

  const refreshAll = useCallback(async () => {
    if (!isDisk) return;
    setLoading(true);
    setError(null);
    try {
      const [st, cps] = await Promise.all([fetchGitStatus(), fetchCheckpoints()]);
      setStatus(st);
      setCheckpoints(cps);
      if (st.is_repo) {
        setCommits(await fetchGitLog(20));
      } else {
        setCommits([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to inspect Git repository.");
    } finally {
      setLoading(false);
    }
  }, [isDisk]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll, activeProject.rootPath]);

  const handleViewDiff = async (path: string, staged: boolean) => {
    try {
      const res = await fetchGitDiff(path, staged);
      setDiffModal({
        title: `${path} (${staged ? "staged" : "working tree"})`,
        diff: res.diff,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load diff.");
    }
  };

  const handleCommit = async () => {
    const msg = commitMessage.trim();
    if (!msg) return;
    setError(null);
    try {
      const res = await gitCommit(msg);
      setCommitMessage("");
      dispatch({
        type: "ADD_LOG",
        level: "info",
        source: "git",
        message: `Committed ${res.commit}: ${msg}`,
      });
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Commit failed.");
    }
  };

  const handleRevert = async (path: string) => {
    setError(null);
    try {
      await gitRevertFile(path, true);
      setConfirmRevert(null);
      await refreshDiskTree();
      await refreshAll();
      dispatch({
        type: "ADD_LOG",
        level: "warn",
        source: "git",
        message: `Reverted changes in ${path}.`,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Revert failed.");
    }
  };

  const handleReview = async (staged: boolean) => {
    setReviewing(true);
    setError(null);
    try {
      const res = await runAiCodeReview({ staged });
      setReviewResult(res);
      if (res.error) setError(res.error);
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI code review failed.");
    } finally {
      setReviewing(false);
    }
  };

  const handleRestoreCheckpoint = async (id: string) => {
    setError(null);
    try {
      await restoreCheckpoint(id, true);
      setConfirmRestoreCp(null);
      await refreshDiskTree();
      await refreshAll();
      dispatch({
        type: "ADD_LOG",
        level: "info",
        source: "git",
        message: `Restored checkpoint ${id}.`,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to restore checkpoint.");
    }
  };

  const renderRow = (entry: GitFileEntry, isStaged: boolean) => {
    const color =
      entry.kind === "added" || entry.kind === "untracked"
        ? "text-ok"
        : entry.kind === "deleted"
          ? "text-err"
          : "text-warn";
    const letter = entry.kind === "untracked" ? "U" : entry.status;

    return (
      <div
        key={`${isStaged ? "S" : "U"}:${entry.path}`}
        className="group flex h-7 items-center justify-between gap-1 rounded px-2 text-xs text-ink-secondary hover:bg-surface-hover hover:text-ink"
      >
        <button
          type="button"
          onClick={() => void handleViewDiff(entry.path, isStaged)}
          title={`View diff: ${entry.path}`}
          className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
        >
          <span className={`truncate ${entry.kind === "deleted" ? "line-through opacity-75" : ""}`}>
            {entry.path.split("/").pop()}
          </span>
          <span className="truncate text-[10px] text-ink-muted">
            {entry.path.includes("/") ? entry.path.slice(0, entry.path.lastIndexOf("/")) : ""}
          </span>
        </button>

        <div className="flex shrink-0 items-center gap-1">
          {!isStaged && (
            <button
              type="button"
              title="Revert changes"
              aria-label={`Revert ${entry.path}`}
              onClick={() => setConfirmRevert(entry.path)}
              className="hidden rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-err group-hover:inline-flex"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            title={isStaged ? "Unstage file" : "Stage file"}
            aria-label={isStaged ? `Unstage ${entry.path}` : `Stage ${entry.path}`}
            onClick={() =>
              void (isStaged ? gitUnstage([entry.path]) : gitStage([entry.path]))
                .then(refreshAll)
                .catch((e) => setError(e instanceof Error ? e.message : "Git error"))
            }
            className="hidden rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-ink group-hover:inline-flex"
          >
            {isStaged ? <Minus className="h-3 w-3" aria-hidden="true" /> : <Plus className="h-3 w-3" aria-hidden="true" />}
          </button>
          <span className={`font-mono text-[10px] font-semibold ${color}`}>{letter}</span>
        </div>
      </div>
    );
  };

  if (!isDisk) {
    return (
      <div className="p-4 text-xs text-ink-muted">
        Open a real project folder from disk to use live Git integration, diffs, checkpoints, and
        AI code review.
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border-subtle px-3">
        <span className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
          Source Control
        </span>
        <div className="flex items-center gap-1">
          {status?.branch && (
            <span className="rounded bg-surface-elevated px-1.5 py-0.5 font-mono text-[10px] text-ink-secondary">
              {status.branch}
            </span>
          )}
          <button
            type="button"
            title="Create manual checkpoint"
            aria-label="Create checkpoint"
            onClick={() => void createCheckpoint("manual").then(refreshAll)}
            className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
          >
            <BookmarkPlus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            title="Refresh Git status"
            aria-label="Refresh Git status"
            onClick={() => void refreshAll()}
            className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="m-2 rounded border border-err/40 bg-err/10 px-2.5 py-1.5 text-[11px] text-err">
          {error}
        </div>
      )}

      {confirmRevert && (
        <div className="m-2 rounded border border-err/40 bg-err/10 p-2 text-[11px]">
          <p className="break-all text-ink">
            Revert all changes in <code className="font-mono font-semibold">{confirmRevert}</code>?
          </p>
          <div className="mt-1.5 flex gap-1.5">
            <button
              type="button"
              onClick={() => void handleRevert(confirmRevert)}
              className="rounded bg-err px-2 py-0.5 font-medium text-canvas"
            >
              Revert
            </button>
            <button
              type="button"
              onClick={() => setConfirmRevert(null)}
              className="rounded border border-border-subtle bg-surface px-2 py-0.5 text-ink-secondary"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {status && !status.is_repo && (
        <div className="m-2 rounded border border-border-subtle bg-canvas/60 p-3 text-[11px] text-ink-muted">
          This folder is not a Git repository. File snapshot checkpoints still work automatically
          before agent modifications.
        </div>
      )}

      {status?.is_repo && (
        <div className="shrink-0 space-y-2 border-b border-border-subtle p-2.5">
          <textarea
            rows={2}
            value={commitMessage}
            onChange={(e) => setCommitMessage(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                void handleCommit();
              }
            }}
            placeholder="Commit message…"
            className="w-full resize-none rounded-md border border-border-subtle bg-canvas px-2.5 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
          <div className="flex gap-1.5">
            <button
              type="button"
              disabled={!commitMessage.trim() || status.staged.length === 0}
              onClick={() => void handleCommit()}
              className="flex h-7 flex-1 items-center justify-center gap-1 rounded-md bg-accent px-2 text-xs font-medium text-canvas hover:bg-accent-hover disabled:opacity-40"
            >
              <GitCommitHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              Commit ({status.staged.length})
            </button>
            <button
              type="button"
              disabled={reviewing || (status.staged.length === 0 && status.unstaged.length === 0)}
              onClick={() => void handleReview(status.staged.length > 0)}
              title="Run AI Code Review on diff"
              className="inline-flex h-7 items-center gap-1 rounded-md border border-border-subtle bg-surface-elevated px-2 text-[11px] font-medium text-ink hover:border-accent/60 disabled:opacity-40"
            >
              {reviewing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" aria-hidden="true" />
              ) : (
                <Sparkles className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
              )}
              Review
            </button>
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-1.5">
        {status?.is_repo && (
          <>
            {status.staged.length > 0 && (
              <div>
                <div className="flex items-center justify-between px-2 py-1 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
                  <span>Staged ({status.staged.length})</span>
                  <button
                    type="button"
                    onClick={() => void gitUnstage([], true).then(refreshAll)}
                    className="text-accent hover:underline"
                  >
                    Unstage All
                  </button>
                </div>
                {status.staged.map((f) => renderRow(f, true))}
              </div>
            )}

            <div>
              <div className="flex items-center justify-between px-2 py-1 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
                <span>Changes ({status.unstaged.length + status.untracked.length})</span>
                {status.unstaged.length + status.untracked.length > 0 && (
                  <button
                    type="button"
                    onClick={() => void gitStage([], true).then(refreshAll)}
                    className="text-accent hover:underline"
                  >
                    Stage All
                  </button>
                )}
              </div>
              {status.unstaged.length === 0 && status.untracked.length === 0 ? (
                <p className="px-2 py-2 text-xs text-ink-muted">Working tree clean.</p>
              ) : (
                <>
                  {status.unstaged.map((f) => renderRow(f, false))}
                  {status.untracked.map((f) => renderRow(f, false))}
                </>
              )}
            </div>
          </>
        )}

        {/* Checkpoints */}
        {checkpoints.length > 0 && (
          <div className="border-t border-border-subtle pt-2">
            <div className="flex items-center gap-1 px-2 py-1 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
              <ShieldCheck className="h-3 w-3 text-ok" aria-hidden="true" />
              Checkpoints ({checkpoints.length})
            </div>
            <ul className="space-y-1 px-1">
              {checkpoints.slice(0, 8).map((cp) => (
                <li key={cp.id} className="rounded border border-border-subtle bg-canvas/50 px-2 py-1.5 text-[11px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-ink">{cp.label}</span>
                    {confirmRestoreCp === cp.id ? (
                      <div className="flex gap-1">
                        <button
                          type="button"
                          onClick={() => void handleRestoreCheckpoint(cp.id)}
                          className="rounded bg-warn px-1.5 py-0.5 text-[9.5px] font-medium text-canvas"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmRestoreCp(null)}
                          className="text-[9.5px] text-ink-muted"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmRestoreCp(cp.id)}
                        className="text-[10px] font-medium text-accent hover:underline"
                      >
                        Restore
                      </button>
                    )}
                  </div>
                  <div className="mt-0.5 font-mono text-[9.5px] text-ink-muted">
                    {cp.id} · {cp.kind}
                    {cp.commit ? ` (${cp.commit})` : ""}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Commit History */}
        {commits.length > 0 && (
          <div className="border-t border-border-subtle pt-2">
            <div className="flex items-center gap-1 px-2 py-1 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
              <History className="h-3 w-3" aria-hidden="true" />
              Commit History
            </div>
            <ul className="space-y-1 px-1">
              {commits.map((c) => (
                <li key={c.hash} className="rounded px-2 py-1.5 text-xs hover:bg-surface-hover">
                  <div className="truncate font-medium text-ink">{c.subject}</div>
                  <div className="mt-0.5 flex items-center justify-between font-mono text-[10px] text-ink-muted">
                    <span>{c.short_hash} · {c.author}</span>
                    <span>{new Date(c.date).toLocaleDateString()}</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Diff Modal */}
      <Modal
        open={Boolean(diffModal)}
        title={diffModal?.title ?? "Diff"}
        maxWidthClass="max-w-3xl"
        onClose={() => setDiffModal(null)}
      >
        <div className="p-4">
          <DiffViewer diff={diffModal?.diff ?? ""} maxHeightClass="max-h-[65vh]" />
        </div>
      </Modal>

      {/* AI Code Review Modal */}
      <Modal
        open={Boolean(reviewResult)}
        title="AI Code Review"
        subtitle={
          reviewResult?.scope ? `Scope: ${reviewResult.scope}` : "Offline diff analysis"
        }
        maxWidthClass="max-w-2xl"
        onClose={() => setReviewResult(null)}
      >
        <div className="space-y-3 p-4 text-xs">
          {reviewResult?.error ? (
            <div className="rounded border border-err/40 bg-err/10 p-3 text-err">
              {reviewResult.error}
            </div>
          ) : (
            <>
              <p className="rounded border border-border-subtle bg-canvas/70 p-3 text-ink-secondary">
                {reviewResult?.summary}
              </p>
              {reviewResult && reviewResult.findings.length === 0 ? (
                <p className="text-center text-ok">No issues flagged in the reviewed diff.</p>
              ) : (
                <ul className="space-y-2">
                  {reviewResult?.findings.map((f, idx) => (
                    <li
                      key={idx}
                      className={`rounded-lg border p-3 ${
                        f.severity === "critical"
                          ? "border-err/50 bg-err/10"
                          : f.severity === "warning"
                            ? "border-warn/40 bg-warn/10"
                            : "border-border-subtle bg-canvas/70"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{f.title}</span>
                        <div className="flex gap-1 font-mono text-[9.5px] uppercase">
                          <span className="rounded bg-canvas px-1.5 py-0.5 text-accent">
                            {f.category}
                          </span>
                          <span
                            className={`rounded bg-canvas px-1.5 py-0.5 ${
                              f.severity === "critical"
                                ? "text-err"
                                : f.severity === "warning"
                                  ? "text-warn"
                                  : "text-ink-muted"
                            }`}
                          >
                            {f.severity}
                          </span>
                        </div>
                      </div>
                      {f.file && (
                        <div className="mt-1 font-mono text-[10px] text-ink-muted">
                          {f.file}
                          {f.line ? `:${f.line}` : ""}
                        </div>
                      )}
                      <p className="mt-1 text-[11px] text-ink-secondary">{f.description}</p>
                      {f.suggestion && (
                        <p className="mt-1 text-[11px] text-ok">Fix: {f.suggestion}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </Modal>
    </div>
  );
}
