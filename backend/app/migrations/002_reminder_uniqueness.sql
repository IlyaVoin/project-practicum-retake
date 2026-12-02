CREATE UNIQUE INDEX notifications_event_reminder
ON notifications (user_id, event_id)
WHERE kind = 'event_reminder';
