// @vitest-environment jsdom
import { describe, it, expect } from 'vitest';
import { prepareHtmlForEditor, renderArticleHtml, normalizeNbsp, blockDirection } from './articleHtml';

describe('blockDirection', () => {
    it('uses the share of Hebrew letters, not the first letter', () => {
        expect(blockDirection('VPN מוגדר לפי הנוהל')).toBe('rtl');
        expect(blockDirection('route add 192.168.3.0 -p')).toBe('ltr');
        expect(blockDirection('1234 - 5678')).toBeNull();
    });
});

describe('normalizeNbsp', () => {
    it('turns single nbsp into spaces but keeps runs and code', () => {
        expect(normalizeNbsp('<p>a&nbsp;b&nbsp;&nbsp;c</p><pre>x&nbsp;y</pre>'))
            .toBe('<p>a b&nbsp;&nbsp;c</p><pre>x&nbsp;y</pre>'); // serializers write U+00A0 back as &nbsp;
    });
});

describe('prepareHtmlForEditor', () => {
    it('converts Quill alignment/direction classes and code blocks', () => {
        const out = prepareHtmlForEditor('<p class="ql-align-right ql-direction-rtl">א</p><div class="ql-code-block-container"><div class="ql-code-block">l1</div><div class="ql-code-block">l2</div></div>');
        expect(out).toContain('style="text-align: right;"');
        expect(out).toContain('dir="rtl"');
        expect(out).toContain('<pre><code>l1\nl2</code></pre>');
    });

    it('unwraps quill-better-table markup', () => {
        const out = prepareHtmlForEditor('<div class="quill-better-table-wrapper"><table class="quill-better-table" style="width: 300px"><colgroup><col width="100"></colgroup><tbody><tr><td><p class="qlbt-cell-line">x</p></td></tr></tbody></table></div>');
        expect(out.replace(' style=""', '')).toBe('<table><tbody><tr><td><p>x</p></td></tr></tbody></table>');
    });

    it('wraps markup the editor cannot hold into HTML blocks', () => {
        const out = prepareHtmlForEditor('<p>ok</p><details><summary>s</summary>t</details><div style="border:1px solid red">box</div>');
        expect(out).toBe('<p>ok</p><div class="kb-html-block"><details><summary>s</summary>t</details></div><div class="kb-html-block"><div style="border:1px solid red">box</div></div>');
    });

    it('keeps editor-native constructs as they are', () => {
        const html = '<div class="kb-callout" data-variant="info"><p>i</p></div><ul data-type="taskList"><li data-type="taskItem" data-checked="true"><p>t</p></li></ul><hr>';
        expect(prepareHtmlForEditor(html)).toBe(html);
    });
});

describe('renderArticleHtml', () => {
    it('sets direction per block; list items and cells inherit', () => {
        const out = renderArticleHtml('<p>שלום עולם</p><p>Hello world</p><ul><li><p>פריט ראשון ברשימה</p></li><li><p>English item</p></li></ul>');
        expect(out).toContain('<p dir="rtl">שלום עולם</p>');
        expect(out).toContain('<p dir="ltr">Hello world</p>');
        expect(out).toContain('<ul dir="rtl">');
        expect(out).toContain('<li><p>English item</p></li>');
    });

    it('highlights code blocks with a known language and adds a copy button', () => {
        const out = renderArticleHtml('<pre><code class="language-powershell">Get-Service -Name x</code></pre>');
        expect(out).toContain('hljs-');
        expect(out).toContain('copy-code-btn');
        expect(out).toContain('dir="ltr"');
    });

    it('removes scripts and event handlers', () => {
        const out = renderArticleHtml('<p onclick="alert(1)">a</p><script>alert(1)</script><img src="x" onerror="alert(1)">');
        expect(out).not.toMatch(/onclick|onerror|<script/);
    });
});
