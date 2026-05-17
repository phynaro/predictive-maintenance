"""Notification Worker — consumes BullMQ alert jobs and dispatches to channels."""
import asyncio
import structlog
from .worker import NotificationWorker

log = structlog.get_logger()

async def main():
    log.info("notification.starting")
    worker = NotificationWorker()
    await worker.run()

if __name__ == "__main__":
    asyncio.run(main())
