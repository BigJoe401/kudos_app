import React, { useState, useEffect, useCallback } from 'react';
import { kudosApi } from '../services/kudosService';

// Kudos Form Component
function KudosForm({ onKudosSubmitted }) {
  const [employees, setEmployees] = useState([]);
  const [selectedRecipient, setSelectedRecipient] = useState('');
  const [message, setMessage] = useState('');
  const [characterCount, setCharacterCount] = useState(0);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const [showContactSupport, setShowContactSupport] = useState(false);

  // Load employees on mount
  useEffect(() => {
    loadEmployees();
  }, []);

  const loadEmployees = useCallback(async () => {
    try {
      const response = await kudosApi.getActiveEmployees();
      setEmployees(response.data.data || response.data);
      setError('');
      setRetryCount(0);
    } catch (err) {
      if (retryCount < 3) {
        setRetryCount((prev) => prev + 1);
        // Retry after a short delay
        setTimeout(loadEmployees, 1000);
      } else {
        setError('Failed to load employee list. Please contact support.');
        setShowContactSupport(true);
      }
    }
  }, [retryCount]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    // Validation
    if (!selectedRecipient) {
      setError('Please select a colleague to send kudos to.');
      return;
    }

    const trimmedMessage = message.trim();
    if (!trimmedMessage) {
      setError('Please write a message to accompany your kudos.');
      return;
    }

    if (trimmedMessage.length > 280) {
      setError('Message exceeds 280 characters.');
      return;
    }

    setIsLoading(true);

    try {
      await kudosApi.submit(selectedRecipient, trimmedMessage);
      setSuccess('Kudos sent successfully!');
      setSelectedRecipient('');
      setMessage('');
      setCharacterCount(0);
      if (onKudosSubmitted) {
        onKudosSubmitted();
      }
    } catch (err) {
      const errorMsg = err.response?.data?.error || 'Failed to send kudos. Please try again.';
      setError(errorMsg);

      // Handle rate limit with retry-after info
      if (err.response?.status === 429 && err.response?.data?.retry_after_seconds) {
        setError(`Rate limit exceeded. Please wait ${err.response.data.retry_after_seconds} seconds and try again.`);
      }
    } finally {
      setIsLoading(false);
    }
  };

  const handleMessageChange = (e) => {
    const msg = e.target.value;
    setMessage(msg);
    setCharacterCount(msg.length);
  };

  // Filter out self from employees
  const selfId = localStorage.getItem('user_id');
  const availableEmployees = employees.filter(
    (emp) => String(emp.id) !== String(selfId)
  );

  return (
    <div className="kudos-form">
      <h2>Send Kudos</h2>

      {/* Employee selector */}
      <div className="form-group">
        <label htmlFor="recipient">Select Colleague</label>
        <select
          id="recipient"
          value={selectedRecipient}
          onChange={(e) => setSelectedRecipient(e.target.value)}
          disabled={isLoading || showContactSupport}
        >
          <option value="">Choose a colleague...</option>
          {availableEmployees.map((emp) => (
            <option key={emp.id} value={emp.id}>
              {emp.full_name || `${emp.first_name} ${emp.last_name}`}
            </option>
          ))}
        </select>
        {selectedRecipient && (
          <div className="recipient-confirmation">
            Selected: {employees.find((e) => e.id === parseInt(selectedRecipient))?.full_name || 'Unknown'}
          </div>
        )}
      </div>

      {/* Message input */}
      <div className="form-group">
        <label htmlFor="message">Your Message</label>
        <textarea
          id="message"
          value={message}
          onChange={handleMessageChange}
          placeholder="Write a short message to recognize your colleague..."
          maxLength={280}
          disabled={isLoading || showContactSupport}
          rows={4}
        />
        <div className="character-counter">
          <span className={characterCount > 280 ? 'over-limit' : ''}>
            {characterCount}/280
          </span>
        </div>
      </div>

      {/* Error message */}
      {error && <div className="error-message">{error}</div>}

      {/* Success message */}
      {success && <div className="success-message">{success}</div>}

      {/* Contact support message */}
      {showContactSupport && (
        <div className="contact-support">
          <p>Unable to load employee list after 3 attempts.</p>
          <p>Please contact support for assistance.</p>
        </div>
      )}

      {/* Submit button */}
      <button
        type="submit"
        onClick={handleSubmit}
        disabled={
          isLoading ||
          !selectedRecipient ||
          !message.trim() ||
          message.length > 280 ||
          showContactSupport
        }
        className="submit-button"
      >
        {isLoading ? 'Sending...' : 'Send Kudos'}
      </button>
    </div>
  );
}

export default KudosForm;
