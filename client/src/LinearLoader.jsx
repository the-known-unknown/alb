import { useWatchlist } from './WatchlistContext';

// Indeterminate linear loader along the bottom edge of the window (6px, full width), shown
// while a GET /watchlist/ request is in flight. Two bars slide left to right, Material style.
export function LinearLoader() {
  const { loading } = useWatchlist();
  if (!loading) return null;

  return (
    <div className="linear-loader" role="progressbar" aria-label="Loading watchlist">
      <div className="bar bar-1" />
      <div className="bar bar-2" />
    </div>
  );
}
