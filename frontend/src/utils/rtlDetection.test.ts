import { describe, it, expect } from 'vitest';
import { containsHebrew, detectTextDirection } from './rtlDetection';

describe('rtlDetection', () => {
    describe('containsHebrew', () => {
        it('should return true for Hebrew text', () => {
            expect(containsHebrew('שלום')).toBe(true);
            expect(containsHebrew('בדיקה 123')).toBe(true);
        });

        it('should return false for English-only text', () => {
            expect(containsHebrew('Hello')).toBe(false);
            expect(containsHebrew('123456')).toBe(false);
            expect(containsHebrew('!@#$%^&*()')).toBe(false);
        });

        it('should return true for mixed text containing Hebrew', () => {
            expect(containsHebrew('Hello שלום')).toBe(true);
        });
    });

    describe('detectTextDirection', () => {
        it('should return "rtl" for predominant Hebrew text', () => {
            expect(detectTextDirection('שלום לכולם')).toBe('rtl');
            expect(detectTextDirection('בדיקה של המערכת (System Test)')).toBe('rtl');
        });

        it('should return "ltr" for predominant English text', () => {
            expect(detectTextDirection('Hello world')).toBe('ltr');
            expect(detectTextDirection('System Check (בדיקה)')).toBe('ltr');
        });

        it('should return "ltr" for empty or neutral strings', () => {
            expect(detectTextDirection('')).toBe('ltr');
            expect(detectTextDirection('   ')).toBe('ltr');
            expect(detectTextDirection('12345')).toBe('ltr');
        });

        it('should handle special cases', () => {
            // Exactly 50/50 might fallback to LTR or RTL depending on implementation
            // Our current implementation: hebrewChars / totalChars > 0.5 ? 'rtl' : 'ltr'
            // "א a" -> 1 hebrew, 1 english. 1/2 = 0.5. Result: ltr
            expect(detectTextDirection('א a')).toBe('ltr');
            // "אא a" -> 2 hebrew, 1 english. 2/3 = 0.66. Result: rtl
            expect(detectTextDirection('אא a')).toBe('rtl');
        });
    });
});
