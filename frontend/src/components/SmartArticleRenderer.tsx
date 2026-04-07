import React, { useState, useEffect, useRef, useMemo } from 'react';
import { containsHebrew } from '../utils/rtlDetection';
import Lightbox from "yet-another-react-lightbox";
import Zoom from "yet-another-react-lightbox/plugins/zoom";
import Captions from "yet-another-react-lightbox/plugins/captions";
import "yet-another-react-lightbox/styles.css";
import "yet-another-react-lightbox/plugins/captions.css";
import DOMPurify from 'dompurify';

interface SmartArticleRendererProps {
    content: string;
    className?: string;
}

export const SmartArticleRenderer: React.FC<SmartArticleRendererProps> = ({ content, className }) => {
    const containerRef = useRef<HTMLDivElement>(null);
    const [open, setOpen] = useState(false);
    const [index, setIndex] = useState(0);
    const [slides, setSlides] = useState<any[]>([]);

    // Process content BEFORE rendering to inject copy buttons into HTML
    const processedContent = useMemo(() => {
        if (!content) return '';

        const cleanHtml = DOMPurify.sanitize(content, {
            ADD_TAGS: ['img', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'pre', 'code', 'b', 'i', 'u', 'em', 'strong', 'a', 'p', 'div', 'span', 'br', 'hr', 'ul', 'ol', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote'],
            ADD_ATTR: ['class', 'style', 'dir', 'align', 'href', 'title', 'target', 'src', 'alt', 'width', 'height']
        });

        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = cleanHtml;

        // Add copy buttons to all PRE elements
        const pres = tempDiv.querySelectorAll('pre');
        console.log('[KB] Processing content, found PRE elements:', pres.length);

        pres.forEach((pre, idx) => {
            // Create wrapper
            const wrapper = document.createElement('div');
            wrapper.className = 'code-block-wrapper';
            wrapper.style.cssText = 'position:relative; margin:1.5rem 0;';

            // Create button
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'copy-code-btn';
            btn.setAttribute('onclick', `
                const pre = this.parentElement.querySelector('pre');
                const text = pre.textContent.replace(/^COPY\\s*/i, '').trim();
                navigator.clipboard.writeText(text).then(() => {
                    const icon = this.querySelector('svg');
                    const originalHTML = icon.innerHTML;
                    icon.innerHTML = '<path d="M20 6L9 17l-5-5" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>';
                    this.style.borderColor = '#00A8E8';
                    setTimeout(() => {
                        icon.innerHTML = originalHTML;
                        this.style.borderColor = 'rgba(255, 255, 255, 0.2)';
                    }, 2000);
                }).catch(err => {
                    console.error('Copy failed:', err);
                });
            `);
            btn.innerHTML = `
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                </svg>
            `;


            // Wrap PRE
            if (pre.parentNode) {
                pre.parentNode.insertBefore(wrapper, pre);
                wrapper.appendChild(pre);
                wrapper.appendChild(btn);
            }

            console.log(`[KB] Added wrapper and button to PRE #${idx}`);
        });

        return tempDiv.innerHTML;
    }, [content]);

    useEffect(() => {
        if (containerRef.current) {
            // Process the DOM nodes to apply RTL where necessary
            const processNode = (node: HTMLElement) => {
                // Skip code blocks - they should always be LTR
                if (node.tagName === 'PRE' || node.tagName === 'CODE' || node.closest('pre') || node.closest('code')) {
                    node.setAttribute('dir', 'ltr');
                    node.style.textAlign = 'left';
                    return;
                }

                // Only process direct text-containing blocks (p, h1-h6, li, div)
                const blockTags = ['P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'LI', 'DIV'];
                if (blockTags.includes(node.tagName) || (node.childNodes.length === 1 && node.childNodes[0].nodeType === Node.TEXT_NODE)) {
                    const text = node.textContent || '';
                    if (containsHebrew(text)) {
                        node.setAttribute('dir', 'rtl');
                        node.style.textAlign = 'right';
                    } else {
                        node.setAttribute('dir', 'ltr');
                        node.style.textAlign = 'left';
                    }
                }

                // Recurse for children if it's a container (like a div or list)
                if (node.tagName === 'DIV' || node.tagName === 'UL' || node.tagName === 'OL') {
                    Array.from(node.children).forEach(child => processNode(child as HTMLElement));
                }
            };

            // Start processing from root
            const children = Array.from(containerRef.current.children);
            children.forEach(child => processNode(child as HTMLElement));

            // Apply lang attributes for screen readers
            const updateLang = (node: HTMLElement) => {
                if (node.getAttribute('dir') === 'rtl') {
                    node.setAttribute('lang', 'he');
                } else if (node.getAttribute('dir') === 'ltr') {
                    node.setAttribute('lang', 'en');
                }
                Array.from(node.children).forEach(child => updateLang(child as HTMLElement));
            };
            children.forEach(child => updateLang(child as HTMLElement));

            // Perform maintenance after a small delay to ensure dangerouslySetInnerHTML is finished
            const timer = setTimeout(() => {
                if (!containerRef.current) return;

                // 1. Photos Maintenance
                try {
                    const imgs = containerRef.current.querySelectorAll('img');
                    const newSlides = Array.from(imgs).map(img => {
                        const i = img as HTMLImageElement;
                        return {
                            src: i.src,
                            title: i.alt || '',
                            description: i.getAttribute('title') || ''
                        };
                    });
                    setSlides(newSlides);

                    imgs.forEach((img, i) => {
                        const imgEl = img as HTMLElement;
                        imgEl.style.cssText = 'max-width:100% !important; height:auto !important; display:block !important; margin:2rem auto !important; border-radius:12px !important; cursor:zoom-in; transition:all 0.3s ease; box-shadow:0 4px 20px rgba(0,0,0,0.08); object-fit:contain;';

                        imgEl.onclick = (e) => {
                            e.preventDefault();
                            setIndex(i);
                            setOpen(true);
                        };
                    });
                } catch (e) {
                    console.error('Error processing images', e);
                }

                // 3. Tables Maintenance
                try {
                    const tables = containerRef.current.querySelectorAll('table');
                    tables.forEach(table => {
                        const tableEl = table as HTMLElement;
                        tableEl.setAttribute('dir', 'rtl');
                        tableEl.style.width = '100%';
                        tableEl.style.marginLeft = 'auto';
                        tableEl.style.marginRight = '0';
                        tableEl.style.display = 'table';
                    });
                } catch (e) {
                    console.error('Error processing tables', e);
                }
            }, 100);

            return () => clearTimeout(timer);
        }
    }, [content]);

    return (
        <>
            <div
                ref={containerRef}
                className={`smart-article-renderer ${className || ''}`}
                dangerouslySetInnerHTML={{ __html: processedContent }}
                role="article"
                aria-label="Article content"
                style={{
                    width: '100%',
                    wordWrap: 'break-word',
                    overflowWrap: 'break-word',
                    wordBreak: 'break-word',
                    whiteSpace: 'normal'
                }}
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
