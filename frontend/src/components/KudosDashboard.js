import React, { useState, useEffect } from 'react';
import KudosForm from './KudosForm';
import KudosFeed from './KudosFeed';

// Main Dashboard Component
function KudosDashboard() {
  const [isAdmin, setIsAdmin] = useState(false);
  const [user, setUser] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  // Check auth and user role on mount
  useEffect(() => {
    const checkAuth = async () => {
      const token = localStorage.getItem('access_token');
      const userId = localStorage.getItem('user_id');
      const userRole = localStorage.getItem('user_role');

      if (token && userId) {
        setUser({ id: userId, role: userRole || 'employee' });
        setIsAdmin(userRole === 'admin');
      } else {
        // Redirect to login if not authenticated
        window.location.href = '/login';
      }
      setIsLoading(false);
    };

    checkAuth();
  }, []);

  if (isLoading) {
    return (
      <div className="dashboard-loading">
        <p>Loading Kudos Dashboard...</p>
      </div>
    );
  }

  return (
    <div className="kudos-dashboard">
      <header className="dashboard-header">
        <h1>Kudos Feed</h1>
        <div className="user-info">
          <span className="user-name">{user?.full_name || 'User'}</span>
          <button
            onClick={() => {
              localStorage.removeItem('access_token');
              localStorage.removeItem('user_id');
              localStorage.removeItem('user_role');
              window.location.href = '/login';
            }}
            className="logout-button"
          >
            Logout
          </button>
        </div>
      </header>

      <main className="dashboard-main">
        <section className="kudos-form-section">
          <KudosForm onKudosSubmitted={() => {}} />
        </section>

        <section className="kudos-feed-section">
          <KudosFeed isAdmin={isAdmin} />
        </section>
      </main>
    </div>
  );
}

export default KudosDashboard;
