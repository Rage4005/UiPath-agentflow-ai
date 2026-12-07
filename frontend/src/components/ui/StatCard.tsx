import React from 'react';

interface StatCardProps {
  label: string;
  value: number | string;
  sublabel?: string;
  icon: React.ReactNode;
  accent?: 'blue' | 'violet' | 'emerald' | 'amber' | 'rose';
}

const ACCENT_MAP: Record<NonNullable<StatCardProps['accent']>, string> = {
  blue: 'from-blue-500/15 to-transparent border-blue-500/20 text-blue-400',
  violet: 'from-violet-500/15 to-transparent border-violet-500/20 text-violet-400',
  emerald: 'from-emerald-500/15 to-transparent border-emerald-500/20 text-emerald-400',
  amber: 'from-amber-500/15 to-transparent border-amber-500/20 text-amber-400',
  rose: 'from-rose-500/15 to-transparent border-rose-500/20 text-rose-400',
};

export const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  sublabel,
  icon,
  accent = 'blue',
}) => {
  return (
    <div className="relative overflow-hidden rounded-xl border border-slate-800/90 bg-navy-900/90 p-5 shadow-lg shadow-black/20">
      <div className={`pointer-events-none absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${ACCENT_MAP[accent]}`} />
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p>
          <p className="mt-2 font-mono text-3xl font-semibold tracking-tight text-white">{value}</p>
          {sublabel && <p className="mt-1 text-xs text-slate-400">{sublabel}</p>}
        </div>
        <div className={`rounded-lg border bg-navy-950/70 p-2.5 ${ACCENT_MAP[accent]}`}>{icon}</div>
      </div>
    </div>
  );
};
