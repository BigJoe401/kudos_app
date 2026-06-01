# Requirements Document

## Introduction

The Kudos Feed is an internal web application feature that allows employees to recognize and celebrate their colleagues' contributions. Users can select a colleague, write a short appreciation message, and submit it as a "kudos." All submitted kudos are displayed on a public dashboard feed visible to everyone in the organization, fostering a culture of recognition and positive reinforcement.

## Glossary

- **Kudos**: A public recognition message sent from one employee to another, consisting of a recipient and a short message.
- **Sender**: The authenticated user who submits a kudos.
- **Recipient**: The colleague selected to receive a kudos.
- **Feed**: The chronologically ordered, publicly visible list of kudos displayed on the dashboard.
- **Colleague_List**: The system-provided list of selectable employees available as kudos recipients.
- **Kudos_Form**: The UI component through which a sender selects a recipient and writes a message.
- **Dashboard**: The main page of the internal web application where the Feed is displayed.
- **Kudos_Service**: The backend service responsible for creating, storing, and retrieving kudos.
- **Admin**: An authenticated user with elevated privileges who can moderate kudos content and review abuse alerts.
- **Kudos_Status**: The moderation state of a kudos entry; valid values are "published", "hidden", "pending review", and "deleted".
- **Report**: A user-submitted flag indicating that a kudos entry may contain inappropriate content.
- **Prohibited_Terms**: A configurable list of terms and patterns maintained by admins that are blocked from appearing in kudos messages.
- **Proxy_Relationship**: An admin-configured association between two employee accounts indicating that one account may be used to send kudos on behalf of the other, which is disallowed.

---

## Requirements

### Requirement 1: Select a Colleague as Recipient

**User Story:** As an employee, I want to select a colleague from a list, so that I can direct my recognition to the right person.

#### Acceptance Criteria

1. WHEN a user opens the Kudos_Form, THE Kudos_Form SHALL display the Colleague_List populated with all active employees (employees who are not terminated or deactivated) within 5 seconds.
2. WHEN a user selects a colleague from the Colleague_List, THE Kudos_Form SHALL record that colleague as the intended recipient and display the selected colleague's name as the confirmed recipient.
3. IF the Colleague_List fails to load within 5 seconds, THEN THE Kudos_Form SHALL display an error message and provide a retry option, allowing a maximum of 3 retry attempts; after 3 failed attempts, THE Kudos_Form SHALL display a message instructing the user to contact support.
4. THE Colleague_List SHALL exclude the currently authenticated user so that a sender cannot send kudos to themselves.

---

### Requirement 2: Write a Kudos Message

**User Story:** As an employee, I want to write a short message to accompany my kudos, so that I can express specific appreciation.

#### Acceptance Criteria

1. WHEN a user opens the Kudos_Form, THE Kudos_Form SHALL display a text input field for the kudos message.
2. THE Kudos_Form SHALL enforce a maximum message length of 280 characters.
3. WHILE a user is typing a message, THE Kudos_Form SHALL update and display the remaining character count within 100ms of each keystroke or input event.
4. IF a user attempts to submit a kudos with an empty message, THEN THE Kudos_Service SHALL reject the submission and THE Kudos_Form SHALL display a validation error indicating the message is required, while preserving any typed content.
5. IF a user attempts to submit a kudos with a message exceeding 280 characters, THEN THE Kudos_Service SHALL reject the submission and THE Kudos_Form SHALL display a validation error indicating the 280-character limit has been exceeded, while preserving the typed content.

---

### Requirement 3: Submit Kudos

**User Story:** As an employee, I want to submit my kudos, so that my recognition is recorded and shared with the team.

#### Acceptance Criteria

1. WHEN a user submits a valid kudos (with a selected recipient and a non-empty message between 1 and 280 characters), THE Kudos_Service SHALL persist the kudos with the sender identity, recipient identity, message, and timestamp.
2. WHEN a kudos is successfully submitted, THE Kudos_Form SHALL display a confirmation message to the sender.
3. WHEN a kudos is successfully submitted, THE Kudos_Form SHALL reset to its initial empty state.
4. IF a user attempts to submit a kudos without selecting a recipient, THEN THE Kudos_Form SHALL display a validation error indicating a recipient is required and prevent submission.
5. IF a user attempts to submit a kudos with an empty message, THEN THE Kudos_Form SHALL display a validation error indicating the message is required and prevent submission.
6. IF the Kudos_Service fails to persist a submitted kudos, THEN THE Kudos_Form SHALL display an error message, suppress any confirmation message, retain the entered recipient and message, and allow the user to retry.
7. WHILE a kudos submission is in progress, THE Kudos_Form SHALL disable the submit button to prevent duplicate submissions.
8. IF the Kudos_Service does not respond within 30 seconds of submission, THEN THE Kudos_Form SHALL re-enable the submit button, display a timeout error message, and retain the entered recipient and message.

---

### Requirement 4: View the Public Kudos Feed

**User Story:** As an employee, I want to view a public feed of kudos on the dashboard, so that I can celebrate my colleagues' recognition.

#### Acceptance Criteria

1. WHEN a user visits the Dashboard, THE Dashboard SHALL display the Feed showing all submitted kudos.
2. THE Feed SHALL display kudos in reverse chronological order, with the most recently submitted kudos appearing first.
3. THE Feed SHALL display the following information for each kudos entry: sender name, recipient name, message (truncated with an indicator if exceeding 280 characters), and submission timestamp.
4. WHEN new kudos are submitted by any user, THE Feed SHALL reflect the new kudos within 5 seconds without requiring a full page reload.
5. IF no kudos have been submitted, THE Feed SHALL display the feed container with an empty state message inside it indicating that no kudos have been shared yet.
6. IF the Kudos_Service fails to load the Feed, THEN THE Dashboard SHALL display an error message and provide a retry option that re-triggers the feed load.
7. THE Feed SHALL initially display the 50 most recent kudos entries, with a load-more option to retrieve additional entries beyond the initial 50.

---

### Requirement 5: Authentication and Authorization

**User Story:** As a system administrator, I want kudos submission to require authentication, so that all kudos are attributed to verified employees.

#### Acceptance Criteria

1. WHEN an unauthenticated user attempts to submit a kudos, THE Kudos_Service SHALL reject the request with an HTTP 401 authorization error response.
2. THE Kudos_Service SHALL associate every submitted kudos with the authenticated sender's unique employee identifier.
3. WHEN an unauthenticated user attempts to access the Feed, THE Dashboard SHALL block access and redirect the user to the login page.
4. WHEN an unauthenticated user attempts to access the Feed, THE Dashboard SHALL not display any feed content to the unauthenticated user.

---

### Requirement 6: Content Moderation

**User Story:** As a system administrator, I want to moderate kudos content, so that I can maintain a respectful and appropriate recognition environment.

#### Acceptance Criteria

1. WHEN an admin user flags a kudos as inappropriate, THE Kudos_Service SHALL update the kudos status to "hidden" within 2 seconds and return an HTTP 200 response confirming the action.
2. WHEN an admin user deletes a kudos, THE Kudos_Service SHALL permanently remove the kudos record and return an HTTP 200 response confirming the deletion.
3. WHILE a kudos has a status of "hidden", "pending review", or "deleted", THE Feed SHALL not include that kudos in the list of entries displayed to non-admin users.
4. WHEN an admin user views the Feed, THE Feed SHALL display all kudos entries regardless of status, with each entry labeled with its current status ("published", "hidden", or "pending review") so that moderated entries are visually distinguishable from published entries.
5. WHEN an authenticated user submits a report on a kudos entry, THE Kudos_Service SHALL record the report with the reporter's employee identifier, the targeted kudos identifier, and a timestamp, and SHALL return an HTTP 201 response confirming the report was received.
6. IF an unauthenticated user attempts to report a kudos, THEN THE Kudos_Service SHALL reject the request with an HTTP 401 response.
7. IF an authenticated user attempts to report the same kudos more than once, THEN THE Kudos_Service SHALL reject the duplicate report with an HTTP 409 response; the HTTP 409 response body SHALL indicate that the user has already reported that kudos.
8. WHEN a kudos accumulates 5 or more distinct user reports, THE Kudos_Service SHALL automatically update the kudos status to "pending review" and deliver an in-application notification to all admin users within 60 seconds; the notification SHALL include the kudos identifier and the current report count.
9. IF an admin user attempts to flag a kudos that already has a status of "hidden" or "deleted", THEN THE Kudos_Service SHALL reject the request with an HTTP 409 response indicating the kudos has already been moderated.

---

### Requirement 7: Abuse Prevention

**User Story:** As a system administrator, I want the kudos system to prevent abusive submission patterns, so that the feed remains authentic and the system is not exploited.

#### Acceptance Criteria

1. WHEN an authenticated user submits a kudos, THE Kudos_Service SHALL enforce a rate limit of no more than 10 kudos submissions per user within any rolling 60-minute window.
2. IF an authenticated user attempts to submit a kudos that would exceed the rate limit of 10 submissions within the current 60-minute window, THEN THE Kudos_Service SHALL reject the submission with an HTTP 429 response; the response SHALL include the number of seconds remaining until the next submission is permitted.
3. WHEN THE Kudos_Service rejects a submission due to rate limiting, THE Kudos_Form SHALL display an informational message stating the user has reached the submission limit and showing the remaining wait time in seconds.
4. WHEN an authenticated user submits a kudos, THE Kudos_Service SHALL check whether an identical kudos (same sender identifier, same recipient identifier, and same message text after whitespace normalization) was submitted by the same sender within the preceding 5 minutes.
5. IF a submitted kudos is identified as a duplicate under the criteria in criterion 7.4, THEN THE Kudos_Service SHALL reject the submission with an HTTP 409 response.
6. WHEN THE Kudos_Service rejects a submission as a duplicate, THE Kudos_Form SHALL display a message indicating the kudos appears to be a duplicate of a recent submission.
7. WHEN a kudos message is submitted, THE Kudos_Service SHALL evaluate the message text against a configurable list of prohibited terms and patterns before persisting the record.
8. IF a submitted kudos message contains one or more prohibited terms or matches a prohibited pattern, THEN THE Kudos_Service SHALL reject the submission with an HTTP 422 response.
9. WHEN THE Kudos_Service rejects a submission due to inappropriate language, THE Kudos_Form SHALL display a validation error indicating the message contains inappropriate language, while preserving the typed content so the user may revise it.
10. THE Kudos_Service SHALL detect coordinated submission patterns defined as a single sender submitting kudos to 5 or more distinct recipients within any rolling 10-minute window.
11. IF THE Kudos_Service detects a coordinated submission pattern as defined in criterion 7.10, THEN THE Kudos_Service SHALL reject the triggering submission with an HTTP 429 response.
12. WHEN THE Kudos_Service detects a coordinated submission pattern, THE Kudos_Service SHALL suspend that sender's submission privileges for 60 minutes and create a persisted admin-reviewable record containing the sender identifier, the detection timestamp, and the list of recipient identifiers involved.
13. IF an authenticated user attempts to submit a kudos where the recipient identifier matches a user account that is a known proxy for the sender (as determined by admin-configured proxy relationships), THEN THE Kudos_Service SHALL reject the submission with an HTTP 403 response.
14. WHEN THE Kudos_Service rejects a submission due to a proxy relationship, THE Kudos_Form SHALL display a message indicating the submission is not permitted.
