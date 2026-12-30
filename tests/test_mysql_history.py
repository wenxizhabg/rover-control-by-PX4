"""US-09/T1 – mã phiên độc lập và hàng đợi ghi có giới hạn."""

from unittest.mock import Mock

from rover .drivers .mysql_history import HistoryWriter, VehicleHistory


def test_same_name_separate_sessions ():
    writer = Mock ()
    first = VehicleHistory (writer, "Xe 1", "ackermann")
    second = VehicleHistory (writer, "Xe 2", "ackermann")
    first .session_started ("An")
    second .session_started ("An")
    first .track (1, 2, 90, None)
    first .session_ended ("Rời xe")
    first .track (2, 3, 90, None)
    starts = [call .args [2] for call in writer .put .call_args_list [:2]]
    assert starts [0] != starts [1]
    assert writer .put .call_count == 4
    assert writer .put .call_args .args [2] == starts [0]


def test_full_queue_does_not_wait (monkeypatch):
    monkeypatch .setattr ("threading.Thread.start", lambda self: None)
    writer = HistoryWriter ({}, max_waiting = 1)
    writer .put ("start", ("Xe 1", "ackermann"), "a", "An")
    writer .put ("event", ("Xe 1", "ackermann"), "a", "Phanh")
    assert writer .dropped == 1


def test_retries_batch_after_connection_loss (monkeypatch):
    import threading
    import pymysql

    failed = Mock ()
    failed .commit .side_effect = pymysql .OperationalError (2013, "Ngắt kết nối thử")
    recovered = Mock ()
    written = threading .Event ()
    recovered .commit .side_effect = written .set
    monkeypatch .setattr (pymysql, "connect", Mock (side_effect = [failed, recovered]))
    write = Mock ()
    monkeypatch .setattr (HistoryWriter, "_write", write)
    writer = HistoryWriter ({}, retry_s = 0.01)
    try:
        writer .put ("start", ("Xe 1", "ackermann"), "a", "An")
        assert written .wait (2)
        assert write .call_count == 2
        assert write .call_args_list [0] == write .call_args_list [1]
    finally:
        writer .close ()
