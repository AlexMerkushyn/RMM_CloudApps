import whois
from datetime import datetime
from typing import Tuple, Optional


def get_domain_info(domain_name: str) -> Tuple[Optional[datetime], Optional[str], Optional[str]]:
    """
    Retrieves domain expiration date and registrar name using WHOIS.
    Returns (expiry_date, registrar, error_message)
    """
    try:
        w = whois.whois(domain_name)
        
        # expiration_date can be a datetime object or a list of datetime objects
        expiry_date = w.expiration_date
        if isinstance(expiry_date, list):
            expiry_date = expiry_date[0]
        
        # Ensure expiry_date is naive (no timezone) for Postgres TIMESTAMP WITHOUT TIME ZONE
        if expiry_date and expiry_date.tzinfo is not None:
            expiry_date = expiry_date.astimezone(None).replace(tzinfo=None)
        
        registrar = w.registrar
        if isinstance(registrar, list):
            registrar = registrar[0]
            
        return expiry_date, registrar, None
    except Exception as e:
        return None, None, f"WHOIS error: {str(e)}"
