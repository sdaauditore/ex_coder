import { useRef, useState } from "react";

interface ResizeHandleProps {
  direction: "horizontal" | "vertical";
  ariaLabel: string;
  onDragDelta: (delta: number) => void;
  onReset?: () => void;
}

export function ResizeHandle({
  direction,
  ariaLabel,
  onDragDelta,
  onReset,
}: ResizeHandleProps) {
  const lastPosRef = useRef<number>(0);
  const [dragging, setDragging] = useState(false);

  const isHorizontal = direction === "horizontal";

  return (
    <div
      role="separator"
      aria-orientation={isHorizontal ? "vertical" : "horizontal"}
      aria-label={ariaLabel}
      tabIndex={0}
      onDoubleClick={onReset}
      onPointerDown={(event) => {
        event.preventDefault();
        lastPosRef.current = isHorizontal ? event.clientX : event.clientY;
        setDragging(true);
        (event.currentTarget as HTMLDivElement).setPointerCapture(event.pointerId);
        document.body.style.userSelect = "none";
        document.body.style.cursor = isHorizontal ? "col-resize" : "row-resize";
      }}
      onPointerMove={(event) => {
        if (!dragging) return;
        const current = isHorizontal ? event.clientX : event.clientY;
        const delta = current - lastPosRef.current;
        if (delta !== 0) {
          lastPosRef.current = current;
          onDragDelta(delta);
        }
      }}
      onPointerUp={(event) => {
        if (!dragging) return;
        setDragging(false);
        try {
          (event.currentTarget as HTMLDivElement).releasePointerCapture(event.pointerId);
        } catch {
          // Ignore if capture already lost
        }
        document.body.style.userSelect = "";
        document.body.style.cursor = "";
      }}
      onPointerCancel={() => {
        setDragging(false);
        document.body.style.userSelect = "";
        document.body.style.cursor = "";
      }}
      title="Drag to resize (double-click to reset)"
      className={`group relative shrink-0 select-none transition-colors focus-visible:outline-1 focus-visible:outline-accent ${
        isHorizontal
          ? "w-1 cursor-col-resize bg-border-subtle hover:bg-accent/70"
          : "h-1 cursor-row-resize bg-border-subtle hover:bg-accent/70"
      } ${dragging ? "bg-accent" : ""}`}
    >
      <span
        aria-hidden="true"
        className={
          isHorizontal
            ? "absolute inset-y-0 -left-1 -right-1"
            : "absolute inset-x-0 -top-1 -bottom-1"
        }
      />
    </div>
  );
}
