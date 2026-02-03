/**
 * Detects if text contains Hebrew characters
 * Unicode range: U+0590 to U+05FF (Hebrew block)
 */
export const containsHebrew = (text: string): boolean => {
    return /[\u0590-\u05FF]/.test(text);
};

/**
 * Detects predominant text direction
 * Returns 'rtl' if >50% of chars are RTL (Hebrew)
 */
export const detectTextDirection = (text: string): 'ltr' | 'rtl' => {
    if (!text) return 'ltr';
    const hebrewChars = (text.match(/[\u0590-\u05FF]/g) || []).length;
    const totalChars = text.replace(/\s/g, '').length;
    if (totalChars === 0) return 'ltr';
    return hebrewChars / totalChars > 0.5 ? 'rtl' : 'ltr';
};
