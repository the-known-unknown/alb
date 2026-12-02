// The "Add a Stock" flyout: slides in from the right over a dimmed main screen.
//
// - Type 2+ characters to search (GET /securities/?q=), debounced; stale replies are ignored.
// - Results already on the watchlist show a green tick; the others show "+ Add"
//   (POST /watchlist/). Many stocks can be added in one visit. Removing happens from the
//   main table, not here.
// - Closes on the X, Esc, or a click on the mask. While it's open the watchlist's polling is
//   paused (the table doesn't change underneath); closing resumes it, which refreshes the
//   table straight away.

import { useEffect, useRef, useState } from 'react';
import { securities, watchlist } from './requests';

const MIN_QUERY_LENGTH = 2;
const DEBOUNCE_MS = 250;

export function StockSearch({ open, onClose }) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [busyIds, setBusyIds] = useState(new Set());  // rows with an add in flight
  const inputRef = useRef(null);
  const searchId = useRef(0);

  // Fresh panel each time it opens; focus the input.
  useEffect(() => {
    if (!open) return undefined;
    setQuery('');
    setResults([]);
    const id = setTimeout(() => inputRef.current?.focus(), 50);  // after the slide starts
    return () => clearTimeout(id);
  }, [open]);

  // Esc closes.
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  // Search as you type, after a short pause.
  useEffect(() => {
    const q = query.trim();
    const id = ++searchId.current;
    if (q.length < MIN_QUERY_LENGTH) {
      setResults([]);
      setSearching(false);
      return undefined;
    }
    setSearching(true);
    const timer = setTimeout(async () => {
      try {
        const found = await securities.search(q);
        if (id === searchId.current) setResults(found);
      } catch {
        // Already shown as a toast; keep the previous results.
      } finally {
        if (id === searchId.current) setSearching(false);
      }
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [query]);

  const setBusy = (securityId, busy) => setBusyIds((ids) => {
    const next = new Set(ids);
    if (busy) next.add(securityId); else next.delete(securityId);
    return next;
  });

  const add = async (security) => {
    setBusy(security.id, true);
    try {
      await watchlist.add(security.id);
      setResults((rows) => rows.map((row) => (row.id === security.id ? { ...row, on_watchlist: true } : row)));
    } catch {
      // Already shown as a toast; the row stays as it was.
    } finally {
      setBusy(security.id, false);
    }
  };

  const q = query.trim();

  return (
    <div className={`flyout-root ${open ? 'open' : ''}`} aria-hidden={!open}>
      <div className="flyout-mask" onClick={onClose} />
      <aside className="flyout" role="dialog" aria-modal="true" aria-labelledby="stock-search-title">
        <button className="flyout-close" onClick={onClose} aria-label="Close">×</button>
        <h2 id="stock-search-title">Stock Search</h2>
        <p className="flyout-description">Type a ticker or company name to add it</p>

        <div className="search-input">
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="e.g. AAPL or Apple"
            aria-label="Search stocks"
          />
          <SearchIcon />
        </div>

        {q.length >= MIN_QUERY_LENGTH && !searching && results.length === 0 && (
          <p className="search-hint">No stocks match “{q}”.</p>
        )}

        <ul className="search-results">
          {results.map((security) => (
            <li key={security.id}>
              <div className="result-text">
                <div className="result-name"><Highlight text={security.name} query={q} /></div>
                <div className="result-ticker"><Highlight text={security.ticker} query={q} /></div>
              </div>
              <ResultAction security={security} busy={busyIds.has(security.id)}
                            onAdd={() => add(security)} />
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}

function ResultAction({ security, busy, onAdd }) {
  if (security.on_watchlist) {
    return <span className="tick" title="On your watchlist" aria-label="On your watchlist">✓</span>;
  }
  return (
    <button className="result-add" onClick={onAdd} disabled={busy}>
      {busy ? 'Adding…' : '+ Add'}
    </button>
  );
}

// Bold the parts of `text` that match `query` (case-insensitive), like the mockup's "Ap**ple**".
function Highlight({ text, query }) {
  if (!query) return text;
  const lower = text.toLowerCase();
  const needle = query.toLowerCase();
  const parts = [];
  let from = 0;
  let at = lower.indexOf(needle);
  while (at !== -1) {
    if (at > from) parts.push(text.slice(from, at));
    parts.push(<strong key={at}>{text.slice(at, at + needle.length)}</strong>);
    from = at + needle.length;
    at = lower.indexOf(needle, from);
  }
  parts.push(text.slice(from));
  return parts;
}

function SearchIcon() {
  return (
    <svg className="search-icon" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" strokeWidth="2.6" />
      <line x1="15.5" y1="15.5" x2="21" y2="21" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

