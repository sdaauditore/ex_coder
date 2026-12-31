import { useState } from "react";
import { useIDE } from "../state/IDEContext";
import { Modal } from "./Modal";

export function NewProjectModal() {
  const { state, dispatch, createBlankProject } = useIDE();
  const [name, setName] = useState("");

  const submit = () => {
    const clean = name.trim();
    if (!clean) return;
    createBlankProject(clean);
    setName("");
  };

  return (
    <Modal
      open={state.newProjectOpen}
      title="New Workspace Project"
      subtitle="Create a local offline workspace project stored in browser state."
      maxWidthClass="max-w-md"
      onClose={() => {
        dispatch({ type: "SET_NEW_PROJECT_OPEN", open: false });
        setName("");
      }}
    >
      <div className="space-y-4 p-5">
        <label className="block space-y-1.5 text-xs">
          <span className="font-medium text-ink">Project Name</span>
          <input
            autoFocus
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") submit();
            }}
            placeholder="my-offline-app"
            className="w-full rounded-md border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
        </label>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => {
              dispatch({ type: "SET_NEW_PROJECT_OPEN", open: false });
              setName("");
            }}
            className="rounded-md border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-ink-secondary hover:text-ink"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!name.trim()}
            onClick={submit}
            className="rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-canvas transition-colors hover:bg-accent-hover disabled:opacity-40"
          >
            Create Project
          </button>
        </div>
      </div>
    </Modal>
  );
}
