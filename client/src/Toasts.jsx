import { useEffect, useState } from 'react';
import { dismiss, subscribe } from './toastStore';

// Error toasts, stacked at the bottom right. Each disappears after a few seconds, or on click.
export function Toasts() {
  const [toasts, setToasts] = useState([]);
  useEffect(() => subscribe(setToasts), []);

  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map((toast) => (
        <div key={toast.id} className="toast" role="alert">
          <span>{toast.message}</span>
          <button aria-label="Dismiss" onClick={() => dismiss(toast.id)}>×</button>
        </div>
      ))}
    </div>
  );
}
