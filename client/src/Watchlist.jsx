// The main screen: the user's watchlist as a sortable, paginated table, or an empty state.
// Renders whatever the WatchlistContext holds; the context's polling keeps it fresh.

import { PAGE_SIZES, useWatchlist } from './WatchlistContext';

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
          </tr>
        </thead>
        <tbody>
          {wl.items.map(({ security }) => (
            <tr key={security.id}>
              <td className="col-company">{security.name}</td>
              <td className="col-symbol">{security.ticker}</td>
              <td className="col-price">{formatPrice(security)}</td>
              <td className="col-change"><Change percent={security.percent_change} /></td>
            </tr>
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
