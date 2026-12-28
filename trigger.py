import asyncio
from datetime import datetime

from asyncua import Client, ua

from capture import capture_image

OPCUA_URL = "opc.tcp://192.168.1.8:4840/OPCBuilder"
OPCUA_USER = "mcp_HDV"
OPCUA_PASS = "HDV@123"
DEVICE_NODE = "ns=2;s=Device_device-68"  # Máy A04
TARGET_TAG = "LeadTester"
SUBSCRIPTION_INTERVAL_MS = 200


async def _capture_async() -> None:
    try:
        await asyncio.to_thread(capture_image)
    except Exception as e:
        print(f"  [LỖI] Không chụp được ảnh từ ESP32-CAM: {e}")


class SubHandler:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.prev_val = None

    def datachange_notification(self, node, val, data):
        now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        src_ts = data.monitored_item.Value.SourceTimestamp
        print(f"[{now}] {TARGET_TAG}: {self.prev_val} -> {val}  (SourceTS: {src_ts})")

        # Bắt sườn lên: False -> True mới chụp
        if val is True and self.prev_val is False:
            print("  >>> NHẬN TRIGGER! Đang gọi ESP32-CAM chụp ảnh...")
            self.loop.create_task(_capture_async())

        self.prev_val = val


async def main() -> None:
    client = Client(url=OPCUA_URL)
    client.set_user(OPCUA_USER)
    client.set_password(OPCUA_PASS)
    await client.connect()
    print(f"Đã kết nối {OPCUA_URL}")

    try:
        parent = client.get_node(ua.NodeId.from_string(DEVICE_NODE))
        children = await parent.get_children(
            refs=ua.NodeId(ua.ObjectIds.HierarchicalReferences)
        )

        lead_node = None
        for child in children:
            bname = (await child.read_browse_name()).Name
            if bname == TARGET_TAG:
                lead_node = child
                break

        if lead_node is None:
            print(f"Không tìm thấy tag '{TARGET_TAG}' trong {DEVICE_NODE}!")
            return

        init_val = await lead_node.read_value()
        print(
            f"Tìm thấy: {lead_node.nodeid.to_string()} | Giá trị hiện tại: {init_val}"
        )

        loop = asyncio.get_running_loop()
        handler = SubHandler(loop)
        handler.prev_val = init_val

        sub = await client.create_subscription(SUBSCRIPTION_INTERVAL_MS, handler)
        await sub.subscribe_data_change(lead_node)

        print(f"\n--- Đang lắng nghe {TARGET_TAG} REAL-TIME (Ctrl+C để dừng) ---")
        while True:
            await asyncio.sleep(1)

    except asyncio.CancelledError:
        pass
    finally:
        await client.disconnect()
        print("Đã ngắt kết nối.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nĐã dừng.")
