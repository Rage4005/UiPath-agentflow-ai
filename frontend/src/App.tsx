import React, { useEffect, useState } from 'react';
import { AuthPage } from './components/auth/AuthPage';
import { AdminDashboard } from './components/admin/AdminDashboard';
import { CustomerPortal } from './components/customer/CustomerPortal';
import { AppShell, type NavTab } from './components/layout/AppShell';
import { AuthProvider, useAuth } from './context/AuthContext';

const AppContent: React.FC = () => {
  const { user, loading } = useAuth();
  const [activeTab, setActiveTab] = useState<NavTab>('chat');

  useEffect(() => {
    if (!user) return;
    if (user.role === 'admin' || user.role === 'agent') {
      setActiveTab('admin_overview');
    } else {
      setActiveTab('chat');
    }
  }, [user]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-navy-950 text-sm text-slate-400">
        Initializing AgentFlow AI workspace...
      </div>
    );
  }

  if (!user) {
    return <AuthPage />;
  }

  const isStaff = user.role === 'admin' || user.role === 'agent';

  return (
    <AppShell activeTab={activeTab} onTabChange={setActiveTab}>
      {isStaff ? (
        <AdminDashboard
          activeTab={activeTab === 'admin_tickets' ? 'admin_tickets' : 'admin_overview'}
          onTabChange={(tab) => setActiveTab(tab)}
        />
      ) : (
        <CustomerPortal
          activeTab={activeTab === 'tickets' ? 'tickets' : 'chat'}
          onTabChange={(tab) => setActiveTab(tab)}
        />
      )}
    </AppShell>
  );
};

export function App() {
  return (
    <AuthProvider>
      <AppContent />
    </AuthProvider>
  );
}

export default App;
