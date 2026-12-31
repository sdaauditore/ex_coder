import { useEffect, useRef } from "react";
import * as monaco from "monaco-editor";
import {
  ensureMonacoInitialized,
  getModelUriForFile,
  OFFLINE_IDE_THEME,
} from "../services/monaco";
import type { CursorPosition, EditorPreferences, ProjectFile } from "../types/ide";

interface MonacoEditorViewProps {
  projectId: string;
  file: ProjectFile;
  diffMode: boolean;
  prefs: EditorPreferences;
  reveal?: { line: number; column: number; nonce: number } | null;
  onRevealHandled?: () => void;
  onFocus: () => void;
  onChange: (content: string) => void;
  onCursorChange: (pos: CursorPosition | null) => void;
}

export function MonacoEditorView({
  projectId,
  file,
  diffMode,
  prefs,
  reveal,
  onRevealHandled,
  onFocus,
  onChange,
  onCursorChange,
}: MonacoEditorViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const codeEditorRef = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const diffEditorRef = useRef<monaco.editor.IStandaloneDiffEditor | null>(null);
  const onChangeRef = useRef(onChange);
  const onFocusRef = useRef(onFocus);
  const onCursorRef = useRef(onCursorChange);
  const suppressChangeRef = useRef(false);

  onChangeRef.current = onChange;
  onFocusRef.current = onFocus;
  onCursorRef.current = onCursorChange;

  useEffect(() => {
    ensureMonacoInitialized();
    const container = containerRef.current;
    if (!container) return;

    const uri = getModelUriForFile(projectId, file.path);
    let model = monaco.editor.getModel(uri);
    if (!model) {
      model = monaco.editor.createModel(file.content, file.language, uri);
    } else {
      if (model.getLanguageId() !== file.language) {
        monaco.editor.setModelLanguage(model, file.language);
      }
      if (model.getValue() !== file.content) {
        suppressChangeRef.current = true;
        model.setValue(file.content);
        suppressChangeRef.current = false;
      }
    }

    const commonOptions: monaco.editor.IStandaloneEditorConstructionOptions = {
      theme: OFFLINE_IDE_THEME,
      automaticLayout: true,
      fontSize: prefs.fontSize,
      tabSize: prefs.tabSize,
      wordWrap: prefs.wordWrap,
      minimap: { enabled: prefs.minimap },
      lineNumbers: prefs.lineNumbers,
      fontFamily: '"Cascadia Code", "JetBrains Mono", Consolas, ui-monospace, monospace',
      fontLigatures: true,
      scrollBeyondLastLine: false,
      renderWhitespace: "selection",
      padding: { top: 10, bottom: 10 },
      smoothScrolling: true,
    };

    const disposables: monaco.IDisposable[] = [];

    if (diffMode) {
      const originalUri = monaco.Uri.parse(
        `inmemory://offline-ide-baseline/${encodeURIComponent(projectId)}/${encodeURIComponent(file.path)}`,
      );
      let originalModel = monaco.editor.getModel(originalUri);
      const baselineText = file.baselineContent ?? "";
      if (!originalModel) {
        originalModel = monaco.editor.createModel(baselineText, file.language, originalUri);
      } else {
        originalModel.setValue(baselineText);
        monaco.editor.setModelLanguage(originalModel, file.language);
      }

      const diffEditor = monaco.editor.createDiffEditor(container, {
        ...commonOptions,
        readOnly: false,
        originalEditable: false,
        renderSideBySide: true,
      });
      diffEditor.setModel({ original: originalModel, modified: model });
      diffEditorRef.current = diffEditor;
      codeEditorRef.current = null;

      const modifiedEditor = diffEditor.getModifiedEditor();
      disposables.push(
        modifiedEditor.onDidFocusEditorText(() => onFocusRef.current()),
        modifiedEditor.onDidChangeCursorPosition((event) => {
          onCursorRef.current({
            lineNumber: event.position.lineNumber,
            column: event.position.column,
          });
        }),
        model.onDidChangeContent(() => {
          if (!suppressChangeRef.current && model) {
            onChangeRef.current(model.getValue());
          }
        }),
      );

      return () => {
        disposables.forEach((d) => d.dispose());
        diffEditor.setModel(null);
        diffEditor.dispose();
        diffEditorRef.current = null;
        originalModel?.dispose();
      };
    }

    const editor = monaco.editor.create(container, {
      ...commonOptions,
      model,
    });
    codeEditorRef.current = editor;
    diffEditorRef.current = null;

    const initialPos = editor.getPosition();
    if (initialPos) {
      onCursorRef.current({
        lineNumber: initialPos.lineNumber,
        column: initialPos.column,
      });
    }

    disposables.push(
      editor.onDidFocusEditorText(() => onFocusRef.current()),
      editor.onDidChangeCursorPosition((event) => {
        onCursorRef.current({
          lineNumber: event.position.lineNumber,
          column: event.position.column,
        });
      }),
      model.onDidChangeContent(() => {
        if (!suppressChangeRef.current && model) {
          onChangeRef.current(model.getValue());
        }
      }),
    );

    return () => {
      disposables.forEach((d) => d.dispose());
      editor.dispose();
      codeEditorRef.current = null;
    };
    // Rebuild editor only when file identity, project, or diffMode changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, file.path, diffMode]);

  // Sync external content updates (e.g. Git discard) into active model without losing undo unnecessarily.
  useEffect(() => {
    const uri = getModelUriForFile(projectId, file.path);
    const model = monaco.editor.getModel(uri);
    if (!model) return;
    if (model.getLanguageId() !== file.language) {
      monaco.editor.setModelLanguage(model, file.language);
    }
    if (model.getValue() !== file.content) {
      suppressChangeRef.current = true;
      model.setValue(file.content);
      suppressChangeRef.current = false;
    }
  }, [projectId, file.path, file.content, file.language]);

  // Live update Monaco preferences.
  useEffect(() => {
    const opts: monaco.editor.IEditorOptions = {
      fontSize: prefs.fontSize,
      wordWrap: prefs.wordWrap,
      minimap: { enabled: prefs.minimap },
      lineNumbers: prefs.lineNumbers,
    };
    codeEditorRef.current?.updateOptions(opts);
    diffEditorRef.current?.getModifiedEditor().updateOptions(opts);
    diffEditorRef.current?.getOriginalEditor().updateOptions(opts);

    const model = monaco.editor.getModel(getModelUriForFile(projectId, file.path));
    model?.updateOptions({ tabSize: prefs.tabSize });
  }, [prefs, projectId, file.path]);

  // Reveal line/column requested from Search or Problems.
  useEffect(() => {
    if (!reveal) return;
    const editor = diffEditorRef.current?.getModifiedEditor() ?? codeEditorRef.current;
    if (!editor) return;
    const pos = { lineNumber: reveal.line, column: reveal.column };
    editor.setPosition(pos);
    editor.revealPositionInCenter(pos);
    editor.focus();
    onRevealHandled?.();
  }, [reveal, onRevealHandled]);

  return <div ref={containerRef} className="min-h-0 w-full flex-1" />;
}
