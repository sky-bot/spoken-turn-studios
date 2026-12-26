"""Serve a production build with isolated mock inventory and a fixed benchmark date."""
import argparse
import os
import sys
from datetime import date
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8250)
    parser.add_argument("--database", type=Path, default=root / ".tmp/benchmark.sqlite3")
    args = parser.parse_args()
    args.database = args.database.resolve()
    args.database.parent.mkdir(parents=True, exist_ok=True)
    day = date.today()
    os.environ["DATABASE_URL"] = "sqlite:///" + args.database.as_posix()
    os.environ["FRONTEND_ORIGIN"] = f"http://127.0.0.1:{args.port}"
    sys.path.insert(0, str(root / "backend"))
    os.chdir(root / "backend")
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config("alembic.ini"), "head")
    import main as application
    from reservations import MockReservationService
    from fastapi.staticfiles import StaticFiles
    import uvicorn
    application.configured_reservation_service = lambda: MockReservationService(lambda: day)
    application.app.mount("/", StaticFiles(directory=root / "front-end/dist", html=True))
    print(f"Isolated mock calendar pinned to {day.isoformat()}", flush=True)
    uvicorn.run(application.app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
