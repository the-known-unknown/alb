// A tiny store for error toasts, so non-React code (the API client) can show one.
// <Toasts /> subscribes to it and renders them.

const TOAST_SECONDS = 5;

let toasts = [];
let nextId = 1;
const listeners = new Set();

function emit() {
  listeners.forEach((listener) => listener(toasts));
}

export function showError(message) {
  const id = nextId++;
  toasts = [...toasts, { id, message }];
  emit();
  setTimeout(() => dismiss(id), TOAST_SECONDS * 1000);
}

export function dismiss(id) {
  toasts = toasts.filter((toast) => toast.id !== id);
  emit();
}

export function subscribe(listener) {
  listeners.add(listener);
  listener(toasts);
  return () => listeners.delete(listener);
}
