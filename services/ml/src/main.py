"""ML Service — scoring loop + training job worker."""
import asyncio
import structlog
from .inference.scorer import ScoringLoop
from .jobs.worker import MLJobWorker

log = structlog.get_logger()

async def main():
    log.info("ml.starting")
    scorer = ScoringLoop()
    worker = MLJobWorker()
    await asyncio.gather(scorer.run(), worker.run())

if __name__ == "__main__":
    asyncio.run(main())
