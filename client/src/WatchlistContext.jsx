// The logged-in user's watchlist, kept in React context and refreshed by a background loop.
//
// The loop fetches GET /watchlist/ (the current page and sort) and saves it to state:
// - if the watchlist is empty, it stops: no next fetch is scheduled. `refresh()` starts it
//   again (e.g. after stocks are added in the search flyout);
// - otherwise it schedules the next fetch POLL_MS after this one finishes. Using setTimeout
//   after each response (not setInterval) means a slow request never overlaps the next.
// - on an error (already shown as a toast by the API client) the last data stays on screen
//   and it tries again after POLL_MS. A 401 (session expired) logs the user out instead.
//
// `pause()` stops the loop and ignores any reply still in flight, so the table doesn't change
// underneath the search flyout; `resume()` fetches straight away and restarts the loop.

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { UserContext } from './UserContext';
import { watchlist } from './requests';

export const POLL_MS = 5000;
export const PAGE_SIZES = [10, 20, 30];
export const DEFAULT_PAGE_SIZE = 10;

const EMPTY = { items: [], count: 0, loaded: false };
const FIRST_PAGE = { page: 1, pageSize: DEFAULT_PAGE_SIZE, sortBy: null, sortOrder: 'asc' };

export const WatchlistContext = createContext(null);

export function useWatchlist() {
  return useContext(WatchlistContext);
}

export function WatchlistProvider({ children }) {
  const { user, logout } = useContext(UserContext);

  const [data, setData] = useState(EMPTY);            // {items, count, loaded}
  const [query, setQuery] = useState(FIRST_PAGE);     // {page, pageSize, sortBy, sortOrder}
  const [loading, setLoading] = useState(false);      // a GET /watchlist/ is in flight
  const [polling, setPolling] = useState(false);      // a next fetch is scheduled
  const [paused, setPaused] = useState(false);

  const timer = useRef(null);
  const requestId = useRef(0);       // replies to older requests are ignored
  const queryRef = useRef(query);
  queryRef.current = query;
  const pausedRef = useRef(paused);
  pausedRef.current = paused;

  const stop = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = null;
    requestId.current += 1;          // drop any reply still in flight
    setLoading(false);
    setPolling(false);
  }, []);

  const fetchOnce = useCallback(async () => {
    clearTimeout(timer.current);
    setPolling(false);
    const id = ++requestId.current;
    const { page, pageSize, sortBy, sortOrder } = queryRef.current;
    setLoading(true);

    let scheduleNext = false;
    try {
      const response = await watchlist.list({ page, pageSize, sortBy, sortOrder });
      if (id !== requestId.current) return;
      setData({ items: response.results, count: response.count, loaded: true });
      scheduleNext = response.count > 0;   // empty watchlist: stop polling
    } catch (error) {
      if (id !== requestId.current) return;
      if (error.status === 401) {
        logout();                           // session expired
      } else if (error.status === 404 && page > 1) {
        // The page no longer exists (stocks were removed): go back one; the query change
        // fetches again.
        setQuery((q) => ({ ...q, page: Math.max(1, q.page - 1) }));
      } else {
        scheduleNext = true;                // keep the last data; try again later
      }
    } finally {
      if (id === requestId.current) {
        setLoading(false);
        if (scheduleNext && !pausedRef.current) {
          timer.current = setTimeout(fetchOnce, POLL_MS);
          setPolling(true);
        }
      }
    }
  }, [logout]);

  // Start on login and whenever the page or sort changes; stop on logout, pause or unmount.
  useEffect(() => {
    if (!user) {
      stop();
      setData(EMPTY);
      setQuery(FIRST_PAGE);
      return undefined;
    }
    if (paused) {
      stop();
      return undefined;
    }
    fetchOnce();
    return stop;
  }, [user, query, paused, fetchOnce, stop]);

  const setPage = useCallback((page) => setQuery((q) => ({ ...q, page })), []);
  const setPageSize = useCallback((pageSize) => setQuery((q) => ({ ...q, pageSize, page: 1 })), []);

  // Clicking the sorted column flips the order; another column sorts ascending. Back to page 1.
  const sort = useCallback((column) => setQuery((q) => ({
    ...q,
    page: 1,
    sortBy: column,
    sortOrder: q.sortBy === column && q.sortOrder === 'asc' ? 'desc' : 'asc',
  })), []);

  const pause = useCallback(() => setPaused(true), []);
  const resume = useCallback(() => setPaused(false), []);

  const value = useMemo(() => ({
    ...data,
    ...query,
    pageCount: Math.max(1, Math.ceil(data.count / query.pageSize)),
    loading,
    polling,
    paused,
    refresh: fetchOnce,   // fetch now and restart the loop if it had stopped
    setPage,
    setPageSize,  // one of PAGE_SIZES; goes back to page 1
    sort,         // sort(column): 'name' | 'price' | 'ticker'
    pause,
    resume,
  }), [data, query, loading, polling, paused, fetchOnce, setPage, setPageSize, sort, pause, resume]);

  return <WatchlistContext.Provider value={value}>{children}</WatchlistContext.Provider>;
}
