import React, { useMemo, useState } from 'react';
import { NodeViewWrapper, type ReactNodeViewProps } from '@tiptap/react';
import { Box, Chip, IconButton, Tooltip } from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import { HtmlBlockDialog } from '../HtmlBlock/HtmlBlockDialog';
import { renderArticleHtml } from '../../utils/articleHtml';

/** Editor view of an htmlBlock node: rendered preview + edit/remove controls. */
export const HtmlBlockView: React.FC<ReactNodeViewProps> = ({ node, updateAttributes, deleteNode, selected, editor }) => {
    const [open, setOpen] = useState(false);
    const html = (node.attrs.html as string) || '';
    const preview = useMemo(() => renderArticleHtml(html), [html]);
    const editable = editor.isEditable;

    return (
        <NodeViewWrapper
            className={`kb-html-block-view${selected ? ' is-selected' : ''}`}
            contentEditable={false}
            onDoubleClick={() => editable && setOpen(true)}
        >
            <Box className="kb-html-block-toolbar" data-drag-handle>
                <Chip size="small" label="HTML" variant="outlined" sx={{ height: 20, fontSize: 11 }} />
                {editable && (
                    <>
                        <Tooltip title="עריכת HTML">
                            <IconButton size="small" onClick={() => setOpen(true)}><EditIcon fontSize="inherit" /></IconButton>
                        </Tooltip>
                        <Tooltip title="מחיקת הבלוק">
                            <IconButton size="small" onClick={() => deleteNode()}><DeleteOutlineIcon fontSize="inherit" /></IconButton>
                        </Tooltip>
                    </>
                )}
            </Box>
            <div className="smart-article-renderer kb-html-block-preview" dangerouslySetInnerHTML={{ __html: preview }} />
            {open && (
                <HtmlBlockDialog
                    open
                    editing
                    initialHtml={html}
                    onClose={() => setOpen(false)}
                    onSave={value => { updateAttributes({ html: value }); setOpen(false); }}
                    onRemove={() => { setOpen(false); deleteNode(); }}
                />
            )}
        </NodeViewWrapper>
    );
};
