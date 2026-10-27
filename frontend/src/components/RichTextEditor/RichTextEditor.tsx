import React, { useEffect, useImperativeHandle, useMemo, forwardRef } from 'react';
import { EditorContent, useEditor } from '@tiptap/react';
import { Box } from '@mui/material';
import { buildExtensions } from './extensions';
import { EditorToolbar } from './EditorToolbar';
import { prepareHtmlForEditor } from '../../utils/articleHtml';
import '../../styles/article.css';
import './editor.css';

export interface RichTextEditorHandle {
    /** Insert a link to another article at the cursor (or on the selected text). */
    insertLink: (href: string, title: string) => void;
    /** Insert `text` as a link, replacing the current selection */
    insertLinkText: (href: string, text: string) => void;
    /** Currently selected plain text ('' when nothing is selected) */
    getSelectedText: () => string;
    /** Insert plain text at the cursor (e.g. a {field} of a mail template) */
    insertText: (text: string) => void;
    focus: () => void;
}

interface RichTextEditorProps {
    /** Initial HTML; the editor is uncontrolled afterwards (remount with a new `key` to reset). */
    value: string;
    onChange: (html: string) => void;
    placeholder?: string;
    uploadImage?: (file: File) => Promise<string>;
    onRequestWikiLink?: () => void;
    onRequestDiagramLink?: () => void;
    onError?: (message: string) => void;
    minHeight?: number;
    compact?: boolean;
}

/**
 * Article editor (portfolio KB and internal KMS) built on TipTap/ProseMirror.
 * Stores HTML; existing Quill-era content is converted on load by prepareHtmlForEditor.
 */
export const RichTextEditor = forwardRef<RichTextEditorHandle, RichTextEditorProps>(({
    value, onChange, placeholder, uploadImage, onRequestWikiLink, onRequestDiagramLink, onError, minHeight = 360, compact,
}, ref) => {
    const extensions = useMemo(() => buildExtensions({ placeholder, uploadImage, onError }),
        // eslint-disable-next-line react-hooks/exhaustive-deps
        []);

    const editor = useEditor({
        extensions,
        content: prepareHtmlForEditor(value),
        editorProps: { attributes: { class: 'smart-article-renderer kb-editor-content', dir: 'rtl', spellcheck: 'true' } },
        onUpdate: ({ editor: e }) => onChange(e.isEmpty ? '' : e.getHTML()),
        immediatelyRender: true,
    });

    useImperativeHandle(ref, () => ({
        insertLink: (href, title) => {
            if (!editor) return;
            const { empty } = editor.state.selection;
            if (empty) {
                editor.chain().focus().insertContent([
                    { type: 'text', text: title, marks: [{ type: 'link', attrs: { href } }] },
                    { type: 'text', text: ' ' },
                ]).run();
            } else {
                editor.chain().focus().setLink({ href }).run();
            }
        },
        insertLinkText: (href, text) => {
            if (!editor) return;
            editor.chain().focus().insertContent([
                { type: 'text', text, marks: [{ type: 'link', attrs: { href } }] },
                { type: 'text', text: ' ' },
            ]).run();
        },
        getSelectedText: () => {
            if (!editor) return '';
            const { from, to } = editor.state.selection;
            return editor.state.doc.textBetween(from, to, ' ');
        },
        insertText: (text) => { editor?.chain().focus().insertContent(text).run(); },
        focus: () => editor?.commands.focus(),
    }), [editor]);

    useEffect(() => () => editor?.destroy(), [editor]);

    // Dev builds expose the instance for end-to-end tests (window.__kbEditor)
    useEffect(() => {
        if (import.meta.env.DEV && editor) (window as unknown as { __kbEditor?: unknown }).__kbEditor = editor;
    }, [editor]);

    if (!editor) return null;
    return (
        <Box className="kb-editor" sx={{ '--kb-editor-min-height': `${minHeight}px` } as React.CSSProperties}>
            <EditorToolbar editor={editor} uploadImage={uploadImage} onRequestWikiLink={onRequestWikiLink} onRequestDiagramLink={onRequestDiagramLink} onError={onError} compact={compact} />
            <EditorContent editor={editor} className="kb-editor-scroll" />
        </Box>
    );
});
RichTextEditor.displayName = 'RichTextEditor';
