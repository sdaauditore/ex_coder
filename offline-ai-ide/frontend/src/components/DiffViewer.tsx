interface DiffViewerProps {
  diff: string;
  maxHeightClass?: string;
}

export function DiffViewer({ diff, maxHeightClass = "max-h-72" }: DiffViewerProps) {
  if (!diff.trim()) {
    return (
      <div className="rounded border border-border-subtle bg-canvas px-3 py-4 text-center font-mono text-[11px] text-ink-muted">
        No line differences to display.
      </div>
    );
  }

  const lines = diff.split(/\r?\n/);

  return (
    <pre
      className={`${maxHeightClass} overflow-auto rounded border border-border-subtle bg-[#090b10] p-2 font-mono text-[10.5px] leading-relaxed`}
    >
      {lines.map((line, idx) => {
        let cls = "text-ink-secondary";
        if (line.startsWith("+++") || line.startsWith("---")) {
          cls = "text-ink-muted font-semibold";
        } else if (line.startsWith("@@")) {
          cls = "text-accent";
        } else if (line.startsWith("+")) {
          cls = "bg-ok/10 text-ok block";
        } else if (line.startsWith("-")) {
          cls = "bg-err/10 text-err block";
        }
        return (
          <div key={idx} className={`whitespace-pre px-1 ${cls}`}>
            {line || " "}
          </div>
        );
      })}
    </pre>
  );
}
