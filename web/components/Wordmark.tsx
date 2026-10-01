"use client";

export function Wordmark({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 text-paper">
      <svg width={compact ? 18 : 22} height={compact ? 18 : 22} viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="8" fill="#171c19" />
        <circle cx="10" cy="16" r="3" fill="#d6ff4a" />
        <circle cx="22" cy="10" r="3" fill="#f3f0e7" />
        <circle cx="22" cy="22" r="3" fill="#e09a62" />
        <path d="M13 16h6M12.2 14.6 19.2 11.2M12.2 17.4 19.2 20.8" stroke="#f3f0e7" strokeWidth="1.3" />
      </svg>
      <span className={`font-serif tracking-tight ${compact ? "text-lg" : "text-xl"}`}>Poyon</span>
    </span>
  );
}
