import asyncio
from datetime import datetime

from asyncua import Client, ua

from capture import capture_image
from config import (
    CAPTURE_DELAY_SEC,
    DEVICE_NODE,
    OPCUA_PASS,
    OPCUA_URL,
    OPCUA_USER,
    SUBSCRIPTION_INTERVAL_MS,
    TARGET_TAG,
)


class TriggerCapture:
    def __init__(self, delay_sec: float = CAPTURE_DELAY_SEC):
        self.prev_val = None
        self.lock = asyncio.Lock()
        self.delay_sec = delay_sec

    async def _capture(self):
        if self.lock.locked():
            print("  [SKIP] Camera is busy.")
            return

        async with self.lock:
            try:
                if self.delay_sec > 0:
                    await asyncio.sleep(self.delay_sec)

                capture_time = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                print(f"[{capture_time}] Capturing image now!")

                await asyncio.to_thread(capture_image)
            except Exception as e:
                print(f"  [ERROR] Capture failed: {e}")

    def datachange_notification(self, node, val, data):
        val_bool = bool(val)

        if val_bool and self.prev_val is False:
            now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            print(
                f"[{now}] TRIGGER -> Waiting {self.delay_sec}s before capture..."
            )
            asyncio.get_running_loop().create_task(self._capture())

        self.prev_val = val_bool


async def run_continuous_capture():
    client = Client(url=OPCUA_URL)
    client.set_user(OPCUA_USER)
    client.set_password(OPCUA_PASS)

    await client.connect()
    print(f"Connected to {OPCUA_URL}")

    try:
        parent = client.get_node(ua.NodeId.from_string(DEVICE_NODE))
        children = await parent.get_children(
            refs=ua.NodeId(ua.ObjectIds.HierarchicalReferences)
        )

        lead_node = None
        for child in children:
            if (await child.read_browse_name()).Name == TARGET_TAG:
                lead_node = child
                break

        if lead_node is None:
            raise RuntimeError(f"Tag '{TARGET_TAG}' not found!")

        init_val = bool(await lead_node.read_value())
        print(f"Found: {lead_node.nodeid.to_string()} | init={init_val}")

        handler = TriggerCapture()
        handler.prev_val = init_val

        subscription = await client.create_subscription(
            SUBSCRIPTION_INTERVAL_MS,
            handler,
        )
        await subscription.subscribe_data_change(lead_node)

        print(f"Listening to {TARGET_TAG}...")

        while True:
            await asyncio.sleep(1)

    finally:
        await client.disconnect()
        print("Disconnected.")


if __name__ == "__main__":
    try:
        asyncio.run(run_continuous_capture())
    except KeyboardInterrupt:
        print("\nStopped.")
