"use client";

import { useAi } from "@/store/ai";
import { buttonClass, primaryClass } from "@/lib/ui";

/** Shown over the graph while AI suggestions are waiting for the user's decision. */
export function SuggestionBanner() {
  const enabled = useAi((state) => state.enabled);
  const open = useAi((state) => state.open);
  const suggestions = useAi((state) => state.suggestions);
  const busy = useAi((state) => state.busy);
  const decideAll = useAi((state) => state.decideAll);
  const openPanel = useAi((state) => state.openPanel);
  const count = suggestions.edges.length + suggestions.groups.length;
  if (!enabled || count === 0 || open) return null;

  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-16 z-10 flex justify-center px-3">
      <div className="pointer-events-auto flex flex-wrap items-center gap-3 rounded-2xl border border-focus/40 bg-white px-4 py-2.5 text-sm shadow-card" role="status">
        <span>
          <strong>AI suggestions</strong> · {count} {count === 1 ? "suggestion" : "suggestions"} to review
        </span>
        <button className={primaryClass} type="button" disabled={Boolean(busy)} onClick={() => void decideAll(true)}>Accept all</button>
        <button className={buttonClass} type="button" onClick={() => openPanel("suggestions")}>Review</button>
        <button className={buttonClass} type="button" disabled={Boolean(busy)} onClick={() => void decideAll(false)}>Dismiss</button>
      </div>
    </div>
  );
}
