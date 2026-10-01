"use client";

import { useState } from "react";

export function Mark({ domain, favicon, title }: { domain: string; favicon?: string; title?: string }) {
  const [failed, setFailed] = useState(false);
  const letter = (domain || title || "?").replace(/^www\./, "").charAt(0).toUpperCase() || "?";
  if (favicon && !failed) {
    return (
      <img
        src={favicon}
        alt=""
        className="h-5 w-5 rounded-sm bg-ink object-cover"
        onError={() => setFailed(true)}
      />
    );
  }
  return (
    <span className="grid h-5 w-5 shrink-0 place-items-center rounded-sm bg-lime text-[10px] font-semibold text-ink">
      {letter}
    </span>
  );
}
