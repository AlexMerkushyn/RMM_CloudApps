import React, { useCallback, useEffect, useRef, useMemo } from 'react';
import {
    ReactFlow,
    Background,
    Controls,
    MiniMap,
    BackgroundVariant,
    useReactFlow,
    addEdge,
    Connection,
    Edge,
    Node,
    OnNodesChange,
    OnEdgesChange,
    applyNodeChanges,
    applyEdgeChanges,
    NodeChange,
    EdgeChange,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Box, Typography } from '@mui/material';
import dagre from 'dagre';
import { useSnackbar } from 'notistack';
import { useDiagramStore } from '../../store/diagramStore';
import InfrastructureNode from './nodes/InfrastructureNode';
import GroupNode from './nodes/GroupNode';
import { ShapeLibrary } from './ShapeLibrary';
import { PropertiesPanel } from './PropertiesPanel';
import { DiagramToolbar } from './DiagramToolbar';
import { api } from '../../api/client';

const nodeTypes = { infrastructure: InfrastructureNode, group: GroupNode };

// Auto-layout with Dagre
const dagreGraph = new dagre.graphlib.Graph();
dagreGraph.setDefaultEdgeLabel(() => ({}));

const getAutoLayout = (nodes: Node[], edges: Edge[]) => {
    dagreGraph.setGraph({ rankdir: 'TB', nodesep: 50, ranksep: 70 });
    nodes.forEach((n) => dagreGraph.setNode(n.id, { width: 120, height: 100 }));
    edges.forEach((e) => dagreGraph.setEdge(e.source, e.target));
    dagre.layout(dagreGraph);
    return nodes.map((n) => {
        const pos = dagreGraph.node(n.id);
        return { ...n, position: { x: pos.x - 60, y: pos.y - 50 } };
    });
};

interface InfraDiagramEditorProps {
    diagramId: string;
    diagramName: string;
}

const InfraDiagramEditorInner: React.FC<InfraDiagramEditorProps> = ({ diagramId, diagramName }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { screenToFlowPosition } = useReactFlow();
    const dragNodeDataRef = useRef<any>(null);
    const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const [selectedNode, setSelectedNode] = React.useState<Node | null>(null);

    const {
        nodes, edges,
        setNodes, setEdges,
        setViewport,
        pushHistory,
        loadDiagram,
        markClean,
        setIsSaving,
        isDirty,
        searchQuery,
    } = useDiagramStore();

    // Load diagram on mount
    useEffect(() => {
        api.getDiagram(diagramId).then((data) => {
            loadDiagram(data);
        }).catch(() => {
            enqueueSnackbar('שגיאה בטעינת הדיאגרמה', { variant: 'error' });
        });
    }, [diagramId, loadDiagram, enqueueSnackbar]);

    // Debounced auto-save
    const triggerAutoSave = useCallback(() => {
        if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
        saveTimerRef.current = setTimeout(() => {
            handleSave();
        }, 2000);
    }, []); // eslint-disable-line

    useEffect(() => {
        if (isDirty) triggerAutoSave();
    }, [isDirty, triggerAutoSave]);

    const handleSave = useCallback(async () => {
        const state = useDiagramStore.getState();
        setIsSaving(true);
        try {
            await api.updateDiagram(diagramId, {
                nodes: state.nodes,
                edges: state.edges,
                viewport: state.viewport,
            });
            markClean();
        } catch {
            enqueueSnackbar('שגיאה בשמירה', { variant: 'error' });
        } finally {
            setIsSaving(false);
        }
    }, [diagramId, markClean, setIsSaving, enqueueSnackbar]);

    // Node changes handler
    const onNodesChange: OnNodesChange = useCallback((changes: NodeChange[]) => {
        const isDrag = changes.some((c) => c.type === 'position' && c.dragging);
        if (!isDrag) {
            const hasSignificant = changes.some((c) => c.type === 'remove' || c.type === 'add');
            if (hasSignificant) pushHistory();
        }
        setNodes(applyNodeChanges(changes, useDiagramStore.getState().nodes));
    }, [setNodes, pushHistory]);

    const onEdgesChange: OnEdgesChange = useCallback((changes: EdgeChange[]) => {
        const removals = changes.filter((c) => c.type === 'remove');
        if (removals.length > 0) pushHistory();
        setEdges(applyEdgeChanges(changes, useDiagramStore.getState().edges));
    }, [setEdges, pushHistory]);

    const onConnect = useCallback((params: Connection) => {
        pushHistory();
        setEdges(addEdge({
            ...params,
            style: { strokeWidth: 2, stroke: '#90a4ae' },
            markerEnd: undefined,
        }, useDiagramStore.getState().edges));
    }, [setEdges, pushHistory]);

    const onNodeDragStop = useCallback((_: React.MouseEvent, node: Node) => {
        // Commit final position after drag
        setNodes(useDiagramStore.getState().nodes.map((n) =>
            n.id === node.id ? { ...n, position: node.position } : n
        ));
    }, [setNodes]);

    // Update label from inline editing
    const handleLabelChange = useCallback((nodeId: string, newLabel: string) => {
        setNodes(useDiagramStore.getState().nodes.map((n) =>
            n.id === nodeId ? { ...n, data: { ...n.data, label: newLabel } } : n
        ));
    }, [setNodes]);

    // Drag from sidebar
    const onDragStart = useCallback((e: React.DragEvent, shapeData: any) => {
        dragNodeDataRef.current = shapeData;
        e.dataTransfer.effectAllowed = 'move';
    }, []);

    const onDragOver = useCallback((e: React.DragEvent) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
    }, []);

    const onDrop = useCallback((e: React.DragEvent) => {
        e.preventDefault();
        const shapeData = dragNodeDataRef.current;
        if (!shapeData) return;

        const position = screenToFlowPosition({ x: e.clientX, y: e.clientY });
        const isGroup = shapeData.deviceType === 'vlan_group';
        const newNode: Node = {
            id: `node-${Date.now()}`,
            type: isGroup ? 'group' : 'infrastructure',
            position,
            data: {
                label: shapeData.label,
                iconKey: shapeData.iconKey,
                deviceType: shapeData.deviceType,
                color: shapeData.color || (isGroup ? '#1976d2' : '#ffffff'),
                ip: '',
                description: '',
                onChange: handleLabelChange,
            },
            ...(isGroup ? { style: { width: 300, height: 200, zIndex: -1 } } : {}),
        };
        pushHistory();
        setNodes([...useDiagramStore.getState().nodes, newNode]);
        dragNodeDataRef.current = null;
    }, [screenToFlowPosition, setNodes, pushHistory, handleLabelChange]);

    const onNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
        setSelectedNode(node);
    }, []);

    const onPaneClick = useCallback(() => {
        setSelectedNode(null);
    }, []);

    const handleAutoLayout = useCallback(() => {
        pushHistory();
        const layouted = getAutoLayout(useDiagramStore.getState().nodes, useDiagramStore.getState().edges);
        setNodes(layouted);
    }, [setNodes, pushHistory]);

    // Keyboard shortcuts
    useEffect(() => {
        const handle = (e: KeyboardEvent) => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'z' && !e.shiftKey) {
                e.preventDefault();
                useDiagramStore.getState().undo();
            }
            if ((e.ctrlKey || e.metaKey) && (e.key === 'y' || (e.key === 'z' && e.shiftKey))) {
                e.preventDefault();
                useDiagramStore.getState().redo();
            }
            if ((e.ctrlKey || e.metaKey) && e.key === 's') {
                e.preventDefault();
                handleSave();
            }
        };
        window.addEventListener('keydown', handle);
        return () => window.removeEventListener('keydown', handle);
    }, [handleSave]);

    // Sync onChange callback after nodes reload (so labels update correctly)
    // and apply search filtering styling
    const nodesWithCallbacks = useMemo(() => {
        const query = searchQuery ? searchQuery.toLowerCase() : '';
        
        return nodes.map((n) => {
            let isMatch = true;
            if (query && n.type !== 'group') {
                const { label, ip, vlan, deviceType, description } = n.data as any;
                isMatch = [label, ip, vlan, deviceType, description].some(val => 
                    val && String(val).toLowerCase().includes(query)
                );
            }

            return {
                ...n,
                data: { ...n.data, onChange: handleLabelChange },
                style: {
                    ...n.style,
                    opacity: isMatch ? 1 : 0.15,
                    pointerEvents: isMatch ? 'auto' : 'none',
                    transition: 'opacity 0.2s'
                } as any
            };
        });
    }, [nodes, handleLabelChange, searchQuery]);

    // Sync selected node state
    const syncedSelectedNode = useMemo(() => {
        if (!selectedNode) return null;
        return nodesWithCallbacks.find((n) => n.id === selectedNode.id) || null;
    }, [selectedNode, nodesWithCallbacks]);

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
            <DiagramToolbar
                diagramName={diagramName}
                onSave={handleSave}
                onAutoLayout={handleAutoLayout}
            />
            <Box sx={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
                <ShapeLibrary onDragStart={onDragStart} />

                <Box sx={{ 
                    flex: 1, position: 'relative', bgcolor: '#f9fafb',
                    // Highlighting selected edge in ReactFlow
                    '& .react-flow__edge.selected path': {
                        stroke: '#1976d2 !important',
                        strokeWidth: '4px !important',
                        filter: 'drop-shadow(0 0 4px rgba(25, 118, 210, 0.5))'
                    }
                }}>
                    <ReactFlow
                        nodes={nodesWithCallbacks}
                        edges={edges}
                        nodeTypes={nodeTypes}
                        onNodesChange={onNodesChange}
                        onEdgesChange={onEdgesChange}
                        onConnect={onConnect}
                        onNodeDragStop={onNodeDragStop}
                        onNodeClick={onNodeClick}
                        onPaneClick={onPaneClick}
                        onDragOver={onDragOver}
                        onDrop={onDrop}
                        onMoveEnd={(_, viewport) => setViewport(viewport)}
                        fitView
                        deleteKeyCode={['Backspace', 'Delete']}
                        panOnScroll
                        attributionPosition="bottom-right"
                    >
                        <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#d1d5db" />
                        <Controls />
                        <MiniMap nodeColor="#90caf9" nodeBorderRadius={2} />
                    </ReactFlow>

                    {nodes.length === 0 && (
                        <Box sx={{
                            position: 'absolute', top: '50%', left: '50%',
                            transform: 'translate(-50%, -50%)',
                            pointerEvents: 'none', textAlign: 'center', p: 3,
                            bgcolor: 'rgba(255,255,255,0.85)', borderRadius: 2,
                            border: '1px dashed #ccc'
                        }}>
                            <Typography variant="h6" color="text.secondary">הבד ריק</Typography>
                            <Typography variant="body2" color="text.disabled" mt={0.5}>
                                גרור רכיבים מהלוח השמאלי אל הבד
                            </Typography>
                        </Box>
                    )}
                </Box>

                <PropertiesPanel
                    node={syncedSelectedNode}
                    onClose={() => setSelectedNode(null)}
                />
            </Box>
        </Box>
    );
};

// Wrapper to reset store when switching diagrams
const InfraDiagramEditor: React.FC<InfraDiagramEditorProps> = (props) => (
    <InfraDiagramEditorInner key={props.diagramId} {...props} />
);

export default InfraDiagramEditor;
