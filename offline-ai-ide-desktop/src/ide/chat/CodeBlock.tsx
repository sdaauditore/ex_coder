import { useMemo, useState } from "react";
import { Check, Copy } from "lucide-react";
import * as monaco from "monaco-editor";
import { ensureMonacoInitialized } from "../services/monaco";

interface CodeBlockProps {
  code: string;
  language?: string;
}

const LANGUAGE_ALIASES: Record<string, string> = {
  ts: "typescript",
  tsx: "typescript",
  js: "javascript",
  jsx: "javascript",
  py: "python",
  sh: "shell",
  bash: "shell",
  zsh: "shell",
  ps1: "powershell",
  pwsh: "powershell",
  yml: "yaml",
  md: "markdown",
  jsonc: "json",
  txt: "plaintext",
  text: "plaintext",
  diff: "plaintext",
};

function resolveLanguage(raw?: string): string {
  const clean = (raw ?? "").trim().toLowerCase();
  if (!clean) return "plaintext";
  return LANGUAGE_ALIASES[clean] ?? clean;
}

function tokenClassForType(tokenType: string): string {
  const t = tokenType.toLowerCase();
  if (t.includes("comment")) return "text-[#6b7488] italic";
  if (t.includes("string")) return "text-[#8bd5a8]";
  if (t.includes("number")) return "text-[#f0b97a]";
  if (t.includes("keyword") || t.includes("storage")) return "text-[#8ea8ff]";
  if (t.includes("type") || t.includes("interface") || t.includes("class")) return "text-[#7fd4e6]";
  if (t.includes("regexp")) return "text-[#f59e7d]";
  if (t.includes("delimiter") || t.includes("operator")) return "text-[#a6b2cb]";
  if (t.includes("tag")) return "text-[#8ea8ff]";
  if (t.includes("attribute")) return "text-[#7fd4e6]";
  return "text-ink";
}

export function CodeBlock({ code, language }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const monacoLang = resolveLanguage(language);
  const displayLang = (language || monacoLang || "text").toLowerCase();

  const tokenizedLines = useMemo(() => {
    try {
      ensureMonacoInitialized();
      const lines = code.split("\n");
      const known = monaco.languages.getLanguages().some((l) => l.id === monacoLang);
      if (!known || monacoLang === "plaintext") {
        return lines.map((line) => [{ text: line, cls: "text-ink-secondary" }]);
      }
      const tokensPerLine = monaco.editor.tokenize(code, monacoLang);
      return lines.map((line, lineIdx) => {
        const lineTokens = tokensPerLine[lineIdx] ?? [];
        if (lineTokens.length === 0) return [{ text: line, cls: "text-ink" }];
        const spans: Array<{ text: string; cls: string }> = [];
        for (let i = 0; i < lineTokens.length; i += 1) {
          const start = lineTokens[i].offset;
          const end = i + 1 < lineTokens.length ? lineTokens[i + 1].offset : line.length;
          if (end <= start) continue;
          spans.push({
            text: line.slice(start, end),
            cls: tokenClassForType(lineTokens[i].type),
          });
        }
        return spans;
      });
    } catch {
      return code.split("\n").map((line) => [{ text: line, cls: "text-ink-secondary" }]);
    }
  }, [code, monacoLang]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback copy via temporary textarea for restricted clipboard contexts.
      const ta = document.createElement("textarea");
      ta.value = code;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1800);
      } finally {
        document.body.removeChild(ta);
      }
    }
  };

  return (
    <div className="my-2 overflow-hidden rounded-lg border border-border-strong bg-[#090b10]">
      <div className="flex h-7 items-center justify-between border-b border-border-subtle bg-surface/90 px-2.5 text-[10px]">
        <span className="font-mono font-medium text-ink-muted uppercase">{displayLang}</span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium text-ink-secondary transition-colors hover:bg-surface-hover hover:text-ink"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-ok" aria-hidden="true" />
              <span className="text-ok">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" aria-hidden="true" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-2.5 font-mono text-[11px] leading-relaxed">
        <code>
          {tokenizedLines.map((spans, lineIdx) => (
            <div key={lineIdx} className="min-h-[1.2em]">
              {spans.length === 0 ? "\n" : spans.map((s, idx) => (
                <span key={idx} className={s.cls}>
                  {s.text}
                </span>
              ))}
            </div>
          ))}
        </code>
      </pre>
    </div>
  );
}
