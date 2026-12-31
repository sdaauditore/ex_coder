import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error.message || "Unexpected interface error.",
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("[Offline AI IDE] Uncaught React error:", error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-screen w-screen flex-col items-center justify-center bg-canvas p-6 text-center text-ink">
          <div className="max-w-md space-y-3 rounded-lg border border-err/40 bg-surface p-6">
            <h1 className="text-base font-semibold text-err">Interface Error Caught</h1>
            <p className="text-xs text-ink-secondary">
              Offline AI IDE encountered an unexpected rendering error. Your files on disk and
              SQLite database were not affected.
            </p>
            <pre className="max-h-32 overflow-auto rounded bg-canvas p-2 text-left font-mono text-[10px] text-ink-muted">
              {this.state.message}
            </pre>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-md bg-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-accent/90"
            >
              Reload IDE
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
