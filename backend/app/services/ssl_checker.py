import socket
import ssl
from datetime import datetime
from typing import Tuple, Optional


def get_ssl_expiry_date(hostname: str) -> Tuple[Optional[datetime], Optional[str]]:
    """
    Connects to the hostname on port 443 and retrieves the SSL certificate expiration date.
    Returns (expiry_date, error_message)
    """
    # Remove protocol if present
    hostname = hostname.replace("https://", "").replace("http://", "").split('/')[0]
    
    context = ssl.create_default_context()
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED

    try:
        with socket.create_connection((hostname, 443), timeout=10) as sock:
            with context.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                # cert['notAfter'] is in format 'Oct 23 12:00:00 2024 GMT'
                expiry_str = cert.get('notAfter')
                if not expiry_str:
                    return None, "Certificate does not contain expiry date"
                
                expiry_date = datetime.strptime(expiry_str, '%b %d %H:%M:%S %Y %Z')
                # Ensure naive for Postgres
                if expiry_date.tzinfo is not None:
                    expiry_date = expiry_date.replace(tzinfo=None)
                return expiry_date, None
    except socket.timeout:
        return None, "Connection timed out"
    except socket.gaierror:
        return None, "Hostname could not be resolved"
    except ssl.SSLError as e:
        return None, f"SSL Error: {str(e)}"
    except Exception as e:
        return None, f"Unexpected error: {str(e)}"
