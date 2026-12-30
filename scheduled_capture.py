import asyncio

from config import ACTIVE_DURATION_SEC, PAUSE_DURATION_SEC
from continuous_capture import run_continuous_capture


async def main():
    while True:
        print("\n========== START CAPTURE ==========")

        capture_task = asyncio.create_task(run_continuous_capture())

        try:
            await asyncio.sleep(ACTIVE_DURATION_SEC)
        finally:
            capture_task.cancel()
            try:
                await capture_task
            except asyncio.CancelledError:
                pass

        print("\n========== PAUSE CAPTURE ==========")
        await asyncio.sleep(PAUSE_DURATION_SEC)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
