import React from 'react';
import {
  Bot,
  Cpu,
  Database,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  ShieldCheck,
  Ticket,
  Workflow,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export type NavTab = 'chat' | 'tickets' | 'admin_overview' | 'admin_tickets';

interface AppShellProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({ activeTab, onTabChange, children }) => {
  const { user, health, logout } = useAuth();
  const isStaff = user?.role === 'admin' || user?.role === 'agent';

  const navItems: { id: NavTab; label: string; icon: React.ReactNode; visible: boolean }[] = [
    {
      id: 'admin_overview',
      label: 'Operations Overview',
      icon: <LayoutDashboard className="h-4 w-4" />,
      visible: isStaff,
    },
    {
      id: 'admin_tickets',
      label: 'Ticket & Approval Queue',
      icon: <ShieldCheck className="h-4 w-4" />,
      visible: isStaff,
    },
    {
      id: 'chat',
      label: 'AI Support Chat',
      icon: <MessageSquareText className="h-4 w-4" />,
      visible: !isStaff,
    },
    {
      id: 'tickets',
      label: 'My Tickets',
      icon: <Ticket className="h-4 w-4" />,
      visible: !isStaff,
    },
  ];

  return (
    <div className="flex min-h-screen bg-navy-950 text-slate-100">
      {/* Sidebar */}
      <aside className="hidden w-72 shrink-0 flex-col border-r border-slate-800/80 bg-navy-900/95 lg:flex">
        <div className="flex items-center gap-3 border-b border-slate-800/80 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-500/20">
            <Bot className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-sm font-semibold tracking-tight text-white">AgentFlow</span>
              <span className="rounded bg-violet-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-violet-300">
                AI
              </span>
            </div>
            <p className="text-[11px] text-slate-400">Enterprise Support Platform</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-3 py-4">
          <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            {isStaff ? 'Admin Console' : 'Customer Portal'}
          </p>
          {navItems
            .filter((item) => item.visible)
            .map((item) => {
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onTabChange(item.id)}
                  className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                    active
                      ? 'bg-gradient-to-r from-blue-600/20 to-violet-600/15 text-white ring-1 ring-blue-500/35'
                      : 'text-slate-400 hover:bg-navy-800/70 hover:text-slate-200'
                  }`}
                >
                  <span className={active ? 'text-blue-400' : 'text-slate-500'}>{item.icon}</span>
                  <span>{item.label}</span>
                </button>
              );
            })}
        </nav>

        {/* System Architecture & Readiness Footer */}
        <div className="space-y-2.5 border-t border-slate-800/80 p-4 text-[11px]">
          <div className="rounded-lg border border-slate-800 bg-navy-950/70 p-3 space-y-2">
            <div className="flex items-center justify-between text-slate-400">
              <span className="flex items-center gap-1.5">
                <Database className="h-3.5 w-3.5 text-blue-400" />
                Storage
              </span>
              <span className="font-mono text-slate-200">{health?.storage_mode || 'local'}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span className="flex items-center gap-1.5">
                <Cpu className="h-3.5 w-3.5 text-violet-400" />
                AI Engine
              </span>
              <span className="font-mono text-slate-200">{health?.ai_provider || 'heuristic'}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span className="flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5 text-slate-500" />
                UiPath
              </span>
              <span
                className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                  health?.uipath_integration === 'configured'
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-slate-800 text-slate-400'
                }`}
              >
                {health?.uipath_integration === 'configured' ? 'Configured' : 'Unconfigured'}
              </span>
            </div>
          </div>

          <div className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-charcoal-900/60 px-3 py-2.5">
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-white">{user?.full_name}</p>
              <p className="truncate text-[11px] text-slate-400">{user?.email}</p>
            </div>
            <button
              onClick={logout}
              title="Sign out"
              className="rounded-md p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Topbar (mobile nav + status bar) */}
        <header className="flex items-center justify-between border-b border-slate-800/80 bg-navy-900/70 px-4 py-3 backdrop-blur lg:px-8">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-violet-600 lg:hidden">
              <Bot className="h-4 w-4 text-white" />
            </div>
            <div className="flex flex-wrap items-center gap-2 lg:hidden">
              {navItems
                .filter((i) => i.visible)
                .map((item) => (
                  <button
                    key={item.id}
                    onClick={() => onTabChange(item.id)}
                    className={`rounded-md px-2.5 py-1.5 text-xs font-medium ${
                      activeTab === item.id
                        ? 'bg-blue-600/25 text-white ring-1 ring-blue-500/40'
                        : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
            </div>
            <div className="hidden items-center gap-2 lg:flex">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                API Online
              </span>
              <span className="text-xs text-slate-500">|</span>
              <span className="text-xs text-slate-400">
                Role:{' '}
                <span className="font-mono font-medium uppercase text-slate-200">{user?.role}</span>
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {user?.company && (
              <span className="hidden rounded-md border border-slate-800 bg-navy-950 px-2.5 py-1 text-xs text-slate-300 sm:inline-block">
                {user.company}
              </span>
            )}
            <button
              onClick={logout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-navy-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-navy-700 lg:hidden"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-4 lg:p-8">{children}</main>
      </div>
    </div>
  );
};
