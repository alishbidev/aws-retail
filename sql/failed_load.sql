-- A return for a sale line that does not exist. Used only in the failed-load drill.
INSERT INTO return_events (return_id, sale_line_id, returned_on, quantity, status)
VALUES (100, 9999, '2026-03-30', 1, 'accepted');
