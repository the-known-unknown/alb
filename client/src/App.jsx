import './App.css';
import { LoginForm } from './LoginForm';
import { UserContext } from './UserContext';
import { useState, useCallback, useMemo, useEffect } from 'react';
import { User } from "./User.jsx";
import { Toasts } from './Toasts';
import { WatchlistProvider } from './WatchlistContext';
import { Watchlist } from './Watchlist';
import { LinearLoader } from './LinearLoader';
import { auth } from './requests';


function App() {
  const [user, setUser] = useState(null);
  // True until we've asked the server whether the auth cookie identifies a user.
  const [loading, setLoading] = useState(true);

  // Restore the session on page load. A 401 just means "not logged in".
  useEffect(() => {
    auth.me()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (username, password) => {
    setUser(await auth.login(username, password));
  }, []);

  const logout = useCallback(async () => {
    try {
      await auth.logout();
    } finally {
      setUser(null);
    }
  }, []);

  const value = useMemo(() => ({ user, login, logout }), [user, login, logout]);

  if (loading) return null;

  return (
    <UserContext.Provider value={value}>
      <WatchlistProvider>
      <div className="app">
        <LoginForm />
        <header>
          <h1>Albert stock watch</h1>
          <User />
        </header>
        {user && (
          <main>
            {/* The add-stock flyout comes in the next step. */}
            <Watchlist onAddStock={() => {}} />
          </main>
        )}
        <LinearLoader />
        <Toasts />
      </div>
      </WatchlistProvider>
    </UserContext.Provider>
  );
}

export default App;
