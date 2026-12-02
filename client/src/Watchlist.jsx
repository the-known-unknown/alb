// The main screen: the user's watchlist as a sortable, paginated table, or an empty state.
// Renders whatever the WatchlistContext holds; the context's polling keeps it fresh.
//
// Each row ends with a delete icon. Clicking it slides a "Delete? [✔][✘]" layer over the
// row, with a gradient (darker on the right) dimming the row behind it. ✔ removes the stock
// (DELETE /watchlist/<id>/) and reloads the table; ✘ (or Esc) closes the layer. Polling is
// paused while a layer is open, so rows don't shift under the pointer; closing resumes it
// (which fetches straight away, so a delete shows at once).

import { useEffect, useState } from 'react';
import { watchlist } from './requests';
import { PAGE_SIZES, useWatchlist } from './WatchlistContext';

const LAYER_MS = 200;  // slide in/out; matches .delete-layer in App.css

const IS_MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
export const SHORTCUT_LABEL = IS_MAC ? '⌘+K' : 'Ctrl+K';

const COLUMNS = [
  { key: 'name', label: 'Company', className: 'col-company' },
  { key: 'ticker', label: 'Symbol', className: 'col-symbol' },
  { key: 'price', label: 'Price', className: 'col-price' },
];

export function AddStockButton({ onClick }) {
  return (
    <button className="add-stock" onClick={onClick}>
      + Add a Stock ({SHORTCUT_LABEL})
    </button>
  );
}

export function Watchlist({ onAddStock }) {
  const wl = useWatchlist();
  const [confirmingId, setConfirmingId] = useState(null);  // one row's layer open at a time

  if (!wl.loaded) return null;  // first fetch still in flight (the loader shows it)

  if (wl.count === 0) {
    return (
      <div className="watchlist-empty">
        <div className="icon" aria-hidden="true">📈</div>
        <h2>Your watchlist is empty</h2>
        <AddStockButton onClick={onAddStock} />
      </div>
    );
  }

  return (
    <div className="watchlist">
      <AddStockButton onClick={onAddStock} />
      <table className="watchlist-table">
        <thead>
          <tr>
            {COLUMNS.map((column) => (
              <SortableHeader key={column.key} column={column} sortBy={wl.sortBy}
                              sortOrder={wl.sortOrder} onSort={wl.sort} />
            ))}
            <th className="col-change"><span className="sr-only">Change</span></th>
            <th className="col-actions"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {wl.items.map(({ security }) => (
            <WatchlistRow
              key={security.id}
              security={security}
              confirming={confirmingId === security.id}
              onAskDelete={() => {
                wl.pause();
                setConfirmingId(security.id);
              }}
              onCancel={() => {
                setConfirmingId(null);
                wl.resume();
              }}
              onDeleted={() => {
                setConfirmingId(null);
                wl.resume();   // fetches straight away: reloads the table
              }}
            />
          ))}
        </tbody>
      </table>
      <div className="table-footer">
        <PageSizePicker pageSize={wl.pageSize} onChange={wl.setPageSize} />
        <Paginator page={wl.page} pageCount={wl.pageCount} onPage={wl.setPage} />
      </div>
    </div>
  );
}

function WatchlistRow({ security, confirming, onAskDelete, onCancel, onDeleted }) {
  // The layer stays mounted briefly after closing, so it can slide back out.
  const [layer, setLayer] = useState(confirming ? 'open' : 'closed');  // closed | open | closing
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (confirming) {
      setLayer('open');
      return undefined;
    }
    if (layer !== 'open') return undefined;
    setLayer('closing');
    const id = setTimeout(() => setLayer('closed'), LAYER_MS);
    return () => clearTimeout(id);
  }, [confirming]);  // eslint-disable-line react-hooks/exhaustive-deps

  // Esc closes this row's layer (unless the delete is already on its way).
  useEffect(() => {
    if (!confirming || deleting) return undefined;
    const onKey = (event) => { if (event.key === 'Escape') onCancel(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [confirming, deleting, onCancel]);

  const confirmDelete = async () => {
    setDeleting(true);
    try {
      await watchlist.remove(security.id);
      onDeleted();
    } catch (error) {
      // Already shown as a toast. A 404 means it was already gone: reload to drop the row.
      if (error.status === 404) onDeleted(); else onCancel();
    } finally {
      setDeleting(false);
    }
  };

  return (
    <tr className={`watchlist-row ${layer !== 'closed' ? 'has-layer' : ''}`}>
      <td className="col-company">{security.name}</td>
      <td className="col-symbol">{security.ticker}</td>
      <td className="col-price">{formatPrice(security)}</td>
      <td className="col-change"><Change percent={security.percent_change} /></td>
      <td className="col-actions">
        <button className="row-delete" onClick={onAskDelete} disabled={layer !== 'closed'}
                aria-label={`Remove ${security.ticker} from your watchlist`} title="Remove from watchlist">
          <TrashIcon />
        </button>
        {layer !== 'closed' && (
          <>
            <div className={`row-dim ${layer}`} aria-hidden="true" />
            <div className={`delete-layer ${layer}`} role="group" aria-label={`Remove ${security.ticker}?`}>
              <span>Delete?</span>
              <button className="confirm-yes" onClick={confirmDelete} disabled={deleting || layer !== 'open'}
                      aria-label={`Yes, remove ${security.ticker}`} autoFocus>
                {deleting ? '…' : '✔'}
              </button>
              <button className="confirm-no" onClick={onCancel} disabled={deleting || layer !== 'open'}
                      aria-label="No, keep it">
                ✘
              </button>
            </div>
          </>
        )}
      </td>
    </tr>
  );
}

function TrashIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function SortableHeader({ column, sortBy, sortOrder, onSort }) {
  const active = sortBy === column.key;
  const ariaSort = active ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none';
  return (
    <th className={column.className} aria-sort={ariaSort}>
      <button className={`sort ${active ? 'active' : ''}`} onClick={() => onSort(column.key)}>
        {column.label}
        <span className="sort-arrow" aria-hidden="true">
          {active ? (sortOrder === 'asc' ? '▲' : '▼') : ''}
        </span>
      </button>
    </th>
  );
}

// "-0.36" -> red ▼ 0.36%, "1.20" -> green ▲ 1.20%, "0.00" -> grey 0.00%, null -> grey —.
function Change({ percent }) {
  if (percent === null || percent === undefined) {
    return <span className="change flat" title="No change data yet">—</span>;
  }
  const value = Number(percent);
  const direction = value > 0 ? 'up' : value < 0 ? 'down' : 'flat';
  const arrow = { up: '▲', down: '▼', flat: '' }[direction];
  const label = { up: 'up', down: 'down', flat: 'unchanged' }[direction];
  return (
    <span className={`change ${direction}`} aria-label={`${label} ${Math.abs(value).toFixed(2)} percent`}>
      {arrow && <span className="arrow" aria-hidden="true">{arrow}</span>}
      {Math.abs(value).toFixed(2)}%
    </span>
  );
}

function PageSizePicker({ pageSize, onChange }) {
  return (
    <label className="page-size">
      Show
      <select value={pageSize} onChange={(event) => onChange(Number(event.target.value))}>
        {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
      </select>
      per page
    </label>
  );
}

function Paginator({ page, pageCount, onPage }) {
  return (
    <nav className="paginator" aria-label="Watchlist pages">
      <button onClick={() => onPage(page - 1)} disabled={page <= 1} aria-label="Previous page">‹</button>
      <span>Page {page} / {pageCount}</span>
      <button onClick={() => onPage(page + 1)} disabled={page >= pageCount} aria-label="Next page">›</button>
    </nav>
  );
}

function formatPrice(security) {
  return security.last_price === null ? '—' : `${security.symbol}${security.last_price}`;
}
