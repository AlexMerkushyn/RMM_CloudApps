import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, ArticleSearchResult } from '../api/client';
import SearchIcon from '@mui/icons-material/Search';
import { CircularProgress } from '@mui/material';

export const GlobalSearch = () => {
    const navigate = useNavigate();
    const [searchTerm, setSearchTerm] = useState('');
    const [results, setResults] = useState<ArticleSearchResult[]>([]);
    const [loading, setLoading] = useState(false);
    const [showResults, setShowResults] = useState(false);
    const searchRef = useRef<HTMLDivElement>(null);

    // Close dropdown on click outside
    useEffect(() => {
        const handleClickOutside = (event: MouseEvent) => {
            if (searchRef.current && !searchRef.current.contains(event.target as Node)) {
                setShowResults(false);
            }
        };
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    // Debounced Search
    useEffect(() => {
        const timer = setTimeout(async () => {
            if (searchTerm.length > 1) {
                setLoading(true);
                try {
                    const data = await api.searchArticles(searchTerm);
                    setResults(data || []);
                    setShowResults(true);
                } catch (e) {
                    console.error(e);
                    setResults([]);
                } finally {
                    setLoading(false);
                }
            } else {
                setResults([]);
                setShowResults(false);
            }
        }, 500);

        return () => clearTimeout(timer);
    }, [searchTerm]);

    const handleSelect = (article: ArticleSearchResult) => {
        navigate(`/portfolio/${article.company_id}/kb?open=${article.id}`);
        setShowResults(false);
        setSearchTerm('');
    };

    return (
        <div ref={searchRef} style={{ position: 'relative', marginLeft: '16px', marginRight: '16px' }}>
            {/* Search Input Container */}
            <div style={{
                position: 'relative',
                display: 'flex',
                alignItems: 'center',
                backgroundColor: '#E1F5FE',
                border: '2px solid #B3E5FC',
                borderRadius: '8px',
                padding: '6px 12px',
                width: '320px',
                transition: 'all 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
                boxShadow: '0 2px 4px rgba(0, 168, 232, 0.1)'
            }}
                onMouseEnter={(e) => {
                    e.currentTarget.style.backgroundColor = '#FFFFFF';
                    e.currentTarget.style.borderColor = '#00A8E8';
                    e.currentTarget.style.boxShadow = '0 4px 12px rgba(0, 168, 232, 0.15)';
                }}
                onMouseLeave={(e) => {
                    e.currentTarget.style.backgroundColor = '#E1F5FE';
                    e.currentTarget.style.borderColor = '#B3E5FC';
                    e.currentTarget.style.boxShadow = '0 2px 4px rgba(0, 168, 232, 0.1)';
                }}
            >
                <SearchIcon style={{ color: '#00A8E8', marginLeft: '4px', fontSize: '20px' }} />

                <input
                    type="text"
                    placeholder="חיפוש במאגר מידע..."
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    onFocus={(e) => {
                        if (searchTerm.length > 1 && results.length > 0) setShowResults(true);
                        const parent = e.currentTarget.parentElement;
                        if (parent) {
                            parent.style.backgroundColor = '#FFFFFF';
                            parent.style.borderColor = '#00A8E8';
                            parent.style.boxShadow = '0 0 0 3px rgba(0, 168, 232, 0.1)';
                        }
                    }}
                    onBlur={(e) => {
                        const parent = e.currentTarget.parentElement;
                        if (parent && !parent.matches(':hover')) {
                            parent.style.backgroundColor = '#E1F5FE';
                            parent.style.borderColor = '#B3E5FC';
                            parent.style.boxShadow = '0 2px 4px rgba(0, 168, 232, 0.1)';
                        }
                    }}
                    style={{
                        flex: 1,
                        background: 'transparent',
                        border: 'none',
                        color: '#1A2332',
                        fontSize: '14px',
                        outline: 'none',
                        fontFamily: 'Rubik, inherit',
                        padding: '4px 8px',
                        fontWeight: 500
                    }}
                />

                {loading && <CircularProgress size={18} style={{ color: '#00A8E8', marginRight: '4px' }} />}
            </div>

            {/* Results Dropdown */}
            {showResults && (
                <div style={{
                    position: 'absolute',
                    top: '100%',
                    left: 0,
                    right: 0,
                    backgroundColor: '#ffffff',
                    borderRadius: '4px',
                    boxShadow: '0px 5px 5px -3px rgba(0,0,0,0.2), 0px 8px 10px 1px rgba(0,0,0,0.14), 0px 3px 14px 2px rgba(0,0,0,0.12)',
                    marginTop: '8px',
                    maxHeight: '400px',
                    overflowY: 'auto',
                    zIndex: 1300,
                    color: 'rgba(0, 0, 0, 0.87)'
                }}>
                    {results.length > 0 ? (
                        <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                            {results.map((article) => (
                                <li
                                    key={article.id}
                                    onClick={() => handleSelect(article)}
                                    style={{
                                        padding: '12px 16px',
                                        borderBottom: '1px solid #f0f0f0',
                                        cursor: 'pointer',
                                        display: 'flex',
                                        flexDirection: 'column',
                                        transition: 'background-color 0.1s'
                                    }}
                                    onMouseEnter={(e) => e.currentTarget.style.backgroundColor = 'rgba(0, 0, 0, 0.04)'}
                                    onMouseLeave={(e) => e.currentTarget.style.backgroundColor = 'transparent'}
                                >
                                    <span style={{ fontWeight: 500, fontSize: '1rem', marginBottom: '2px' }}>
                                        {article.title}
                                    </span>
                                    <span style={{ fontSize: '0.75rem', color: '#666' }}>
                                        {article.company_name}
                                    </span>
                                </li>
                            ))}
                        </ul>
                    ) : (
                        !loading && (
                            <div style={{ padding: '16px', textAlign: 'center', color: '#666' }}>
                                לא נמצאו תוצאות
                            </div>
                        )
                    )}
                </div>
            )}
        </div>
    );
};
