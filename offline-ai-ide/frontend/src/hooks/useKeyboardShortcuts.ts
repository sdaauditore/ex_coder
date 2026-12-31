import { useEffect } from "react";
import { useIDE } from "../state/IDEContext";

export function useKeyboardShortcuts(): void {
  const { state, dispatch, saveActiveFile } = useIDE();

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const mod = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();

      if (key === "escape") {
        if (state.commandPaletteMode !== "closed") {
          event.preventDefault();
          dispatch({ type: "SET_PALETTE", mode: "closed" });
        } else if (state.settingsOpen) {
          event.preventDefault();
          dispatch({ type: "SET_SETTINGS_OPEN", open: false });
        } else if (state.newProjectOpen) {
          event.preventDefault();
          dispatch({ type: "SET_NEW_PROJECT_OPEN", open: false });
        } else if (state.openFolderModalOpen) {
          event.preventDefault();
          dispatch({ type: "SET_OPEN_FOLDER_MODAL", open: false });
        }
        return;
      }

      if (!mod) return;

      if (key === "k" || (event.shiftKey && key === "p")) {
        event.preventDefault();
        dispatch({
          type: "SET_PALETTE",
          mode: state.commandPaletteMode === "commands" ? "closed" : "commands",
        });
      } else if (key === "p" && !event.shiftKey) {
        event.preventDefault();
        dispatch({
          type: "SET_PALETTE",
          mode: state.commandPaletteMode === "files" ? "closed" : "files",
        });
      } else if (key === "s" && !event.shiftKey) {
        event.preventDefault();
        void saveActiveFile();
      } else if (key === "b" && !event.shiftKey) {
        event.preventDefault();
        dispatch({ type: "UPDATE_LAYOUT", patch: { leftOpen: !state.layout.leftOpen } });
      } else if (key === "j" && !event.shiftKey) {
        event.preventDefault();
        dispatch({ type: "UPDATE_LAYOUT", patch: { bottomOpen: !state.layout.bottomOpen } });
      } else if (key === "l" && !event.shiftKey) {
        event.preventDefault();
        dispatch({
          type: "UPDATE_LAYOUT",
          patch: { rightOpen: !state.layout.rightOpen },
        });
      } else if (event.key === "\\") {
        event.preventDefault();
        dispatch({ type: "TOGGLE_SPLIT" });
      } else if (key === "," && !event.shiftKey) {
        event.preventDefault();
        dispatch({ type: "SET_SETTINGS_OPEN", open: !state.settingsOpen });
      } else if (event.shiftKey && key === "f") {
        event.preventDefault();
        dispatch({ type: "SET_LEFT_TAB", tab: "search" });
      } else if (event.shiftKey && key === "g") {
        event.preventDefault();
        dispatch({ type: "SET_LEFT_TAB", tab: "git" });
      } else if (key === "w" && event.altKey) {
        const activeTab = state.groups[state.activeGroup].activeTab;
        if (activeTab) {
          event.preventDefault();
          dispatch({ type: "CLOSE_TAB", group: state.activeGroup, path: activeTab });
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [state, dispatch, saveActiveFile]);
}
