from procrastinate.testing import InMemoryConnector
from tarn_worker.app import app, ping


def test_ping_runs() -> None:
    connector = InMemoryConnector()
    with app.replace_connector(connector) as test_app:
        ping.defer()
        test_app.run_worker(wait=False, install_signal_handlers=False)
    assert [job["status"] for job in connector.jobs.values()] == ["succeeded"]
