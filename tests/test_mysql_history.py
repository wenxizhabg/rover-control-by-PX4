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


def test_session_track_and_map_legacy (monkeypatch):
    import pymysql
    from rover .drivers .mysql_history import HistoryReader

    cursor = Mock ()
    row = {"id": "a"}
    cursor .fetchone .side_effect = [
        row, {"world": "yard", "west": -34, "south": -34, "east": 34, "north": 34,
              "origin_east": 0, "origin_north": 4, "jpeg": b"jpeg"}, {"id": "old"},
    ]
    cursor .fetchall .side_effect = [[], [{"x": 1, "y": 2, "speed": None}], [], []]

    def execute (sql, args):
        if "session_maps" in sql and args == ("old",):
            raise pymysql .ProgrammingError (1146, "Thiếu bảng")

    cursor .execute .side_effect = execute
    db = Mock ()
    from unittest.mock import MagicMock
    connect = MagicMock ()
    connect .return_value .__enter__ .return_value = db
    db .cursor .return_value = MagicMock ()
    db .cursor .return_value .__enter__ .return_value = cursor
    monkeypatch .setattr (pymysql, "connect", connect)
    reader = HistoryReader ({})
    assert reader ._read ("a") ["samples"] == [{"x": 1, "y": 2, "speed": None}]
    assert row ["map"] ["origin_north"] == 4
    assert row ["map"] ["image"] == "data:image/jpeg;base64,anBlZw=="
    old = reader ._read ("old")
    assert old ["map"] is None and old ["samples"] == []
    assert any ("ORDER BY at, id" in call .args [0] and call .args [1] == ("a",)
                for call in cursor .execute .call_args_list if "track_points" in call .args [0])


def test_writer_creates_configured_database_and_tables (monkeypatch):
    from unittest.mock import MagicMock
    import pymysql

    admin, connection = MagicMock (), MagicMock ()
    executor = admin .cursor .return_value .__enter__ .return_value
    cursor = connection .cursor .return_value .__enter__ .return_value
    cursor .fetchall .return_value = ()
    cursor .fetchone .return_value = (32,)
    connect = Mock (side_effect = [pymysql .OperationalError (1049, "Thiếu database"), admin, connection])
    monkeypatch .setattr (pymysql, "connect", connect)
    monkeypatch .setattr ("threading.Thread.start", lambda self: None)
    writer = HistoryWriter ({"database": "rover_test"})
    writer ._connect ()

    assert "database" not in connect .call_args_list [1] .kwargs
    assert connect .call_args .kwargs ["database"] == "rover_test"
    assert "CREATE DATABASE IF NOT EXISTS `rover_test`" in executor .execute .call_args .args [0]
    assert admin .close .called
    statements = [call .args [0] for call in cursor .execute .call_args_list]
    assert sum (sql .startswith ("CREATE TABLE") for sql in statements) == 6
    assert not any (sql .startswith (("USE ", "ALTER ")) for sql in statements)


def test_writer_migrates_old_schema_only_where_needed (monkeypatch):
    from unittest.mock import MagicMock
    import pymysql

    connection = MagicMock ()
    cursor = connection .cursor .return_value .__enter__ .return_value
    cursor .fetchall .return_value = [(table,) for table in ("operators", "vehicles", "sessions", "events", "track_points")]
    cursor .fetchone .return_value = (20,)
    monkeypatch .setattr (pymysql, "connect", Mock (return_value = connection))
    monkeypatch .setattr ("threading.Thread.start", lambda self: None)
    writer = HistoryWriter ({"database": "rover"})
    writer ._connect ()
    statements = [call .args [0] for call in cursor .execute .call_args_list]
    changes = [sql .split () [:6] for sql in statements if sql .startswith (("CREATE ", "ALTER "))]
    assert changes == [
        ["ALTER", "TABLE", "operators", "MODIFY", "COLUMN", "name"],
        ["CREATE", "TABLE", "IF", "NOT", "EXISTS", "session_maps"],
    ]
    cursor .reset_mock ()
    writer ._disconnect ()
    writer ._connect ()
    cursor .execute .assert_not_called ()


def test_settings_read_local_config_and_keep_env_override (monkeypatch, tmp_path):
    from rover .drivers .mysql_history import settings

    monkeypatch .setenv ("XDG_CONFIG_HOME", str (tmp_path))
    for name in ("SOCKET", "HOST", "PORT", "USER", "PASSWORD", "NAME"):
        monkeypatch .delenv ("ROVER_DB_" + name, raising = False)
    directory = tmp_path / "rover-control"
    directory .mkdir ()
    (directory / "mysql.ini") .write_text (
        "[mysql]\nunix_socket = /tmp/mysql.sock\nuser = rover_local\npassword = demo%value\ndatabase = rover\n")
    config = settings ()
    assert (config ["unix_socket"], config ["user"], config ["password"]) == (
        "/tmp/mysql.sock", "rover_local", "demo%value")

    monkeypatch .setenv ("ROVER_DB_HOST", "mysql.example.test")
    monkeypatch .setenv ("ROVER_DB_PASSWORD", "deployment-password")
    config = settings ()
    assert config ["unix_socket"] is None
    assert (config ["host"], config ["password"]) == ("mysql.example.test", "deployment-password")


def test_setup_saves_private_config_once (monkeypatch, tmp_path):
    from stat import S_IMODE
    from unittest.mock import MagicMock
    from rover .drivers import mysql_setup

    path = tmp_path / "rover-control/mysql.ini"
    admin = Mock (side_effect = ["/tmp/mysql.sock", "", ""])
    monkeypatch .setattr (mysql_setup, "mysql_config_path", lambda: path)
    monkeypatch .setattr (mysql_setup, "_admin_sql", admin)
    monkeypatch .setattr (mysql_setup .subprocess, "run", Mock ())
    connect = MagicMock ()
    monkeypatch .setattr (mysql_setup .pymysql, "connect", connect)
    mysql_setup .setup ()
    saved = path .read_text ()
    assert S_IMODE (path .stat () .st_mode) == 0o600
    assert "unix_socket = /tmp/mysql.sock" in saved
    assert "password = " + connect .call_args .kwargs ["password"] in saved
    assert "GRANT SELECT, INSERT, UPDATE, CREATE, ALTER, REFERENCES ON rover.*" in admin .call_args .args [0]
    mysql_setup .setup ()
    assert path .read_text () == saved
    assert admin .call_count == 3
