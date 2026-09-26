import { Extension, Node, mergeAttributes, type Editor } from '@tiptap/core';
import { Plugin, PluginKey, NodeSelection } from '@tiptap/pm/state';
import { Decoration, DecorationSet } from '@tiptap/pm/view';
import type { Node as PMNode } from '@tiptap/pm/model';
import { ReactNodeViewRenderer } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { TableKit } from '@tiptap/extension-table';
import TextAlign from '@tiptap/extension-text-align';
import Image from '@tiptap/extension-image';
import { TextStyleKit } from '@tiptap/extension-text-style';
import Highlight from '@tiptap/extension-highlight';
import Subscript from '@tiptap/extension-subscript';
import Superscript from '@tiptap/extension-superscript';
import CodeBlockLowlight from '@tiptap/extension-code-block-lowlight';
import { TaskList, TaskItem } from '@tiptap/extension-list';
import { Placeholder } from '@tiptap/extensions';
import { lowlight } from '../../utils/lowlight';
import { blockDirection, HTML_BLOCK_CLASS, sanitizeArticleHtml } from '../../utils/articleHtml';
import { HtmlBlockView } from './HtmlBlockView';

// ---------------------------------------------------------------------------
// Text direction
// ---------------------------------------------------------------------------

/** Blocks that carry their own direction; list items and table cells inherit from their list/table. */
const DIR_TYPES = ['paragraph', 'heading', 'blockquote', 'bulletList', 'orderedList', 'taskList', 'table', 'callout'];
const INHERITING_PARENTS = new Set(['listItem', 'taskItem', 'tableCell', 'tableHeader']);

declare module '@tiptap/core' {
    interface Commands<ReturnType> {
        textDirection: {
            /** 'rtl' | 'ltr' fixes the direction of the selected blocks, null returns them to automatic */
            setTextDirection: (dir: 'rtl' | 'ltr' | null) => ReturnType;
        };
        callout: {
            toggleCallout: (variant?: CalloutVariant) => ReturnType;
            setCalloutVariant: (variant: CalloutVariant) => ReturnType;
        };
        htmlBlock: {
            insertHtmlBlock: (html: string) => ReturnType;
        };
    }
}

const autoDirections = (doc: PMNode): DecorationSet => {
    const decorations: Decoration[] = [];
    doc.descendants((node, pos, parent) => {
        if (!DIR_TYPES.includes(node.type.name)) return true;
        if (parent && INHERITING_PARENTS.has(parent.type.name) && node.isTextblock) return true;
        if (node.attrs.dir) return true; // explicit direction is rendered as an attribute
        const dir = blockDirection(node.textContent);
        if (dir) decorations.push(Decoration.node(pos, pos + node.nodeSize, { dir }));
        return true;
    });
    return DecorationSet.create(doc, decorations);
};

/**
 * Per-block direction exactly like read mode (utils/articleHtml.renderArticleHtml): a block is RTL
 * when ≥30% of its letters are Hebrew. Automatic directions are editor decorations only, so saved
 * HTML stays clean; a direction chosen from the toolbar is stored as dir="rtl|ltr".
 */
export const TextDirection = Extension.create({
    name: 'textDirection',

    addGlobalAttributes() {
        return [{
            types: DIR_TYPES,
            attributes: {
                dir: {
                    default: null,
                    parseHTML: el => {
                        const d = (el.getAttribute('dir') || '').toLowerCase();
                        if (d === 'rtl' || d === 'ltr') return d;
                        return el.classList?.contains('ql-direction-rtl') ? 'rtl' : null;
                    },
                    renderHTML: attrs => (attrs.dir ? { dir: attrs.dir } : {}),
                },
            },
        }];
    },

    addCommands() {
        return {
            setTextDirection: (dir) => ({ tr, state, dispatch }) => {
                const { from, to } = state.selection;
                state.doc.nodesBetween(from, to, (node, pos, parent) => {
                    if (!DIR_TYPES.includes(node.type.name)) return true;
                    // Inside a list/table the container carries the direction
                    if (parent && INHERITING_PARENTS.has(parent.type.name) && node.isTextblock) return true;
                    tr.setNodeMarkup(pos, undefined, { ...node.attrs, dir });
                    return true;
                });
                if (dispatch) dispatch(tr);
                return true;
            },
        };
    },

    addProseMirrorPlugins() {
        const key = new PluginKey('autoTextDirection');
        return [new Plugin({
            key,
            state: {
                init: (_, { doc }) => autoDirections(doc),
                apply: (tr, old) => (tr.docChanged ? autoDirections(tr.doc) : old),
            },
            props: { decorations: state => key.getState(state) },
        })];
    },
});

// ---------------------------------------------------------------------------
// Callout ("important / warning" boxes)
// ---------------------------------------------------------------------------

export type CalloutVariant = 'info' | 'warning' | 'success' | 'danger';

export const Callout = Node.create({
    name: 'callout',
    group: 'block',
    content: 'block+',
    defining: true,

    addAttributes() {
        return {
            variant: {
                default: 'info',
                parseHTML: el => el.getAttribute('data-variant') || 'info',
                renderHTML: attrs => ({ 'data-variant': attrs.variant }),
            },
        };
    },

    parseHTML() {
        return [{ tag: 'div.kb-callout' }];
    },

    renderHTML({ HTMLAttributes }) {
        return ['div', mergeAttributes({ class: 'kb-callout' }, HTMLAttributes), 0];
    },

    addCommands() {
        return {
            toggleCallout: (variant = 'info') => ({ editor, commands }) => {
                if (editor.isActive('callout')) return commands.lift('callout');
                return commands.wrapIn('callout', { variant });
            },
            setCalloutVariant: (variant) => ({ commands }) => commands.updateAttributes('callout', { variant }),
        };
    },
});

// ---------------------------------------------------------------------------
// Raw HTML block
// ---------------------------------------------------------------------------

/**
 * Atomic block holding sanitized raw HTML (styled boxes, <details>, figures, nested tables,
 * pasted snippets). Stored as <div class="kb-html-block">…</div> and rendered natively in read
 * mode; edited through HtmlBlockDialog from its node view.
 */
export const HtmlBlock = Node.create({
    name: 'htmlBlock',
    group: 'block',
    atom: true,
    selectable: true,
    draggable: true,

    addAttributes() {
        return {
            html: {
                default: '',
                parseHTML: el => el.innerHTML,
                rendered: false,
            },
        };
    },

    parseHTML() {
        return [{ tag: `div.${HTML_BLOCK_CLASS}`, priority: 100 }];
    },

    renderHTML({ node }) {
        const dom = document.createElement('div');
        dom.className = HTML_BLOCK_CLASS;
        dom.innerHTML = sanitizeArticleHtml(node.attrs.html || '');
        return { dom };
    },

    addNodeView() {
        return ReactNodeViewRenderer(HtmlBlockView);
    },

    addCommands() {
        return {
            insertHtmlBlock: (html) => ({ commands, state }) => {
                const content = { type: this.name, attrs: { html } };
                // Never replace a selected node (e.g. an image that was just inserted)
                return state.selection instanceof NodeSelection
                    ? commands.insertContentAt(state.selection.to, content)
                    : commands.insertContent(content);
            },
        };
    },
});

// ---------------------------------------------------------------------------
// Image upload on paste / drop (no base64 blobs in articles)
// ---------------------------------------------------------------------------

export interface ImageUploadOptions {
    upload: ((file: File) => Promise<string>) | null;
    onError: (message: string) => void;
}

/** Insert an image and put the cursor after it, so the next insert does not replace it. */
export const insertImage = (editor: Editor, src: string, alt: string, pos?: number) => {
    const { selection } = editor.state;
    const at = pos ?? (selection instanceof NodeSelection ? selection.to : undefined);
    const chain = editor.chain().focus();
    (at !== undefined ? chain.insertContentAt(at, { type: 'image', attrs: { src, alt } }) : chain.setImage({ src, alt })).run();
    editor.commands.setTextSelection(editor.state.selection.to);
};

const imageFiles = (list: FileList | null | undefined) =>
    Array.from(list || []).filter(f => f.type.startsWith('image/'));

export const ImageUpload = Extension.create<ImageUploadOptions>({
    name: 'imageUpload',

    addOptions() {
        return { upload: null, onError: () => undefined };
    },

    addProseMirrorPlugins() {
        const { upload, onError } = this.options;
        const editor = this.editor;
        const insert = async (files: File[], pos?: number) => {
            if (!upload) return;
            for (const file of files) {
                try {
                    const src = await upload(file);
                    insertImage(editor, src, file.name, pos);
                } catch {
                    onError('שגיאה בהעלאת תמונה');
                }
            }
        };
        return [new Plugin({
            key: new PluginKey('imageUpload'),
            props: {
                handlePaste: (_view, event) => {
                    const files = imageFiles(event.clipboardData?.files);
                    // Keep HTML pastes (Word, web pages) as HTML; upload only pure image pastes
                    if (!files.length || event.clipboardData?.getData('text/html')) return false;
                    insert(files);
                    return true;
                },
                handleDrop: (view, event) => {
                    const files = imageFiles((event as DragEvent).dataTransfer?.files);
                    if (!files.length) return false;
                    const coords = view.posAtCoords({ left: event.clientX, top: event.clientY });
                    insert(files, coords?.pos);
                    return true;
                },
            },
        })];
    },
});

// ---------------------------------------------------------------------------
// Paste clean-up (MS Word / Outlook HTML)
// ---------------------------------------------------------------------------

const cleanPastedHtml = (html: string): string =>
    html
        .replace(/<!--[\s\S]*?-->/g, '')
        .replace(/<\/?o:p[^>]*>/gi, '')
        .replace(/<\/?(w|m|v):[^>]*>/gi, '')
        .replace(/\sclass="?Mso[^"\s>]*"?/gi, '')
        .replace(/mso-[a-z-]+:[^;"]+;?/gi, '');

/** Ctrl+Home / Ctrl+End jump to the document start/end (not handled natively in the editor). */
export const DocumentNavigation = Extension.create({
    name: 'documentNavigation',
    addKeyboardShortcuts() {
        return {
            'Mod-Home': () => this.editor.commands.focus('start'),
            'Mod-End': () => this.editor.commands.focus('end'),
        };
    },
});

export const PasteCleanup = Extension.create({
    name: 'pasteCleanup',
    addProseMirrorPlugins() {
        return [new Plugin({
            key: new PluginKey('pasteCleanup'),
            props: { transformPastedHTML: cleanPastedHtml },
        })];
    },
});

// ---------------------------------------------------------------------------

export interface EditorExtensionOptions {
    placeholder?: string;
    uploadImage?: (file: File) => Promise<string>;
    onError?: (message: string) => void;
}

export const buildExtensions = ({ placeholder, uploadImage, onError }: EditorExtensionOptions) => [
    StarterKit.configure({
        codeBlock: false, // replaced by CodeBlockLowlight
        heading: { levels: [1, 2, 3, 4] },
        link: { openOnClick: false, autolink: true, defaultProtocol: 'https' },
    }),
    CodeBlockLowlight.configure({ lowlight, defaultLanguage: null, HTMLAttributes: { dir: 'ltr' } }),
    TableKit.configure({ table: { resizable: true, cellMinWidth: 60 } }),
    TextAlign.configure({ types: ['heading', 'paragraph'] }),
    Image.configure({ allowBase64: true, resize: { enabled: true, alwaysPreserveAspectRatio: true, minWidth: 40, minHeight: 20 } }),
    TextStyleKit,
    Highlight.configure({ multicolor: true }),
    Subscript,
    Superscript,
    TaskList,
    TaskItem.configure({ nested: true }),
    Placeholder.configure({ placeholder: placeholder || 'התחילו לכתוב…' }),
    TextDirection,
    Callout,
    HtmlBlock,
    ImageUpload.configure({ upload: uploadImage || null, onError: onError || (() => undefined) }),
    PasteCleanup,
    DocumentNavigation,
];

export type { Editor };
