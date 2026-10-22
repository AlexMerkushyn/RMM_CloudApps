"""What never leaves C-Data's answer for our database, logs or screens (docs/cdata/API_REPORT.md §5): the tenant admin's
initial password, validation codes, bank details and anything named like a password / secret / token."""
import re
from typing import Any

SECRET_KEY = re.compile(r"password|passwd|secret|token|validationcode|verification|bankdetails|iban|swift|accountnumber|initialpass", re.I)


def clean(value: Any, depth: int = 0) -> Any:
    if depth > 12:
        return None
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if SECRET_KEY.search(str(k)):
                continue
            # C-Data's field lists: [{"Name": "InitialPassword", "Value": "…"}]
            if isinstance(v, (str, int, float, bool)) and k in ("Value", "value") and SECRET_KEY.search(str(value.get("Name") or value.get("name") or "")):
                continue
            out[k] = clean(v, depth + 1)
        return out
    if isinstance(value, list):
        return [clean(v, depth + 1) for v in value
                if not (isinstance(v, dict) and SECRET_KEY.search(str(v.get("Name") or v.get("name") or "")))]
    return value


def fields_dict(fields) -> dict:
    """[{Name, Value}] → {Name: Value} without secrets."""
    out = {}
    for f in fields or []:
        if isinstance(f, dict) and f.get("Name") and not SECRET_KEY.search(f["Name"]):
            out[f["Name"]] = f.get("Value")
    return out
