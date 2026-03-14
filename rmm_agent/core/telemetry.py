import psutil
import socket
import platform

# Precalculate network stats for delta
_last_net_io = psutil.net_io_counters()

def get_system_info():
    """Information gathered only once at startup."""
    return {
        "hostname": socket.gethostname(),
        "os_info": f"{platform.system()} {platform.release()} ({platform.version()})",
        "ip_address": socket.gethostbyname(socket.gethostname()),
        # Fallback to empty mac address if getting node fails
        "mac_address": ":".join(["{:02x}".format((platform.node() >> elements) & 0xff) for elements in range(0,2*6,2)][::-1]) if hasattr(platform, 'node') else ""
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
