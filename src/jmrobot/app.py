from __future__ import annotations

import asyncio
import logging
import signal

from dotenv import load_dotenv

from .bot import JmRobot
from .config import Config
from .onebot import OneBotServer


def main() -> None:
    load_dotenv()
    config = Config.from_env()
    logging.basicConfig(
        level=config.log_level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    asyncio.run(_run(config))


async def _run(config: Config) -> None:
    robot = JmRobot(config)
    server = OneBotServer(config, robot.handle_event)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    async with server:
        await stop_event.wait()
