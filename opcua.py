#!/usr/bin/env python3
"""
OPC UA CLI Diagnostic & Testing Tool (opc.tcp://...).

Install:
    pip install asyncua

Examples:
    # 1. Connect and browse node tree (default: 3 levels from Objects)
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder

    # 2. Browse deeper with login credentials
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --user mcp_HDV --password "HDV@123" --depth 5

    # 3. Read a single node
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --read "ns=2;s=Mitsubishi TCPIP/A04/LeadTester"

    # 4. Write a value to a node (auto-casts to the node's current data type)
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --write "ns=2;s=Channel1.Device1.Tag1" --value 123

    # 5. Subscribe to real-time changes (one or more nodes)
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --sub "ns=2;s=Mitsubishi TCPIP/A04/LeadTester" --interval 100

    # 6. Print a formatted tag table for a device/folder (add --watch N to auto-refresh)
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --table "ns=2;s=Device_device-68"
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --table "ns=2;s=Device_device-68" --watch 2

    # 7. Quiet mode: print only values of direct child tags inside a folder
    python opcua_test.py opc.tcp://192.168.1.8:4840/OPCBuilder --values "ns=2;s=Device_device-68"
"""

import argparse
import asyncio
import logging
import sys
import unicodedata
from datetime import timezone

# Ensure UTF-8 output on Windows consoles (avoids cp1252 encoding errors)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from asyncua import Client, ua


def _nid(node_id: str) -> ua.NodeId:
    """Convert a string like 'ns=2;s=Tag1' into an asyncua NodeId object."""
    return ua.NodeId.from_string(node_id)


def _display_width(s: str) -> int:
    """Calculate terminal display width (East Asian wide/fullwidth chars take 2 cols)."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _pad(s: object, width: int) -> str:
    text = str(s)
    while _display_width(text) > width:
        text = text[:-1]
    return text + " " * (width - _display_width(text))


def _type_name(nodeid: ua.NodeId) -> str:
    if nodeid.NamespaceIndex == 0 and isinstance(nodeid.Identifier, int):
        try:
            return ua.VariantType(nodeid.Identifier).name
        except ValueError:
            return ua.ObjectIdNames.get(
                nodeid.Identifier, str(nodeid.Identifier)
            )
    return nodeid.to_string()


def _access_label(level: int) -> str:
    r, w = bool(level & 1), bool(level & 2)
    if r and w:
        return "ReadWrite"
    if r:
        return "ReadOnly"
    if w:
        return "WriteOnly"
    return "-"


def _fmt_val(v: object) -> str:
    if isinstance(v, float):
        return f"{v:.2f}"
    if isinstance(v, list):
        return "[" + ", ".join(_fmt_val(x) for x in v) + "]"
    return "" if v is None else str(v)


def _cast_value(raw: str, vtype: ua.VariantType):
    if vtype == ua.VariantType.Boolean:
        return raw.lower() in ("1", "true", "on", "yes")
    if vtype in (ua.VariantType.Float, ua.VariantType.Double):
        return float(raw)
    if vtype.name.startswith(("Int", "UInt", "Byte", "SByte")):
        return int(raw)
    return raw


async def browse(
    node,
    depth: int = 0,
    max_depth: int = 3,
    prefix: str = "",
    is_last: bool = True,
) -> None:
    """Recursively print the OPC UA node tree using Unicode box-drawing characters."""
    if depth > max_depth:
        return
    try:
        name = (await node.read_browse_name()).Name
        cls = await node.read_node_class()

        connector = "" if depth == 0 else ("└── " if is_last else "├── ")
        line = f"{prefix}{connector}{name}  [{node.nodeid.to_string()}]"

        if cls == ua.NodeClass.Variable:
            try:
                line += f" = {await node.read_value()!r}"
            except Exception as e:
                line += f" (unreadable: {e.__class__.__name__})"
        print(line)

        if depth < max_depth:
            children = await node.get_children()
            child_prefix = (
                "" if depth == 0 else prefix + ("    " if is_last else "│   ")
            )
            for idx, child in enumerate(children):
                await browse(
                    child,
                    depth + 1,
                    max_depth,
                    child_prefix,
                    is_last=(idx == len(children) - 1),
                )
    except Exception as e:
        connector = "" if depth == 0 else ("└── " if is_last else "├── ")
        print(f"{prefix}{connector}! error: {e}")


async def collect(client: Client, node, depth: int = 0, out=None):
    """Collect (depth, name, node, is_variable) tuples in one browse pass."""
    if out is None:
        out = []
    refs = await node.get_references(
        refs=ua.NodeId(ua.ObjectIds.HierarchicalReferences),
        direction=ua.BrowseDirection.Forward,
        nodeclassmask=ua.NodeClass.Object | ua.NodeClass.Variable,
    )
    for r in refs:
        child = client.get_node(r.NodeId)
        is_var = r.NodeClass == ua.NodeClass.Variable
        out.append((depth, r.BrowseName.Name, child, is_var))
        if not is_var:  # Variables have no children to browse
            await collect(client, child, depth + 1, out)
    return out


async def read_many(client: Client, nodes, attrs, chunk: int = 200):
    """Batch-read multiple attributes across many nodes to minimize network requests."""
    res = {}
    items = [(n, a) for n in nodes for a in attrs]
    for i in range(0, len(items), chunk):
        part = items[i : i + chunk]
        params = ua.ReadParameters()
        for n, a in part:
            rv = ua.ReadValueId()
            rv.NodeId = n.nodeid
            rv.AttributeId = a
            params.NodesToRead.append(rv)
        params.TimestampsToReturn = ua.TimestampsToReturn.Both
        dvs = await client.uaclient.read(params)
        for (n, a), dv in zip(part, dvs):
            res[(n.nodeid, a)] = dv
    return res


async def read_folder_values(client: Client, folder_id: str):
    """Return values of all direct Variable children inside a folder."""
    refs = await client.get_node(_nid(folder_id)).get_references(
        refs=ua.NodeId(ua.ObjectIds.HierarchicalReferences),
        direction=ua.BrowseDirection.Forward,
        nodeclassmask=ua.NodeClass.Variable,
    )
    nodes = [client.get_node(r.NodeId) for r in refs]
    return await client.read_values(nodes)


async def print_table(client: Client, root_id: str, tree=None, meta=None):
    """Display a formatted table of tags, types, access rights, values, and status."""
    root = client.get_node(_nid(root_id))
    if tree is None:
        tree = await collect(client, root)

    var_nodes = [n for _, _, n, is_var in tree if is_var]
    A = ua.AttributeIds
    if meta is None:
        meta = await read_many(
            client,
            var_nodes,
            [A.DataType, A.UserAccessLevel, A.MinimumSamplingInterval],
        )
    vals = await read_many(client, var_nodes, [A.Value])

    cols = [
        ("Tag", 34),
        ("Type", 9),
        ("Access", 10),
        ("Scan", 8),
        ("Value", 14),
        ("Timestamp", 22),
        ("Status", 8),
    ]
    header = " ".join(_pad(c, w) for c, w in cols)
    print(header)
    print("-" * _display_width(header))

    for depth, name, node, is_var in tree:
        label = "  " * depth + ("" if is_var else "▼ ") + name
        if not is_var:
            print(_pad(label, cols[0][1]))
            continue
        dt = meta[(node.nodeid, A.DataType)].Value
        al = meta[(node.nodeid, A.UserAccessLevel)].Value
        ms = meta[(node.nodeid, A.MinimumSamplingInterval)].Value
        dv = vals[(node.nodeid, A.Value)]
        ts = dv.SourceTimestamp or dv.ServerTimestamp
        ts_str = (
            ts.replace(tzinfo=timezone.utc)
            .astimezone()
            .strftime("%m/%d/%y %H:%M:%S")
            if ts
            else ""
        )
        row = [
            label,
            _type_name(dt.Value) if dt and dt.Value else "",
            _access_label(al.Value) if al and al.Value is not None else "",
            f"{ms.Value:.0f}ms" if ms and ms.Value else "",
            _fmt_val(dv.Value.Value) if dv.Value else "",
            ts_str,
            dv.StatusCode.name,
        ]
        print(" ".join(_pad(v, w) for v, (_, w) in zip(row, cols)))
    return tree, meta


class SubHandler:
    def datachange_notification(self, node, val, data) -> None:
        ts = data.monitored_item.Value.SourceTimestamp
        print(f"[{ts}] {node.nodeid.to_string()} = {val!r}")

    def status_change_notification(self, status) -> None:
        print("Status:", status)


def build_parser() -> argparse.ArgumentParser:
    epilog = """examples:
  # Browse tree (default 3 levels)
  %(prog)s opc.tcp://192.168.1.8:4840/OPCBuilder --user mcp_HDV --password "HDV@123"

  # Read a single tag
  %(prog)s opc.tcp://192.168.1.8:4840/OPCBuilder --read "ns=2;s=Mitsubishi TCPIP/A04/LeadTester"

  # Write a value (auto-converted to the node's data type)
  %(prog)s opc.tcp://192.168.1.8:4840/OPCBuilder --write "ns=2;s=Channel1.Device1.Tag1" --value 123

  # Subscribe to real-time changes every 100ms
  %(prog)s opc.tcp://192.168.1.8:4840/OPCBuilder --sub "ns=2;s=Mitsubishi TCPIP/A04/LeadTester" --interval 100

  # Print tag table and auto-refresh every 2 seconds
  %(prog)s opc.tcp://192.168.1.8:4840/OPCBuilder --table "ns=2;s=Device_device-68" --watch 2
"""
    ap = argparse.ArgumentParser(
        description="OPC UA diagnostic and testing CLI tool.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "url",
        help="OPC UA server URL (e.g. opc.tcp://192.168.1.8:4840/OPCBuilder)",
    )
    ap.add_argument("--user", help="Username for server authentication")
    ap.add_argument("--password", help="Password for server authentication")
    ap.add_argument(
        "--depth", type=int, default=3, help="Tree browse depth (default: 3)"
    )
    ap.add_argument(
        "--read",
        metavar="NODE_ID",
        help='Read a single node (e.g. "ns=2;s=Tag1")',
    )
    ap.add_argument(
        "--write", metavar="NODE_ID", help="Write to a node (requires --value)"
    )
    ap.add_argument(
        "--value", help="Value to write (auto-cast to node's type)"
    )
    ap.add_argument(
        "--sub",
        nargs="+",
        metavar="NODE_ID",
        help="Subscribe to one or more nodes",
    )
    ap.add_argument(
        "--interval",
        type=int,
        default=500,
        help="Subscription publishing interval in ms (default: 500)",
    )
    ap.add_argument(
        "--table",
        metavar="FOLDER_ID",
        help="Print formatted tag table for a folder",
    )
    ap.add_argument(
        "--values",
        metavar="FOLDER_ID",
        help="Quiet mode: print only values of direct child tags in a folder",
    )
    ap.add_argument(
        "--watch",
        type=float,
        metavar="SECONDS",
        help="With --table: refresh every N seconds",
    )
    ap.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Connection timeout in seconds",
    )
    ap.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose asyncua logs",
    )
    return ap


async def main() -> None:
    args = build_parser().parse_args()
    if args.write and args.value is None:
        print("Error: --write requires --value.", file=sys.stderr)
        sys.exit(2)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING
    )

    client = Client(url=args.url, timeout=args.timeout)
    if args.user:
        client.set_user(args.user)
        client.set_password(args.password or "")

    quiet = bool(args.values)

    if not quiet:
        try:
            eps = await client.connect_and_get_server_endpoints()
            print("Supported server endpoints:")
            for ep in eps:
                policy = ep.SecurityPolicyUri.split("#")[-1]
                print(
                    f"  {ep.EndpointUrl}  mode={ep.SecurityMode.name}  policy={policy}"
                )
        except Exception as e:
            print("Could not fetch endpoints:", e)

    async with client:
        if not quiet:
            print(f"\nConnected to {args.url}")
            ns = await client.get_namespace_array()
            print("Namespaces:")
            for i, n in enumerate(ns):
                print(f"  ns={i}: {n}")

        if args.read:
            node = client.get_node(_nid(args.read))
            dv = await node.read_data_value()
            print(
                f"\nREAD {args.read} = {dv.Value.Value!r} "
                f"(type={dv.Value.VariantType.name}, status={dv.StatusCode.name})"
            )

        if args.write:
            node = client.get_node(_nid(args.write))
            vtype = await node.read_data_type_as_variant_type()
            val = _cast_value(args.value, vtype)
            await node.write_value(ua.DataValue(ua.Variant(val, vtype)))
            print(f"\nWRITE {args.write} <- {val!r} ({vtype.name}) OK")
            print("Read back:", await node.read_value())

        if args.values:
            for v in await read_folder_values(client, args.values):
                print(_fmt_val(v))

        if args.table:
            tree, meta = await print_table(client, args.table)
            while args.watch:
                await asyncio.sleep(args.watch)
                print("\033[2J\033[H", end="")
                await print_table(client, args.table, tree, meta)

        if not (
            args.read or args.write or args.sub or args.table or args.values
        ):
            print(f"\nNode tree from Objects (depth={args.depth}):")
            await browse(client.nodes.objects, 0, args.depth)

        if args.sub:
            sub = await client.create_subscription(args.interval, SubHandler())
            await sub.subscribe_data_change(
                [client.get_node(_nid(n)) for n in args.sub]
            )
            print(
                f"\nSubscribed (interval={args.interval}ms). Press Ctrl+C to stop..."
            )
            try:
                while True:
                    await asyncio.sleep(1)
            except (KeyboardInterrupt, asyncio.CancelledError):
                pass
            await sub.delete()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
