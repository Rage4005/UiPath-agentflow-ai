import React from 'react';

interface StatCardProps {
  label: string;
  value: number | string;
  sublabel?: string;
  hint?: string;
  icon: React.ReactNode;
  accent?: 'blue' | 'violet' | 'emerald' | 'amber' | 'rose';
  highlight?: boolean;
  onClick?: () => void;
}

const ACCENT_MAP: Record<NonNullable<StatCardProps['accent']>, string> = {
  blue: 'from-blue-500/20 to-transparent border-blue-500/25 text-blue-400',
  violet: 'from-violet-500/20 to-transparent border-violet-500/25 text-violet-400',
  emerald: 'from-emerald-500/20 to-transparent border-emerald-500/25 text-emerald-400',
  amber: 'from-amber-500/20 to-transparent border-amber-500/25 text-amber-400',
  rose: 'from-rose-500/20 to-transparent border-rose-500/25 text-rose-400',
};

const HOVER_RING_MAP: Record<NonNullable<StatCardProps['accent']>, string> = {
  blue: 'hover:border-blue-500/45 focus-visible:ring-blue-500/50',
  violet: 'hover:border-violet-500/45 focus-visible:ring-violet-500/50',
  emerald: 'hover:border-emerald-500/45 focus-visible:ring-emerald-500/50',
  amber: 'hover:border-amber-500/45 focus-visible:ring-amber-500/50',
  rose: 'hover:border-rose-500/45 focus-visible:ring-rose-500/50',
};

export const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  sublabel,
  hint,
  icon,
  accent = 'blue',
  highlight = false,
  onClick,
}) => {
  const baseClass =
    'group relative w-full overflow-hidden rounded-xl border border-slate-800/90 bg-navy-900/90 p-5 text-left shadow-lg shadow-black/20 transition';
  const interactiveClass = onClick
    ? `cursor-pointer hover:-translate-y-0.5 hover:bg-navy-850/95 focus:outline-none focus-visible:ring-2 ${HOVER_RING_MAP[accent]}`
    : '';
  const highlightClass = highlight ? 'ring-1 ring-violet-500/35' : '';

  const content = (
    <>
      <div className={`pointer-events-none absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${ACCENT_MAP[accent]}`} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p>
            {highlight && (
              <span className="inline-flex h-2 w-2 rounded-full bg-violet-400 animate-pulse" />
            )}
          </div>
          <p className="mt-2 font-mono text-3xl font-semibold tabular-nums tracking-tight text-white">
            {value}
          </p>
          {sublabel && <p className="mt-1 text-xs text-slate-400">{sublabel}</p>}
          {hint && (
            <p className="mt-2 text-[11px] font-medium text-blue-300/80 opacity-85 transition group-hover:text-blue-300">
              {hint}
            </p>
          )}
        </div>
        <div className={`shrink-0 rounded-lg border bg-navy-950/75 p-2.5 ${ACCENT_MAP[accent]}`}>
          {icon}
        </div>
      </div>
    </>
  );

  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={`${baseClass} ${interactiveClass} ${highlightClass}`}>
        {content}
      </button>
    );
  }

  return <div className={`${baseClass} ${highlightClass}`}>{content}</div>;
};
