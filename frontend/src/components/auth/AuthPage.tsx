import React, { useState } from 'react';
import { ArrowRight, Bot, Lock, Mail, ShieldCheck, Sparkles, User, Building2 } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export const AuthPage: React.FC = () => {
  const { login, register, health } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [company, setCompany] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const isLocalAuth = (health?.auth_mode || import.meta.env.VITE_AUTH_MODE || 'local') === 'local';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login(email, password);
      } else {
        await register({ email, password, full_name: fullName, company });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = (demoEmail: string, demoPassword: string) => {
    setMode('login');
    setEmail(demoEmail);
    setPassword(demoPassword);
    setError(null);
  };

  return (
    <div className="grid min-h-screen bg-navy-950 lg:grid-cols-12">
      {/* Left Enterprise Showcase */}
      <div className="relative hidden flex-col justify-between overflow-hidden border-r border-slate-800/80 bg-gradient-to-br from-navy-900 via-navy-950 to-charcoal-950 p-12 lg:col-span-7 lg:flex">
        <div className="pointer-events-none absolute -left-24 -top-24 h-96 w-96 rounded-full bg-blue-600/15 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 right-0 h-96 w-96 rounded-full bg-violet-600/15 blur-3xl" />

        <div className="relative z-10 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-500/25">
            <Bot className="h-5 w-5 text-white" />
          </div>
          <div>
            <span className="text-lg font-semibold tracking-tight text-white">AgentFlow AI</span>
            <span className="ml-2 rounded border border-violet-500/30 bg-violet-500/15 px-2 py-0.5 font-mono text-[11px] text-violet-300">
              v0.1
            </span>
          </div>
        </div>

        <div className="relative z-10 max-w-xl space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/30 bg-blue-500/10 px-3 py-1 text-xs font-medium text-blue-300">
            <Sparkles className="h-3.5 w-3.5" />
            AI Triage + Human-in-the-Loop Governance
          </div>
          <h1 className="text-4xl font-semibold leading-tight tracking-tight text-white">
            Enterprise customer support automation with built-in approval guardrails.
          </h1>
          <p className="text-base leading-relaxed text-slate-400">
            Classify incoming requests across order tracking, refunds, product guidance, and technical
            incidents. Sensitive actions are automatically held for human review before dispatch.
          </p>

          <div className="grid grid-cols-2 gap-4 pt-2">
            <div className="rounded-xl border border-slate-800/90 bg-navy-900/70 p-4">
              <ShieldCheck className="h-5 w-5 text-violet-400" />
              <p className="mt-2.5 text-sm font-medium text-white">Policy Guardrails</p>
              <p className="mt-1 text-xs text-slate-400">
                Refunds, disputes, and security escalations route automatically to admin approval.
              </p>
            </div>
            <div className="rounded-xl border border-slate-800/90 bg-navy-900/70 p-4">
              <Bot className="h-5 w-5 text-blue-400" />
              <p className="mt-2.5 text-sm font-medium text-white">Provider-Agnostic AI</p>
              <p className="mt-1 text-xs text-slate-400">
                Decoupled AI engine ready for heuristic triage or any OpenAI-compatible model.
              </p>
            </div>
          </div>
        </div>

        <div className="relative z-10 flex items-center justify-between border-t border-slate-800/80 pt-6 text-xs text-slate-500">
          <span>Auth mode: {health?.auth_mode || 'local'}</span>
          <span>Storage: {health?.storage_mode || 'local'}</span>
          <span>UiPath Orchestrator: Ready for Phase 2</span>
        </div>
      </div>

      {/* Right Auth Form */}
      <div className="flex items-center justify-center p-6 sm:p-10 lg:col-span-5">
        <div className="w-full max-w-md space-y-6">
          <div className="flex items-center gap-3 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-violet-600">
              <Bot className="h-5 w-5 text-white" />
            </div>
            <span className="text-lg font-semibold text-white">AgentFlow AI</span>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-navy-900/90 p-7 shadow-2xl shadow-black/40">
            <div className="mb-6 flex rounded-lg border border-slate-800 bg-navy-950 p-1">
              <button
                type="button"
                onClick={() => {
                  setMode('login');
                  setError(null);
                }}
                className={`flex-1 rounded-md py-2 text-xs font-semibold transition ${
                  mode === 'login' ? 'bg-blue-600 text-white shadow' : 'text-slate-400 hover:text-white'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode('register');
                  setError(null);
                }}
                className={`flex-1 rounded-md py-2 text-xs font-semibold transition ${
                  mode === 'register' ? 'bg-blue-600 text-white shadow' : 'text-slate-400 hover:text-white'
                }`}
              >
                Create Account
              </button>
            </div>

            <h2 className="text-xl font-semibold text-white">
              {mode === 'login' ? 'Welcome back' : 'Create customer account'}
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              {mode === 'login'
                ? 'Sign in to access your support portal or operations dashboard.'
                : 'Register for instant AI-assisted ticket tracking and support.'}
            </p>

            {error && (
              <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="mt-5 space-y-4">
              {mode === 'register' && (
                <>
                  <div>
                    <label className="mb-1.5 block text-xs font-medium text-slate-300">Full name</label>
                    <div className="relative">
                      <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                      <input
                        type="text"
                        required
                        minLength={2}
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Alex Rivera"
                        className="w-full rounded-lg border border-slate-700/80 bg-navy-950 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="mb-1.5 block text-xs font-medium text-slate-300">Company</label>
                    <div className="relative">
                      <Building2 className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                      <input
                        type="text"
                        value={company}
                        onChange={(e) => setCompany(e.target.value)}
                        placeholder="Acme Enterprise"
                        className="w-full rounded-lg border border-slate-700/80 bg-navy-950 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                      />
                    </div>
                  </div>
                </>
              )}

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Work email</label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                    className="w-full rounded-lg border border-slate-700/80 bg-navy-950 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Password</label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                  <input
                    type="password"
                    required
                    minLength={mode === 'register' ? 8 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === 'register' ? 'Minimum 8 characters' : 'Enter your password'}
                    className="w-full rounded-lg border border-slate-700/80 bg-navy-950 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 py-2.5 text-sm font-semibold text-white shadow-lg shadow-blue-600/20 transition hover:from-blue-500 hover:to-violet-500 disabled:opacity-60"
              >
                {submitting
                  ? 'Authenticating...'
                  : mode === 'login'
                    ? 'Sign In to Workspace'
                    : 'Create Customer Account'}
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>

            {isLocalAuth && (
              <div className="mt-6 rounded-xl border border-slate-800 bg-navy-950/80 p-3.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Local Dev Demo Accounts
                </p>
                <div className="mt-2.5 grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => fillDemo('customer@acme.example', 'CustomerPass123!')}
                    className="rounded-lg border border-slate-800 bg-navy-900 px-2.5 py-2 text-left transition hover:border-blue-500/40"
                  >
                    <p className="text-xs font-medium text-blue-300">Customer Portal</p>
                    <p className="truncate font-mono text-[10px] text-slate-400">customer@acme.example</p>
                  </button>
                  <button
                    type="button"
                    onClick={() => fillDemo('admin@agentflow.local', 'AdminPass123!')}
                    className="rounded-lg border border-slate-800 bg-navy-900 px-2.5 py-2 text-left transition hover:border-violet-500/40"
                  >
                    <p className="text-xs font-medium text-violet-300">Admin Console</p>
                    <p className="truncate font-mono text-[10px] text-slate-400">admin@agentflow.local</p>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
