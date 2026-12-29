import asyncio
import time
from datetime import datetime

from asyncua import Client, ua

from capture import capture_image
from config import OPCUA_SERVER_IP

OPCUA_URL = f"opc.tcp://{OPCUA_SERVER_IP}:4840/OPCBuilder"
OPCUA_USER = "mcp_HDV"
OPCUA_PASS = "HDV@123"
DEVICE_NODE = "ns=2;s=Device_device-68"
TARGET_TAG = "LeadTester"
SUBSCRIPTION_INTERVAL_MS = 100  # min 100ms

# Chu kỳ chụp
ACTIVE_DURATION_SEC = 1 * 60  # Chụp trong 1 phút
PAUSE_DURATION_SEC = 5 * 60  # Nghỉ 5 phút


class SubHandler:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.prev_val = None
        self.lock = asyncio.Lock()
        self.start_time = time.monotonic()

    def _is_active_window(self) -> bool:
        if PAUSE_DURATION_SEC <= 0:
            return True
        cycle = ACTIVE_DURATION_SEC + PAUSE_DURATION_SEC
        elapsed_in_cycle = (time.monotonic() - self.start_time) % cycle
        return elapsed_in_cycle < ACTIVE_DURATION_SEC

    async def _capture(self) -> None:
        if self.lock.locked():
            print("  [SKIP] Camera is busy.")
            return
        async with self.lock:
            try:
                await asyncio.to_thread(capture_image)
            except Exception as e:
                print(f"  [ERROR] Capture failed: {e}")

    def datachange_notification(self, node, val, data):
        val_bool = bool(val)
        if val_bool and self.prev_val is False:
            now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            if self._is_active_window():
                self.loop.create_task(self._capture())
                print(f"[{now}] TRIGGER -> Capturing image!")
            else:
                print(f"[{now}] TRIGGER -> Skipped (in pause window).")
        self.prev_val = val_bool


async def main() -> None:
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
            print(f"Tag '{TARGET_TAG}' not found in {DEVICE_NODE}!")
            return

        init_val = bool(await lead_node.read_value())
        print(f"Found: {lead_node.nodeid.to_string()} | init={init_val}")

        handler = SubHandler(asyncio.get_running_loop())
        handler.prev_val = init_val

        sub = await client.create_subscription(
            SUBSCRIPTION_INTERVAL_MS, handler
        )
        await sub.subscribe_data_change(lead_node)

        print(
            f"Listening to {TARGET_TAG} (interval={SUBSCRIPTION_INTERVAL_MS}ms, "
            f"active={ACTIVE_DURATION_SEC}s, pause={PAUSE_DURATION_SEC}s)..."
        )
        while True:
            await asyncio.sleep(1)
    finally:
        await client.disconnect()
        print("Disconnected.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
