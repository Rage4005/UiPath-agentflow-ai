import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api } from '../lib/api';
import { isSupabaseFrontendConfigured, supabaseClient } from '../lib/supabase';
import type { HealthStatus, UserProfile } from '../types';

interface AuthContextValue {
  user: UserProfile | null;
  token: string | null;
  health: HealthStatus | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: { email: string; password: string; full_name: string; company: string }) => Promise<void>;
  logout: () => Promise<void>;
}

const TOKEN_KEY = 'agentflow_access_token';
const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState<UserProfile | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      try {
        const healthResp = await api.health();
        if (active) setHealth(healthResp);
      } catch {
        // Backend may still be booting
      }

      if (token) {
        try {
          const profile = await api.me(token);
          if (active) setUser(profile);
        } catch {
          localStorage.removeItem(TOKEN_KEY);
          if (active) {
            setToken(null);
            setUser(null);
          }
        }
      }
      if (active) setLoading(false);
    };

    bootstrap();
    return () => {
      active = false;
    };
  }, [token]);

  const login = useCallback(async (email: string, password: string) => {
    if (import.meta.env.VITE_AUTH_MODE === 'supabase' && isSupabaseFrontendConfigured && supabaseClient) {
      const { data, error } = await supabaseClient.auth.signInWithPassword({ email, password });
      if (error || !data.session) {
        throw new Error(error?.message || 'Supabase sign-in failed.');
      }
      const accessToken = data.session.access_token;
      localStorage.setItem(TOKEN_KEY, accessToken);
      setToken(accessToken);
      const profile = await api.me(accessToken);
      setUser(profile);
      return;
    }

    const res = await api.login({ email, password });
    localStorage.setItem(TOKEN_KEY, res.access_token);
    setToken(res.access_token);
    setUser(res.user);
  }, []);

  const register = useCallback(
    async (payload: { email: string; password: string; full_name: string; company: string }) => {
      if (import.meta.env.VITE_AUTH_MODE === 'supabase' && isSupabaseFrontendConfigured && supabaseClient) {
        const { data, error } = await supabaseClient.auth.signUp({
          email: payload.email,
          password: payload.password,
          options: {
            data: {
              full_name: payload.full_name,
              company: payload.company,
              role: 'customer',
            },
          },
        });
        if (error) throw new Error(error.message);
        if (data.session) {
          localStorage.setItem(TOKEN_KEY, data.session.access_token);
          setToken(data.session.access_token);
          const profile = await api.me(data.session.access_token);
          setUser(profile);
        }
        return;
      }

      const res = await api.register(payload);
      localStorage.setItem(TOKEN_KEY, res.access_token);
      setToken(res.access_token);
      setUser(res.user);
    },
    []
  );

  const logout = useCallback(async () => {
    if (supabaseClient) {
      await supabaseClient.auth.signOut().catch(() => undefined);
    }
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, token, health, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
