// TEMPORARY (step 2 of the UI work): shows the watchlist state so polling can be checked
// before the real table exists. Replaced by the table in a later step.

import { useEffect, useState } from 'react';
import { useWatchlist } from './WatchlistContext';

export function WatchlistDebug() {
  const wl = useWatchlist();
  const [updatedAt, setUpdatedAt] = useState(null);
  const [, tick] = useState(0);

  useEffect(() => { if (wl.loaded) setUpdatedAt(Date.now()); }, [wl.items, wl.loaded]);
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, []);

  const status = wl.paused ? 'paused' : wl.loading ? 'fetching…' : wl.polling ? 'next fetch scheduled' : 'stopped';

  return (
    <div className="watchlist-debug">
      <p>
        <strong>Polling:</strong> {status}
        {updatedAt && <> · last update {Math.round((Date.now() - updatedAt) / 1000)}s ago</>}
        {' '}· {wl.count} stocks · page {wl.page}/{wl.pageCount}
        {' '}· sort {wl.sortBy || 'added'} {wl.sortOrder}
      </p>
      <p className="buttons">
        <button onClick={() => wl.sort('ticker')}>sort ticker</button>
        <button onClick={() => wl.sort('name')}>sort name</button>
        <button onClick={() => wl.sort('price')}>sort price</button>
        <button onClick={() => wl.setPage(wl.page - 1)} disabled={wl.page <= 1}>prev page</button>
        <button onClick={() => wl.setPage(wl.page + 1)} disabled={wl.page >= wl.pageCount}>next page</button>
        <button onClick={wl.paused ? wl.resume : wl.pause}>{wl.paused ? 'resume' : 'pause'}</button>
        <button onClick={wl.refresh}>refresh now</button>
      </p>
      <table>
        <tbody>
          {wl.items.map(({ security }) => (
            <tr key={security.id}>
              <td>{security.ticker}</td>
              <td>{security.name}</td>
              <td>{security.symbol}{security.last_price ?? '—'}</td>
              <td>{security.percent_change ?? '—'}%</td>
            </tr>
          ))}
        </tbody>
      </table>
      {wl.loaded && wl.count === 0 && <p>Watchlist is empty (polling stopped).</p>}
    </div>
  );
}
