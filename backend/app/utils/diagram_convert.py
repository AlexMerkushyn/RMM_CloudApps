"""
Diagram XML helpers: validation of draw.io documents and conversion of diagrams made with the
former React Flow editor (nodes/edges JSON, replaced on 2026-09-26) into draw.io XML.
Used by the Alembic migration that switched the module to draw.io and by its tests.
"""
import re
import uuid
from html import escape

from defusedxml import ElementTree as SafeET

from app.utils.diagram_shapes import SHAPES, cell_xml

MAX_XML_BYTES = 10 * 1024 * 1024
MAX_PREVIEW_BYTES = 10 * 1024 * 1024

EMPTY_XML = ('<mxfile compressed="false"><diagram id="page-1" name="עמוד 1"><mxGraphModel grid="1" gridSize="10" guides="1" '
             'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1169" '
             'pageHeight="827"><root><mxCell id="0"/><mxCell id="1" parent="0"/></root></mxGraphModel>'
             '</diagram></mxfile>')

# iconKey of the old editor -> SHAPES key
LEGACY_ICONS = {
    "server": "server", "vm": "virtual_server", "dns": "server", "web": "web_server",
    "database": "database", "ad": "active_directory", "cpu": "server", "iam": "security_group",
    "router": "router", "switch": "switch", "l3switch": "switch", "hub": "hub", "wifi": "wireless_ap",
    "loadbalancer": "load_balancer", "gateway": "router", "firewall": "firewall", "vpn": "vpn",
    "encryption": "vpn", "vpnkey": "vpn", "biometric": "biometric", "camera": "camera",
    "computer": "pc", "laptop": "laptop", "monitor": "monitor", "tablet": "tablet", "mobile": "mobile",
    "phone": "ip_phone", "printer": "printer", "cloud": "cloud", "cloud_queue": "cloud",
    "container": "virtual_server", "extension": "server", "nas": "nas", "sdstorage": "external_storage",
    "backup": "backup", "api": "web_server", "webhook": "web_server", "code": "terminal",
    "terminal": "terminal", "user": "user", "group": "users", "building": "site", "settings": "server",
}

# Old basic/flowchart/arrow "shapes" (they were icon cards) -> real draw.io shapes
LEGACY_BASIC = {
    "rect": "rounded=1;whiteSpace=wrap;html=1;",
    "circle": "ellipse;whiteSpace=wrap;html=1;",
    "triangle": "triangle;whiteSpace=wrap;html=1;",
    "cloud_outline": "ellipse;shape=cloud;whiteSpace=wrap;html=1;",
    "document": "shape=document;whiteSpace=wrap;html=1;boundedLbl=1;",
    "note": "shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;size=14;",
    "text": "text;html=1;align=center;verticalAlign=middle;whiteSpace=wrap;",
    "flow_process": "rounded=0;whiteSpace=wrap;html=1;",
    "flow_data": "shape=parallelogram;perimeter=parallelogramPerimeter;whiteSpace=wrap;html=1;fixedSize=1;",
    "flow_predefined": "shape=process;whiteSpace=wrap;html=1;backgroundOutline=1;",
    "flow_term": "rounded=1;whiteSpace=wrap;html=1;arcSize=50;",
    "flow_tree": "rhombus;whiteSpace=wrap;html=1;",
    "arrow_right": "shape=singleArrow;whiteSpace=wrap;html=1;",
    "arrow_left": "shape=singleArrow;direction=west;whiteSpace=wrap;html=1;",
    "arrow_up": "shape=singleArrow;direction=north;whiteSpace=wrap;html=1;",
    "arrow_down": "shape=singleArrow;direction=south;whiteSpace=wrap;html=1;",
    "arrow_double": "shape=doubleArrow;whiteSpace=wrap;html=1;",
    "arrow_sync": "shape=doubleArrow;whiteSpace=wrap;html=1;",
    "arrow_curve": "shape=singleArrow;whiteSpace=wrap;html=1;",
}

# React Flow handle -> draw.io connection point
HANDLE_POINTS = {"top": (0.5, 0), "bottom": (0.5, 1), "left": (0, 0.5), "right": (1, 0.5)}

CARD_W, CARD_H = 110, 90       # size of a node in the old editor
ICON_BOX_W, ICON_BOX_H = 64, 52  # stencils are fitted into this box, label goes below


class InvalidDiagram(ValueError):
    pass


def validate_xml(xml: str) -> str:
    """Accept only a well-formed draw.io document (<mxfile> or <mxGraphModel>); no DTDs/entities."""
    if not isinstance(xml, str) or not xml.strip():
        raise InvalidDiagram("empty diagram")
    if len(xml.encode("utf-8")) > MAX_XML_BYTES:
        raise InvalidDiagram("diagram is too large")
    try:
        root = SafeET.fromstring(xml)
    except Exception as e:  # defusedxml raises on DTD/entities as well as on malformed XML
        raise InvalidDiagram(f"invalid diagram XML: {type(e).__name__}")
    if root.tag not in ("mxfile", "mxGraphModel"):
        raise InvalidDiagram("not a draw.io document")
    return xml


def validate_preview(svg: str) -> str:
    """Preview images are shown only through <img> (scripts never run there); still require an SVG."""
    if len(svg.encode("utf-8")) > MAX_PREVIEW_BYTES:
        raise InvalidDiagram("preview is too large")
    head = svg.lstrip()[:400].lower()
    if not (head.startswith("<svg") or (head.startswith("<?xml") and "<svg" in head) or head.startswith("<!doctype svg")):
        raise InvalidDiagram("preview must be an SVG image")
    return svg


def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _safe_color(v: str | None) -> str | None:
    return v if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{3,8}", v) else None


def reactflow_to_mxfile(nodes: list | None, edges: list | None, name: str = "עמוד 1") -> str:
    """Convert a diagram of the old editor. Positions, labels, IP/VLAN/description, colors and links are kept."""
    nodes, edges = nodes or [], edges or []
    ids: dict[str, str] = {}
    cells: list[str] = []
    n = 2

    # Groups first so they are drawn behind the devices
    ordered = sorted(nodes, key=lambda nd: 0 if nd.get("type") == "group" else 1)
    for node in ordered:
        data = node.get("data") or {}
        pos = node.get("position") or {}
        x, y = _num(pos.get("x")), _num(pos.get("y"))
        cid = f"c{n}"
        n += 1
        ids[str(node.get("id"))] = cid
        label = str(data.get("label") or "")
        ip, vlan = str(data.get("ip") or ""), str(data.get("vlan") or "")
        desc = str(data.get("description") or "")
        color = _safe_color(data.get("color"))
        vlan_color = _safe_color(data.get("vlanColor")) if vlan else None

        if node.get("type") == "group":
            style = node.get("style") or {}
            measured = node.get("measured") or {}
            w = _num(style.get("width"), 0) or _num(measured.get("width"), 300) or 300
            h = _num(style.get("height"), 0) or _num(measured.get("height"), 200) or 200
            gc = color or "#1976d2"
            cells.append(cell_xml(
                "zone", cid, label or "קבוצה", x, y, ip, vlan, desc, w=w, h=h,
                extra_style=f"strokeColor={gc};fillColor={gc}22;fontColor={gc};opacity=100;"))
            continue

        icon = str(data.get("iconKey") or "")
        if icon in LEGACY_BASIC:
            fill = color if color and color.lower() != "#ffffff" else ("#fff2cc" if icon == "note" else "#ffffff")
            style = LEGACY_BASIC[icon] + (f"fillColor={fill};strokeColor={vlan_color or '#90a4ae'};" if icon != "text" else "")
            attrs = (f'label="{escape(label, quote=True)}" ip="{escape(ip, quote=True)}" vlan="{escape(vlan, quote=True)}" '
                     f'description="{escape(desc, quote=True)}" tooltip="{escape(desc, quote=True)}"')
            cells.append(f'<object id="{cid}" {attrs}><mxCell style="{escape(style, quote=True)}" vertex="1" parent="1">'
                         f'<mxGeometry x="{x:g}" y="{y + 20:g}" width="{CARD_W}" height="50" as="geometry"/></mxCell></object>')
            continue

        key = LEGACY_ICONS.get(icon, "server")
        _title, _style, dw, dh, _cat = SHAPES[key]
        scale = min(ICON_BOX_W / dw, ICON_BOX_H / dh, 1.0)
        w, h = round(dw * scale), round(dh * scale)
        extra = ""
        if vlan_color:
            extra += f"strokeColor={vlan_color};"
        text = escape(label)
        if ip:
            text += f'<br><font style="font-size:9px;color:#607d8b">{escape(ip)}</font>'
        cells.append(cell_xml(key, cid, text, x + (CARD_W - w) / 2, y + 4, ip, vlan, desc, w=w, h=h,
                              extra_style=extra + "fontSize=11;"))

    for i, edge in enumerate(edges):
        src, tgt = ids.get(str(edge.get("source"))), ids.get(str(edge.get("target")))
        if not src or not tgt:
            continue
        estyle = edge.get("style") or {}
        stroke = _safe_color(estyle.get("stroke")) or "#90a4ae"
        width = _num(estyle.get("strokeWidth"), 2) or 2
        style = f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=none;strokeColor={stroke};strokeWidth={width:g};"
        exit_p = HANDLE_POINTS.get(str(edge.get("sourceHandle") or ""))
        entry_p = HANDLE_POINTS.get(str(edge.get("targetHandle") or ""))
        if exit_p:
            style += f"exitX={exit_p[0]:g};exitY={exit_p[1]:g};exitDx=0;exitDy=0;"
        if entry_p:
            style += f"entryX={entry_p[0]:g};entryY={entry_p[1]:g};entryDx=0;entryDy=0;"
        label = escape(str(edge.get("label") or ""), quote=True)
        cells.append(f'<mxCell id="e{i + 1}" value="{label}" style="{style}" edge="1" parent="1" source="{src}" target="{tgt}">'
                     f'<mxGeometry relative="1" as="geometry"/></mxCell>')

    page_id = uuid.uuid4().hex[:12]
    return (f'<mxfile compressed="false"><diagram id="{page_id}" name="{escape(name, quote=True)}"><mxGraphModel grid="1" gridSize="10" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="0" pageScale="1"><root>'
            f'<mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(cells)}</root></mxGraphModel></diagram></mxfile>')
