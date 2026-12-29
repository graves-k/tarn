from procrastinate import App, PsycopgConnector
from tarn_db.settings import DatabaseSettings

app = App(connector=PsycopgConnector(conninfo=DatabaseSettings().conninfo))


@app.task(name="ping")
def ping() -> str:
    """Prove the queue works. Replace with real jobs, such as raster ingestion."""
    return "pong"
