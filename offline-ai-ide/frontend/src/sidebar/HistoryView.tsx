import { useMemo, useState } from "react";
import { MessageSquare, MessageSquarePlus, Pencil, Search, Trash2 } from "lucide-react";
import { useIDE } from "../state/IDEContext";

export function HistoryView({ compact = false }: { compact?: boolean }) {
  const { state, dispatch } = useIDE();
  const [query, setQuery] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return state.conversations.filter(
      (c) =>
        !q ||
        c.title.toLowerCase().includes(q) ||
        c.messages.some((m) => m.content.toLowerCase().includes(q)),
    );
  }, [state.conversations, query]);

  const commitRename = () => {
    if (editingId && draftTitle.trim()) {
      dispatch({ type: "RENAME_CONVERSATION", id: editingId, title: draftTitle });
    }
    setEditingId(null);
    setDraftTitle("");
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      {!compact && (
        <div className="flex h-9 shrink-0 items-center justify-between border-b border-border-subtle px-3">
          <span className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
            Conversations
          </span>
          <button
            type="button"
            onClick={() => dispatch({ type: "NEW_CONVERSATION" })}
            title="New Conversation"
            aria-label="New Conversation"
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="flex shrink-0 items-center gap-1.5 border-b border-border-subtle p-2.5">
        <div className="flex flex-1 items-center gap-1.5 rounded-md border border-border-subtle bg-canvas px-2 py-1 focus-within:border-accent">
          <Search className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Filter history…"
            aria-label="Filter conversation history"
            className="w-full bg-transparent text-xs text-ink placeholder:text-ink-muted focus:outline-none"
          />
        </div>
        {compact && (
          <button
            type="button"
            onClick={() => dispatch({ type: "NEW_CONVERSATION" })}
            title="New Conversation"
            aria-label="New Conversation"
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border-subtle bg-surface-elevated text-ink-muted hover:text-ink"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
        {filtered.length === 0 ? (
          <p className="px-2 py-6 text-center text-xs text-ink-muted">
            No conversations found.
          </p>
        ) : (
          filtered.map((conv) => {
            const isActive = conv.id === state.activeConversationId;
            return (
              <div
                key={conv.id}
                className={`group mb-0.5 rounded-md px-2 py-2 transition-colors ${
                  isActive
                    ? "bg-accent-soft text-ink"
                    : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
                }`}
              >
                {editingId === conv.id ? (
                  <input
                    autoFocus
                    type="text"
                    value={draftTitle}
                    onChange={(event) => setDraftTitle(event.target.value)}
                    onBlur={commitRename}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") commitRename();
                      if (event.key === "Escape") {
                        setEditingId(null);
                        setDraftTitle("");
                      }
                    }}
                    className="w-full rounded border border-accent bg-canvas px-1.5 py-0.5 text-xs text-ink focus:outline-none"
                  />
                ) : (
                  <div className="flex items-start justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => dispatch({ type: "SELECT_CONVERSATION", id: conv.id })}
                      className="flex min-w-0 flex-1 items-start gap-2 text-left"
                    >
                      <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-medium">{conv.title}</div>
                        <div className="mt-0.5 text-[10px] text-ink-muted">
                          {conv.messages.length} msg ·{" "}
                          {new Date(conv.updatedAt).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </div>
                      </div>
                    </button>
                    <div className="hidden shrink-0 items-center gap-0.5 group-hover:flex">
                      <button
                        type="button"
                        title="Rename conversation"
                        aria-label={`Rename ${conv.title}`}
                        onClick={() => {
                          setEditingId(conv.id);
                          setDraftTitle(conv.title);
                        }}
                        className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-ink"
                      >
                        <Pencil className="h-3 w-3" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        title="Delete conversation"
                        aria-label={`Delete ${conv.title}`}
                        onClick={() => dispatch({ type: "DELETE_CONVERSATION", id: conv.id })}
                        className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-err"
                      >
                        <Trash2 className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
