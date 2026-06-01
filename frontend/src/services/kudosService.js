import api from './api';

export const kudosApi = {
  // Submit a new kudos
  submit: (recipientId, message) => api.post('/kudos', { recipient_id: recipientId, message }),

  // Get public feed
  getFeed: (limit = 50, beforeId = null) => {
    const params = new URLSearchParams({ limit: limit.toString() });
    if (beforeId) params.append('before_id', beforeId.toString());
    return api.get(`/kudos/feed?${params.toString()}`);
  },

  // Get admin feed
  getAdminFeed: (limit = 50, beforeId = null, statusFilter = null) => {
    const params = new URLSearchParams({ limit: limit.toString() });
    if (beforeId) params.append('before_id', beforeId.toString());
    if (statusFilter) params.append('status', statusFilter);
    return api.get(`/kudos/feed/admin?${params.toString()}`);
  },

  // Get active employees (for recipient selector)
  getActiveEmployees: () => api.get('/employees/active'),

  // Report a kudos
  report: (kudosId) => api.post(`/kudos/${kudosId}/report`),

  // Hide a kudos (admin)
  hide: (kudosId, reason) => api.patch(`/kudos/${kudosId}/moderate`, { reason }),

  // Delete a kudos (admin)
  delete: (kudosId) => api.delete(`/kudos/${kudosId}`),
};
