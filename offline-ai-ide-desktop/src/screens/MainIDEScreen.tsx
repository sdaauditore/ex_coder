import { App as FullIDEApp } from "../ide/App";
import { ErrorBoundary } from "../ide/components/ErrorBoundary";
import type { ScreenId } from "../types/app";

interface MainIDEScreenProps {
  onNavigate: (screen: ScreenId) => void;
}

export function MainIDEScreen(_props: MainIDEScreenProps) {
  return (
    <ErrorBoundary>
      <div className="h-full w-full overflow-hidden">
        <FullIDEApp />
      </div>
    </ErrorBoundary>
  );
}
