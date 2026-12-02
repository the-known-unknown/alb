// Every call the client makes to the backend API. Built on apiClient.js, which handles the
// auth cookie, JSON, and error toasts.

import { apiRequest } from './apiClient';

export { ApiError } from './apiClient';

export const auth = {
  // Silent: the login form shows "Invalid username or password" itself.
  login: (username, password) =>
    apiRequest('/auth/login/', { method: 'POST', body: { username, password }, silent: true }),
  logout: () => apiRequest('/auth/logout/', { method: 'POST' }),
  // Silent: a 401 on page load just means "not logged in".
  me: () => apiRequest('/auth/me/', { silent: true }),
};

export const securities = {
  // [{id, ticker, name, exchange, currency, symbol, last_price, previous_close,
  //   price_change, percent_change, on_watchlist}], at most 20.
  search: (q) => apiRequest('/securities/', { params: { q } }),
};

export const watchlist = {
  // {count, next, previous, results: [{security: {...}, created_at}]}
  // sortBy: 'name' | 'price' | 'ticker'; sortOrder: 'asc' | 'desc'.
  list: ({ page, pageSize, sortBy, sortOrder } = {}) =>
    apiRequest('/watchlist/', {
      params: { page, page_size: pageSize, sort_by: sortBy, sort_order: sortOrder },
    }),
  add: (securityId) => apiRequest('/watchlist/', { method: 'POST', body: { security_id: securityId } }),
  remove: (securityId) => apiRequest(`/watchlist/${securityId}/`, { method: 'DELETE' }),
};
