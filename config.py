# ESP32_IP = "192.168.2.134"
ESP32_IP = "192.168.4.42"

# OPCUA_SERVER_IP = "192.168.1.8"
OPCUA_SERVER_IP = "192.168.3.200"


OPCUA_URL = f"opc.tcp://{OPCUA_SERVER_IP}:4840/OPCBuilder"
OPCUA_USER = "mcp_HDV"
OPCUA_PASS = "HDV@123"
DEVICE_NODE = "ns=2;s=Device_device-74"  # A4=68,A8=74,A10=76
TARGET_TAG = "khuondongquatrai"
SUBSCRIPTION_INTERVAL_MS = 100
CAPTURE_DELAY_SEC = 0.7  # 0.6-0.7, depends on the real image


ACTIVE_DURATION_SEC = 5 * 60  # Capture for 5 minute
PAUSE_DURATION_SEC = 5 * 60  # Wait for 5 minutes
