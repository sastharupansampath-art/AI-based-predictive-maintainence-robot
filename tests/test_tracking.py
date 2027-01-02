from scripts.check_tracking import sensitive


def test_generated_paths():
    for path in (
        ".env",
        "config/.env.local",
        "pi/a.env",
        "x.db-wal",
        "a.sqlite3",
        "config/ca.KEY",
        "reports/a.json",
        "models/a",
        "x.joblib",
        "data.csv",
        "test-report.json",
        "users.passwd",
    ):
        assert sensitive(path)
    for path in (
        ".env.example",
        "deploy/pi/pi-api.env.example",
        "docs/DATABASE.md",
        "TEST_REPORT.md",
    ):
        assert not sensitive(path)
