import React, { memo } from 'react';
import { NodeProps, NodeResizer } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Box, Typography } from '@mui/material';

const GroupNode = ({ data, selected, width, height }: NodeProps) => {
    const color = (data.color as string) || '#1976d2';
    
    return (
        <Box sx={{ width, height, minWidth: 200, minHeight: 150, position: 'relative' }}>
            {!data.readOnly && (
                <NodeResizer 
                    color={color} 
                    isVisible={selected} 
                    minWidth={200} 
                    minHeight={150} 
                />
            )}
            <Box
                className="custom-node-group"
                sx={{
                    width: '100%',
                    height: '100%',
                    border: '2px dashed',
                    borderColor: color,
                    bgcolor: `${color}15`, // ~8% opacity hex equivalent approx
                    borderRadius: 2,
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    right: 0,
                    bottom: 0,
                    zIndex: -1,
                    pointerEvents: 'none', // Allow clicking through the body if needed, but grab by border
                }}
            >
                {/* Header Label */}
                <Box
                    sx={{
                        position: 'absolute',
                        top: -14,
                        left: 16,
                        px: 1,
                        bgcolor: 'background.paper',
                        borderRadius: 1,
                        color: color,
                        pointerEvents: 'auto', // Allow clicking the label
                    }}
                >
                    <Typography variant="caption" fontWeight="bold">
                        {data.label as string || 'קבוצת VLAN'}
                    </Typography>
                </Box>
            </Box>
        </Box>
    );
};

export default memo(GroupNode);
