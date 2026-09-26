import React, { useState, useEffect, useRef, useMemo } from 'react';
import Lightbox from "yet-another-react-lightbox";
import Zoom from "yet-another-react-lightbox/plugins/zoom";
import Captions from "yet-another-react-lightbox/plugins/captions";
import "yet-another-react-lightbox/styles.css";
import "yet-another-react-lightbox/plugins/captions.css";
import '../styles/article.css';
import { renderArticleHtml } from '../utils/articleHtml';

interface SmartArticleRendererProps {
    content: string;
    className?: string;
}

const CHECK_ICON = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="M20 6L9 17l-5-5" stroke-linecap="round" stroke-linejoin="round"></path></svg>';

/**
 * Read-mode article view (KB and KMS): sanitized HTML with per-paragraph text direction,
 * styled tables/code blocks, copy buttons and an image lightbox. Styles: styles/article.css.
 */
export const SmartArticleRenderer: React.FC<SmartArticleRendererProps> = ({ content, className }) => {
    const containerRef = useRef<HTMLDivElement>(null);
    const [open, setOpen] = useState(false);
    const [index, setIndex] = useState(0);
    const [slides, setSlides] = useState<{ src: string; title?: string; description?: string }[]>([]);

    const processedContent = useMemo(() => renderArticleHtml(content), [content]);

    // Collect images for the lightbox after the HTML is in the DOM
    useEffect(() => {
        const root = containerRef.current;
        if (!root) return;
        const imgs = Array.from(root.querySelectorAll('img'));
        setSlides(imgs.map(img => ({ src: img.src, title: img.alt || '', description: img.getAttribute('title') || '' })));
    }, [processedContent]);

    // Event delegation: copy buttons and image zoom (no inline handlers in the HTML)
    useEffect(() => {
        const root = containerRef.current;
        if (!root) return;
        const onClick = (e: MouseEvent) => {
            const target = e.target as HTMLElement;
            const btn = target.closest('.copy-code-btn') as HTMLButtonElement | null;
            if (btn && root.contains(btn)) {
                e.preventDefault();
                const pre = btn.parentElement?.querySelector('pre');
                if (!pre) return;
                const original = btn.innerHTML;
                navigator.clipboard.writeText(pre.textContent || '').then(() => {
                    btn.innerHTML = CHECK_ICON;
                    btn.classList.add('copied');
                    window.setTimeout(() => {
                        btn.innerHTML = original;
                        btn.classList.remove('copied');
                    }, 2000);
                }).catch(err => console.error('Copy failed:', err));
                return;
            }
            if (target.tagName === 'IMG' && !target.closest('a')) {
                const imgs = Array.from(root.querySelectorAll('img'));
                const i = imgs.indexOf(target as HTMLImageElement);
                if (i >= 0) {
                    setIndex(i);
                    setOpen(true);
                }
            }
        };
        root.addEventListener('click', onClick);
        return () => root.removeEventListener('click', onClick);
    }, []);

    return (
        <>
            <div
                ref={containerRef}
                className={`smart-article-renderer ${className || ''}`}
                dangerouslySetInnerHTML={{ __html: processedContent }}
                role="article"
                aria-label="Article content"
            />

            <Lightbox
                open={open}
                close={() => setOpen(false)}
                index={index}
                slides={slides}
                on={{ view: ({ index: newIndex }) => setIndex(newIndex) }}
                plugins={[Zoom, Captions]}
                captions={{ descriptionTextAlign: 'center' }}
            />
        </>
    );
};
