// The logged-in screen: the watchlist table plus the "Add a Stock" flyout.
//
// Opening the flyout pauses the watchlist's polling, so the table doesn't change underneath
// it; closing it resumes polling, which fetches straight away and re-renders the table with
// whatever was added or removed.

import { useCallback, useEffect, useState } from 'react';
import { StockSearch } from './StockSearch';
import { Watchlist } from './Watchlist';
import { useWatchlist } from './WatchlistContext';

export function Home() {
  const { pause, resume } = useWatchlist();
  const [searchOpen, setSearchOpen] = useState(false);

  const openSearch = useCallback(() => {
    pause();
    setSearchOpen(true);
  }, [pause]);

  const closeSearch = useCallback(() => {
    setSearchOpen(false);
    resume();
  }, [resume]);

  // Cmd+K (Mac) / Ctrl+K (elsewhere) opens the flyout.
  useEffect(() => {
    const onKey = (event) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();   // browsers use Ctrl/Cmd+K for their own search bar
        if (!searchOpen) openSearch();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [searchOpen, openSearch]);

  return (
    <main>
      <Watchlist onAddStock={openSearch} />
      <StockSearch open={searchOpen} onClose={closeSearch} />
    </main>
  );
}
