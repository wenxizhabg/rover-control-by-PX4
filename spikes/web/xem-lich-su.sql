SELECT s.id, o.name AS nguoi_lai, v.name AS xe, s.started_at, s.ended_at, e.at, e.text
FROM sessions s
JOIN operators o ON o.id = s.operator_id
JOIN vehicles v ON v.id = s.vehicle_id
LEFT JOIN events e ON e.session_id = s.id
ORDER BY s.started_at DESC, s.id, e.at, e.id;
