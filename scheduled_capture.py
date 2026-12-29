import asyncio

from continuous_capture import run_continuous_capture

ACTIVE_DURATION_SEC = 1 * 60  # Capture for 1 minute
PAUSE_DURATION_SEC = 5 * 60  # Wait for 5 minutes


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
