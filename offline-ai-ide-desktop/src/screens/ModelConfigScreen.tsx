import { useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, Cpu } from "lucide-react";
import { ModelManagementPage } from "../ide/settings/ModelManagementPage";
import { useModels } from "../ide/hooks/useModels";
import { fetchHardware, type CompatibilityAnalysis } from "../services/hardware";
import type { ScreenId } from "../types/app";

interface ModelConfigScreenProps {
  onNavigate: (screen: ScreenId) => void;
  onCompleteSetup: () => void;
}

export function ModelConfigScreen({ onNavigate, onCompleteSetup }: ModelConfigScreenProps) {
  const modelsState = useModels();
  const [compat, setCompat] = useState<CompatibilityAnalysis | null>(null);

  useEffect(() => {
    fetchHardware()
      .then((res) => setCompat(res.compatibility))
      .catch(() => {});
  }, []);

  return (
    <div className="flex h-full flex-col overflow-y-auto p-6">
      <div className="mx-auto w-full max-w-4xl space-y-5">
        <div className="space-y-1">
          <div className="text-[11px] font-medium uppercase tracking-wider text-accent">
            Step 03 · Local Ollama Models
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">Model Configuration</h1>
          <p className="text-xs text-ink-secondary">
            Manage locally installed Ollama models on <code className="font-mono">http://127.0.0.1:11434</code>.
            No cloud APIs and no pre-bundled LLM weights.
          </p>
        </div>

        {compat && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-strong bg-surface px-4 py-3 text-xs">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-accent" aria-hidden="true" />
              <span className="text-ink-secondary">
                Hardware target:{" "}
                <strong className="text-ink">{compat.selected_gpu_name}</strong> ({compat.rating})
              </span>
            </div>
            <span className="rounded border border-accent/40 bg-accent-soft px-2.5 py-0.5 font-mono text-[11px] text-accent">
              Recommended: {compat.recommended_model_size}
            </span>
          </div>
        )}

        <div className="rounded-lg border border-border-subtle bg-surface p-5">
          <ModelManagementPage modelsState={modelsState} />
        </div>

        <div className="flex items-center justify-between pt-2">
          <button
            type="button"
            onClick={() => onNavigate("hardware")}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle bg-surface px-3.5 py-2 text-xs font-medium text-ink-secondary hover:bg-surface-hover hover:text-ink"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Hardware Setup
          </button>
          <button
            type="button"
            onClick={onCompleteSetup}
            className="inline-flex items-center gap-1.5 rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover"
          >
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
            Complete Setup & Open Main IDE
          </button>
        </div>
      </div>
    </div>
  );
}
