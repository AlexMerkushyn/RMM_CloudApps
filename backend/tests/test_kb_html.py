"""Article HTML pipeline (sanitize + pasted images + &nbsp; normalization) shared by KB and KMS."""
import os

from app.utils.kb_html import prepare_article_html

PNG_1PX = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_inline_styles_and_quill_classes_survive():
    out = prepare_article_html('<p class="ql-align-right"><span style="color: rgb(230, 0, 0); font-size: 24px;">אדום</span></p>')
    assert 'class="ql-align-right"' in out
    assert "color: rgb(230, 0, 0)" in out and "font-size: 24px" in out


def test_dangerous_markup_removed():
    out = prepare_article_html(
        '<script>alert(1)</script><img src="x" onerror="alert(1)">'
        '<a href="javascript:alert(1)">a</a><a href="data:text/html,x">b</a>'
        '<div style="position:fixed;border:1px solid red">d</div>'
    )
    assert "script" not in out and "alert" not in out and "onerror" not in out
    assert "javascript:" not in out and "data:text" not in out
    assert "position" not in out and "border:1px solid red" in out


def test_better_table_attributes_kept():
    html = ('<table class="quill-better-table"><colgroup><col width="100"></colgroup><tbody><tr data-row="r1">'
            '<td data-row="r1" rowspan="1" colspan="2"><p class="qlbt-cell-line" data-row="r1" data-cell="c1">x</p></td></tr></tbody></table>')
    out = prepare_article_html(html)
    for attr in ('data-row="r1"', 'data-cell="c1"', 'colspan="2"', '<col width="100">'):
        assert attr in out


def test_pasted_base64_image_stored_as_file(tmp_path):
    out = prepare_article_html(f'<p><img src="data:image/png;base64,{PNG_1PX}"></p>', str(tmp_path))
    assert 'src="/static/pasted_' in out
    assert len(os.listdir(tmp_path)) == 1


def test_nbsp_normalized_outside_code():
    out = prepare_article_html("<p>שלום&nbsp;עולם&nbsp;&nbsp;כאן</p><pre>a&nbsp;b</pre>")
    assert "שלום עולם\xa0\xa0כאן" in out  # single -> space, double kept
    assert "<pre>a\xa0b</pre>" in out


def test_html_block_and_structure_tags_kept():
    out = prepare_article_html('<div class="kb-html-block"><details open><summary>ס</summary><p>t</p></details><hr></div>')
    assert out == '<div class="kb-html-block"><details open><summary>ס</summary><p>t</p></details><hr></div>'


def test_tiptap_constructs_survive():
    html = ('<ul data-type="taskList"><li data-type="taskItem" data-checked="true"><label><input type="checkbox" checked></label>'
            '<div><p>t</p></div></li></ul><div class="kb-callout" data-variant="warning"><p>w</p></div>'
            '<p><mark data-color="#fff3a3" style="background-color: #fff3a3">m</mark></p>'
            '<table><tbody><tr><th colspan="1" rowspan="1" data-colwidth="120"><p>h</p></th></tr></tbody></table>'
            '<pre dir="ltr"><code class="language-powershell">Get-Service</code></pre>')
    out = prepare_article_html(html)
    for part in ('data-type="taskList"', 'data-checked="true"', 'data-variant="warning"', 'data-color="#fff3a3"',
                 'data-colwidth="120"', 'class="language-powershell"', 'dir="ltr"'):
        assert part in out
    assert '<input' not in out  # checkbox inputs are not stored; read mode draws them from data-checked


def test_diagram_links_survive_sanitizing():
    html = ('<p>ראו <a href="/portfolio/1b2c3d4e-0000-0000-0000-000000000001/diagram?open='
            'aaaaaaaa-0000-0000-0000-000000000002">דיאגרמת הרשת</a></p>')
    assert prepare_article_html(html) == html
