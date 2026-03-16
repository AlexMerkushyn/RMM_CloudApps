import psutil
import socket
import platform
import uuid

# Precalculate network stats for delta
_last_net_io = psutil.net_io_counters()

def get_system_info():
    """Information gathered only once at startup."""
    # Get MAC address using uuid
    mac_num = uuid.getnode()
    mac_address = ':'.join(['{:02x}'.format((mac_num >> i) & 0xff) for i in range(0, 8*6, 8)][::-1])
    
    return {
        "hostname": socket.gethostname(),
        "os_info": f"{platform.system()} {platform.release()} ({platform.version()})",
        "ip_address": socket.gethostbyname(socket.gethostname()),
        "mac_address": mac_address
    }

def get_telemetry():
    """Metrics gathered every interval."""
    global _last_net_io
    
    cpu_percent = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage('/')
    
    current_net_io = psutil.net_io_counters()
    bytes_sent = current_net_io.bytes_sent - _last_net_io.bytes_sent
    bytes_recv = current_net_io.bytes_recv - _last_net_io.bytes_recv
    _last_net_io = current_net_io
    
    return {
        "cpu_percent": cpu_percent,
        "ram_total_mb": mem.total / (1024 * 1024),
        "ram_used_mb": mem.used / (1024 * 1024),
        "disk_total_gb": disk.total / (1024**3),
        "disk_used_gb": disk.used / (1024**3),
        "bytes_sent": bytes_sent,
        "bytes_recv": bytes_recv
    }
