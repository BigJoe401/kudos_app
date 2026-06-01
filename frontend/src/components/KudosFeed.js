import React, { useState, useEffect, useCallback } from 'react';
import { kudosApi } from '../services/kudosService';

// Kudos Feed Component
function KudosFeed({ isAdmin = false, onKudosSubmitted }) {
  const [entries, setEntries] = useState([]);
  const [nextCursor, setNextCursor] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const [hasMore, setHasMore] = useState(false);

  // Load feed
  const loadFeed = useCallback(async (cursor = null) => {
    setIsLoading(true);
    setError('');

    try {
      const endpoint = isAdmin ? kudosApi.getAdminFeed : kudosApi.getFeed;
      const response = await endpoint(50, cursor);

      const data = response.data.data || response.data;
      const newCursor = response.data.next_cursor;

      setEntries((prev) => (cursor ? [...prev, ...data] : data));
      setNextCursor(newCursor);
      setHasMore(!!newCursor);
    } catch (err) {
      setError('Failed to load feed. Please try again.');
      console.error('Feed load error:', err);
    } finally {
      setIsLoading(false);
    }
  }, [isAdmin]);

  // Initial load
  useEffect(() => {
    loadFeed();
  }, [loadFeed]);

  // Poll for new kudos every 5 seconds
  useEffect(() => {
    const interval = setInterval(() => {
      if (!isLoading && !error) {
        loadFeed();
      }
    }, 5000);

    return () => clearInterval(interval);
  }, [isLoading, error, loadFeed]);

  // Handle new kudos submission
  const handleKudosSubmitted = useCallback(() => {
    loadFeed();
    if (onKudosSubmitted) {
      onKudosSubmitted();
    }
  }, [loadFeed, onKudosSubmitted]);

  // Load more
  const handleLoadMore = () => {
    if (nextCursor && !isLoading) {
      loadFeed(nextCursor);
    }
  };

  // Format date for display
  const formatDate = (dateString) => {
    const date = new Date(dateString);
    return date.toLocaleString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: 'numeric',
    });
  };

  // Truncate message if needed
  const truncateMessage = (message, maxLength = 280) => {
    if (message.length <= maxLength) return message;
    return message.substring(0, maxLength) + '...';
  };

  // Get status badge for admin feed
  const getStatusBadge = (status) => {
    const styles = {
      published: { backgroundColor: '#4CAF50', color: 'white' },
      hidden: { backgroundColor: '#f44336', color: 'white' },
      'pending_review': { backgroundColor: '#ff9800', color: 'white' },
    };
    return (
      <span className="status-badge" style={styles[status] || {}}>
        {status}
      </span>
    );
  };

  if (error) {
    return (
      <div className="feed-error">
        <p>{error}</p>
        <button onClick={() => loadFeed()}>Retry</button>
      </div>
    );
  }

  if (entries.length === 0) {
    return (
      <div className="feed-empty">
        <p>No kudos have been shared yet.</p>
        <p>Be the first to recognize a colleague!</p>
      </div>
    );
  }

  return (
    <div className="kudos-feed">
      <h2>Kudos Feed</h2>

      {entries.map((entry) => (
        <div key={entry.id} className="kudos-entry">
          <div className="kudos-header">
            <span className="sender-name">{entry.sender_name}</span>
            <span className="arrow">→</span>
            <span className="recipient-name">{entry.recipient_name}</span>
            {isAdmin && getStatusBadge(entry.status)}
          </div>

          <p className="kudos-message">
            {truncateMessage(entry.message)}
            {entry.message.length > 280 && <span className="truncation-indicator">...</span>}
          </p>

          <div className="kudos-footer">
            <span className="timestamp">{formatDate(entry.created_at)}</span>
          </div>

          {/* Admin actions */}
          {isAdmin && (
            <div className="admin-actions">
              <button
                onClick={() => {
                  const reason = prompt('Enter reason for hiding:');
                  if (reason) {
                    kudosApi.hide(entry.id, reason).then(() => loadFeed());
                  }
                }}
              >
                Hide
              </button>
              <button
                onClick={() => {
                  if (confirm('Are you sure you want to delete this kudos?')) {
                    kudosApi.delete(entry.id).then(() => loadFeed());
                  }
                }}
              >
                Delete
              </button>
            </div>
          )}
        </div>
      ))}

      {hasMore && (
        <button
          onClick={handleLoadMore}
          disabled={isLoading}
          className="load-more-button"
        >
          {isLoading ? 'Loading more...' : 'Load more'}
        </button>
      )}
    </div>
  );
}

export default KudosFeed;
