"""«לוח הערות» colors (routers/company_notes.py, owner's rule 2026-10-09): only the site's green / yellow / red —
any other value (old notes, old clients) becomes the nearest; the default is yellow."""
from app.routers.company_notes import DEFAULT_NOTE_COLOR, NOTE_COLORS, note_color


def test_three_colors_only():
    assert set(NOTE_COLORS.values()) == {"#69F0AE", "#FFD54F", "#FF8A80"} and DEFAULT_NOTE_COLOR == "#FFD54F"
    assert note_color("green") == "#69F0AE" and note_color("#ff8a80") == "#FF8A80"
    assert note_color("#ccff90") == "#69F0AE" and note_color("#ff80ab") == "#FF8A80"           # old green / pink
    for old in ("#fff740", "#ffaa40", "#e1bee7", "#80deea", "#e0e0e0", "#ffffff", "", None, "javascript:x"):
        assert note_color(old) == "#FFD54F"
