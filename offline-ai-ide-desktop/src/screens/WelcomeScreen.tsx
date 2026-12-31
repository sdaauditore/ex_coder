import { ArrowRight, Box, CheckCircle2, Code2, Cpu, ShieldCheck, Sparkles } from "lucide-react";
import type { ScreenId } from "../types/app";

interface WelcomeScreenProps {
  setupCompleted: boolean;
  launchCount: number;
  onNavigate: (screen: ScreenId) => void;
  onCompleteSetup: () => void;
}

const SETUP_STEPS = [
  {
    step: "01",
    title: "Hardware Setup",
    description: "Inspect system CPU, RAM, and GPU capabilities in a later stage (placeholder).",
    icon: Cpu,
    target: "hardware" as ScreenId,
  },
  {
    step: "02",
    title: "Model Configuration",
    description: "Configure local inference runtime and offline coding models in a later stage (placeholder).",
    icon: Box,
    target: "models" as ScreenId,
  },
  {
    step: "03",
    title: "Main IDE Workspace",
    description: "Editor, project explorer, integrated terminal, and local assistant shell.",
    icon: Code2,
    target: "ide" as ScreenId,
  },
];

export function WelcomeScreen({
  setupCompleted,
  launchCount,
  onNavigate,
  onCompleteSetup,
}: WelcomeScreenProps) {
  return (
    <div className="flex h-full items-center justify-center overflow-y-auto p-8">
      <div className="w-full max-w-3xl space-y-8">
        <div className="space-y-3">
          <div className="inline-flex items-center gap-2 rounded-full border border-border-strong bg-surface px-3 py-1 text-[11px] font-medium text-ink-secondary">
            <Sparkles className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            <span>
              {setupCompleted
                ? `Welcome back · Launch #${launchCount}`
                : "First Launch Detected · Step 1 Foundation"}
            </span>
          </div>
          <h1 className="text-3xl font-semibold tracking-tight text-ink">
            Offline AI IDE
          </h1>
          <p className="max-w-xl text-sm leading-relaxed text-ink-secondary">
            A standalone Windows desktop foundation built with Tauri 2, React, TypeScript,
            and SQLite configuration persistence. Designed to operate locally with no cloud dependencies.
          </p>
        </div>

        <div className="grid gap-3 md:grid-cols-3">
          {SETUP_STEPS.map(({ step, title, description, icon: Icon, target }) => (
            <button
              key={step}
              type="button"
              onClick={() => onNavigate(target)}
              className="group flex flex-col items-start gap-2.5 rounded-lg border border-border-subtle bg-surface p-4 text-left transition-colors hover:border-border-strong hover:bg-surface-elevated"
            >
              <div className="flex w-full items-center justify-between">
                <span className="flex h-8 w-8 items-center justify-center rounded-md bg-accent-soft text-accent">
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="font-mono text-[11px] text-ink-muted">{step}</span>
              </div>
              <div>
                <div className="text-sm font-medium text-ink">{title}</div>
                <p className="mt-1 text-xs leading-relaxed text-ink-muted">{description}</p>
              </div>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border-subtle bg-surface p-4">
          <div className="flex items-center gap-2.5 text-xs text-ink-secondary">
            <ShieldCheck className="h-4 w-4 shrink-0 text-ok" aria-hidden="true" />
            <span>
              Local-only desktop shell. No GPU scan, Ollama install, or model download runs in Step 1.
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => onNavigate("hardware")}
              className="inline-flex items-center gap-1.5 rounded-md border border-border-strong bg-surface-elevated px-3.5 py-2 text-xs font-medium text-ink transition-colors hover:bg-surface-hover"
            >
              Review Setup Steps
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>

            <button
              type="button"
              onClick={onCompleteSetup}
              className="inline-flex items-center gap-1.5 rounded-md bg-accent px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-accent-hover"
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              {setupCompleted ? "Open Main IDE" : "Complete Setup & Open IDE"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
