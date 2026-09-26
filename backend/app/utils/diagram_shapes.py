"""
Shape registry of the diagram module (draw.io editor, see docs/PROJECT_STATE.md §5.12).

Single source for:
- the "CloudApps MSP" library shown in the editor (GET /api/infra-diagrams/library);
- converting diagrams of the former React Flow editor (app/utils/diagram_convert.py).

Styles use shapes bundled with draw.io (Network 2018 stencils `mxgraph.networks.*`, the
Active Directory image set, core shapes), so they render offline in the self-hosted editor.
Every MSP shape carries data fields (ip, vlan, description) editable via "Edit Data" (Ctrl+M).
"""
from html import escape

NETWORK = ("html=1;outlineConnect=0;fillColor=#CCCCCC;strokeColor=#6881B3;gradientColor=none;"
           "gradientDirection=north;strokeWidth=2;shape=mxgraph.networks.")
BELOW = "verticalLabelPosition=bottom;verticalAlign=top;labelPosition=center;align=center;whiteSpace=wrap;"
AD_IMAGE = ("image;aspect=fixed;html=1;align=center;shadow=0;dashed=0;spacingTop=3;"
            "image=img/lib/active_directory/")


def _net(name: str) -> str:
    return BELOW + NETWORK + name + ";"


def _ad(name: str) -> str:
    return BELOW + AD_IMAGE + name + ".svg;"


# key: (Hebrew title, style, width, height, category)
SHAPES: dict[str, tuple[str, str, int, int, str]] = {
    # Servers & services
    "server": ("שרת", _net("server"), 45, 50, "servers"),
    "virtual_server": ("שרת וירטואלי (VM)", _net("virtual_server"), 46, 50, "servers"),
    "web_server": ("שרת Web", _net("web_server"), 50, 50, "servers"),
    "mail_server": ("שרת דואר", _net("mail_server"), 50, 50, "servers"),
    "proxy_server": ("Proxy", _net("proxy_server"), 50, 50, "servers"),
    "database": ("בסיס נתונים", _ad("database_server"), 41, 50, "servers"),
    "domain_controller": ("Domain Controller", _ad("domain_controller"), 50, 50, "servers"),
    "active_directory": ("Active Directory / OU", _ad("active_directory"), 50, 43, "servers"),
    "security_group": ("קבוצת אבטחה (SG)", _ad("security"), 42, 50, "servers"),
    # Network
    "router": ("ראוטר", _net("router"), 80, 24, "network"),
    "switch": ("סוויץ׳", _net("switch"), 80, 24, "network"),
    "hub": ("Hub", _net("hub"), 80, 24, "network"),
    "wireless_ap": ("Wi-Fi / AP", _net("wireless_hub"), 60, 51, "network"),
    "load_balancer": ("Load Balancer", _net("load_balancer"), 80, 24, "network"),
    "firewall": ("חומת אש (FW)", _net("firewall"), 50, 50, "network"),
    "vpn": ("VPN / מאובטח", _net("secured"), 40, 50, "network"),
    "cloud": ("ענן / אינטרנט", _net("cloud"), 90, 50, "network"),
    # Storage & backup
    "nas": ("NAS / SAN", _net("nas_filer"), 80, 28, "storage"),
    "storage": ("אחסון", _net("storage"), 50, 50, "storage"),
    "external_storage": ("כונן חיצוני", _net("external_storage"), 45, 50, "storage"),
    "backup": ("גיבוי / Tape", _net("tape_storage"), 50, 50, "storage"),
    # Endpoints
    "pc": ("מחשב נייח", _net("pc"), 64, 45, "endpoints"),
    "laptop": ("מחשב נייד", _net("laptop"), 64, 35, "endpoints"),
    "monitor": ("מסך / עמדה", _net("monitor"), 55, 45, "endpoints"),
    "tablet": ("טאבלט", _net("tablet"), 64, 45, "endpoints"),
    "mobile": ("סמארטפון", _net("mobile"), 25, 50, "endpoints"),
    "ip_phone": ("טלפון IP", _net("phone_2"), 55, 50, "endpoints"),
    "printer": ("מדפסת", _net("printer"), 50, 50, "endpoints"),
    "camera": ("מצלמת אבטחה", _net("security_camera"), 60, 45, "endpoints"),
    "biometric": ("קורא ביומטרי", _net("biometric_reader"), 30, 50, "endpoints"),
    "terminal": ("טרמינל / CLI", _net("terminal"), 55, 45, "endpoints"),
    # People & places
    "user": ("משתמש", _net("user_male"), 20, 50, "org"),
    "users": ("קבוצת משתמשים", _net("users"), 45, 50, "org"),
    "site": ("אתר / משרד", _net("business_center"), 45, 50, "org"),
    # Generic
    "box": ("מלבן", "rounded=1;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#90a4ae;", 110, 50, "basic"),
    "note": ("הערה", "shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;fillColor=#fff2cc;strokeColor=#d6b656;size=14;", 110, 60, "basic"),
    "zone": ("אזור / VLAN", "rounded=1;whiteSpace=wrap;html=1;dashed=1;fillColor=#dae8fc;opacity=60;strokeColor=#1976d2;"
                          "verticalAlign=top;align=right;spacingRight=8;fontStyle=1;container=1;collapsible=0;", 320, 200, "basic"),
}

CATEGORY_TITLES = {
    "servers": "שרתים ושירותים",
    "network": "רשת ואבטחה",
    "storage": "אחסון וגיבוי",
    "endpoints": "עמדות קצה",
    "org": "משתמשים ואתרים",
    "basic": "כללי",
}

# Default shape libraries opened in the editor (draw.io ids; "cloudapps" is ours)
EDITOR_LIBRARIES = "cloudapps;general;basic;arrows2;flowchart;network2;active_directory;office;azure;rack"


def cell_xml(key: str, cell_id: str = "2", label: str | None = None, x: float = 0, y: float = 0,
             ip: str = "", vlan: str = "", description: str = "", parent: str = "1",
             extra_style: str = "", w: float | None = None, h: float | None = None) -> str:
    """One vertex as draw.io XML: an <object> carrying the MSP data fields around an mxCell."""
    title, style, dw, dh, _ = SHAPES[key]
    attrs = {
        "id": cell_id,
        "label": escape(label if label is not None else title, quote=True),
        "ip": escape(ip, quote=True),
        "vlan": escape(vlan, quote=True),
        "description": escape(description, quote=True),
        "tooltip": escape(description, quote=True),
        "device_type": key,
    }
    attr_s = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    return (f'<object {attr_s}><mxCell style="{escape(style + extra_style, quote=True)}" vertex="1" parent="{parent}">'
            f'<mxGeometry x="{x:g}" y="{y:g}" width="{(w or dw):g}" height="{(h or dh):g}" as="geometry"/>'
            f'</mxCell></object>')


def library_entries() -> list[dict]:
    """The "CloudApps MSP" library in draw.io's mxlibrary format (one entry per shape)."""
    entries = []
    for key, (title, _style, w, h, _cat) in SHAPES.items():
        xml = ('<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
               + cell_xml(key) + "</root></mxGraphModel>")
        entry = {"xml": xml, "w": w, "h": h, "title": title}
        if "aspect=fixed" in _style:
            entry["aspect"] = "fixed"
        entries.append(entry)
    return entries
