from app.db.session import create_database_engine


def test_configured_sqlite_database_url_is_used(tmp_path):
    database_path = tmp_path / "isolated.sqlite"
    engine = create_database_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        assert engine.url.database == database_path.as_posix()
    finally:
        engine.dispose()
