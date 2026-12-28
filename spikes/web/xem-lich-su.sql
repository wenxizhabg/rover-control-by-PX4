-- Xem 10 lần lái gần nhất và 40 dòng nhật ký mới nhất. Chạy (mật khẩu: rover):
--     mysql -u rover -p -t rover < spikes/web/xem-lich-su.sql

SELECT o.name AS nguoi_lai, v.name AS xe, s.started_at AS bat_dau,
       TIMEDIFF(s.ended_at, s.started_at) AS thoi_gian, s.end_reason AS ket_thuc
FROM sessions s JOIN operators o ON o.id = s.operator_id JOIN vehicles v ON v.id = s.vehicle_id
ORDER BY s.started_at DESC LIMIT 10;

SELECT * FROM (
    SELECT e.id, e.at AS luc, v.name AS xe, COALESCE(o.name, '(chưa ai lái)') AS nguoi_lai, e.text AS viec
    FROM events e JOIN vehicles v ON v.id = e.vehicle_id
    LEFT JOIN sessions s ON s.id = e.session_id LEFT JOIN operators o ON o.id = s.operator_id
    ORDER BY e.id DESC LIMIT 40
) AS moi_nhat ORDER BY id;
