import asyncio
from datetime import datetime

from asyncua import Client, ua

from config import (
    DEVICE_NODE,
    OPCUA_PASS,
    OPCUA_URL,
    OPCUA_USER,
    SUBSCRIPTION_INTERVAL_MS,
    TARGET_TAG,
)


class SubHandler:
    def datachange_notification(self, node, val, data) -> None:
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        print(f"[{ts}] {bool(val)}", flush=True)


async def main() -> None:
    client = Client(url=OPCUA_URL)
    client.set_user(OPCUA_USER)
    client.set_password(OPCUA_PASS)

    await client.connect()
    print(f"Connected to {OPCUA_URL}")

    sub = None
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

        init_val = await lead_node.read_value()
        print(f"Found: {lead_node.nodeid.to_string()} | init={init_val!r}")

        handler = SubHandler()
        sub = await client.create_subscription(
            SUBSCRIPTION_INTERVAL_MS, handler
        )
        await sub.subscribe_data_change(lead_node)

        print(
            f"Watching {TARGET_TAG} (interval={SUBSCRIPTION_INTERVAL_MS}ms). "
            "Press Ctrl+C to stop..."
        )
        while True:
            await asyncio.sleep(1)
    finally:
        if sub is not None:
            await sub.delete()
        await client.disconnect()
        print("Disconnected.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
