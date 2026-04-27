import React, { useState } from 'react';
import { Box, Paper, Typography } from '@mui/material';
// We'll import subcomponents as we create them
import { KmsSidebar } from './KmsSidebar/KmsSidebar';
import { KmsArticleList } from './KmsArticleList/KmsArticleList';
import { KmsArticleEditor } from './KmsArticleEditor/KmsArticleEditor';
import { KmsArticleView } from './KmsArticleView/KmsArticleView';
import { KmsTrashDialog } from './KmsTrash/KmsTrashDialog';

interface Props {
    zone: 'personal' | 'general';
}

export function KmsLayout({ zone }: Props) {
    const [selectedFolderId, setSelectedFolderId] = useState<string | null>(null);
    const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);
    const [isEditing, setIsEditing] = useState<boolean>(false);
    const [isTrashOpen, setIsTrashOpen] = useState(false);
    
    // To trigger refresh from sidebar or editor
    const [refreshTrigger, setRefreshTrigger] = useState(0);

    const handleSelectFolder = (id: string | null) => {
        setSelectedFolderId(id);
        setSelectedArticleId(null);
        setIsEditing(false);
    };

    const handleSelectArticle = (id: string) => {
        setSelectedArticleId(id);
        setIsEditing(false);
    };

    const handleCreateArticle = () => {
        setSelectedArticleId(null);
        setIsEditing(true);
    };

    return (
        <Box sx={{ display: 'flex', gap: 2, flex: 1, overflow: 'hidden' }}>
            {/* Sidebar (Folders) */}
            <Paper sx={{ width: 280, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                <KmsSidebar 
                    zone={zone}
                    selectedFolderId={selectedFolderId}
                    onSelectFolder={handleSelectFolder}
                    refreshTrigger={refreshTrigger}
                    onRefreshTree={() => setRefreshTrigger(prev => prev + 1)}
                    onOpenTrash={() => setIsTrashOpen(true)}
                />
            </Paper>

            {/* Main Content Area */}
            <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                {isEditing ? (
                    <Paper sx={{ flex: 1, p: 2, overflowY: 'auto' }}>
                        <KmsArticleEditor 
                            zone={zone}
                            articleId={selectedArticleId}
                            folderId={selectedFolderId}
                            onSave={() => {
                                setIsEditing(false);
                                setRefreshTrigger(prev => prev + 1);
                            }}
                            onCancel={() => setIsEditing(false)}
                        />
                    </Paper>
                ) : selectedArticleId ? (
                    <Paper sx={{ flex: 1, p: 2, overflowY: 'auto' }}>
                        <KmsArticleView 
                            articleId={selectedArticleId}
                            zone={zone}
                            onEdit={() => setIsEditing(true)}
                            onDelete={() => {
                                setSelectedArticleId(null);
                                setRefreshTrigger(prev => prev + 1);
                            }}
                        />
                    </Paper>
                ) : (
                    <Paper sx={{ flex: 1, p: 2, overflowY: 'auto' }}>
                        <KmsArticleList 
                            zone={zone}
                            folderId={selectedFolderId}
                            refreshTrigger={refreshTrigger}
                            onSelectArticle={handleSelectArticle}
                            onCreateArticle={handleCreateArticle}
                        />
                    </Paper>
                )}
            </Box>

            <KmsTrashDialog 
                open={isTrashOpen} 
                onClose={() => {
                    setIsTrashOpen(false);
                    setRefreshTrigger(prev => prev + 1);
                }} 
            />
        </Box>
    );
}
