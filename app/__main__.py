import asyncio

import uvicorn

from app.database import event_loop_factory
from app.main import create_app


def main() -> None:
    # Build before running the server so missing configuration fails without a raw values traceback.
    try:
        app = create_app()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    config = uvicorn.Config(app, host="127.0.0.1", port=8000, access_log=False)
    with asyncio.Runner(loop_factory=event_loop_factory) as runner:
        runner.run(uvicorn.Server(config).serve())


if __name__ == "__main__":
    main()
