import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
    ReactFlow,
    MiniMap,
    Controls,
    Background,
    useNodesState,
    useEdgesState,
    addEdge,
    Connection,
    Edge,
    Node,
    BackgroundVariant,
    useReactFlow,
    getNodesBounds,
    getViewportForBounds
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Box, Typography, Button, Paper, CircularProgress, Fab, TextField, Dialog, DialogTitle, DialogContent, DialogActions, FormControl, InputLabel, MenuItem, Select, ToggleButtonGroup, ToggleButton, IconButton, Divider } from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import DownloadIcon from '@mui/icons-material/Download';
import FormatListBulletedIcon from '@mui/icons-material/FormatListBulleted';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import CloudUploadIcon from '@mui/icons-material/CloudUpload';
import axios from 'axios';
import dagre from 'dagre';
import { useSnackbar } from 'notistack';
import { toPng, toSvg } from 'html-to-image';

import DeviceNode from './DeviceNode';
import DeviceSidebar from './DeviceSidebar';
import AddDeviceModal from './AddDeviceModal';

export interface TopologyMapProps {
    companyId: string;
}

const nodeTypes = {
    device: DeviceNode, // Register custom node
};

const dagreGraph = new dagre.graphlib.Graph();
dagreGraph.setDefaultEdgeLabel(() => ({}));

// Helper to sort IPv4 addresses
const ipToLong = (ip: string | undefined): number => {
    if (!ip || !ip.includes('.')) return 0;
    const parts = ip.split('.');
    if (parts.length !== 4) return 0;
    return parts.reduce((acc, octet) => (acc << 8) + parseInt(octet, 10), 0) >>> 0;
};

// Layout algorithm to organize nodes automatically
const getLayoutedElements = (nodes: Node[], edges: Edge[], direction = 'TB') => {
    const isHorizontal = direction === 'LR';
    dagreGraph.setGraph({ rankdir: direction, nodesep: 30, ranksep: 50 });

    // Step 1: Identity Gateway/Central Nodes
    // Simple heuristic: nodes that are sources for many edges or have .1/.254 IPs
    const gatewayNodeIds = new Set<string>();
    const childNodeIds = new Set<string>();

    edges.forEach(edge => {
        gatewayNodeIds.add(edge.source);
        childNodeIds.add(edge.target);
    });

    // Actually, for a star topology, the "gateway" is the one that's a source for almost everyone
    // If we have 1 source and 50 targets, it's a star.
    const sourceRecall: Record<string, number> = {};
    edges.forEach(e => {
        sourceRecall[e.source] = (sourceRecall[e.source] || 0) + 1;
    });

    const isStarTopology = Object.keys(sourceRecall).length === 1 && nodes.length > 5;
    const mainGatewayId = isStarTopology ? Object.keys(sourceRecall)[0] : null;

    if (isStarTopology && mainGatewayId) {
        // Custom Grid/Cloud layout for Star topologies
        const gatewayNode = nodes.find(n => n.id === mainGatewayId);
        const otherNodes = nodes
            .filter(n => n.id !== mainGatewayId)
            .sort((a, b) => ipToLong(a.data.ip as string) - ipToLong(b.data.ip as string));

        const nodeWidth = 100;
        const nodeHeight = 80;
        const paddingX = 15;
        const paddingY = 30;

        // Arrange gateway at top center
        const columns = Math.max(8, Math.ceil(Math.sqrt(otherNodes.length * 3)));
        const gridWidth = columns * (nodeWidth + paddingX);

        const newNodes = nodes.map(node => {
            if (node.id === mainGatewayId) {
                return {
                    ...node,
                    position: { x: (gridWidth / 2) - (nodeWidth / 2), y: 0 }
                };
            }

            const index = otherNodes.findIndex(n => n.id === node.id);
            const row = Math.floor(index / columns);
            const col = index % columns;

            return {
                ...node,
                position: {
                    x: col * (nodeWidth + paddingX),
                    y: (row + 1) * (nodeHeight + paddingY)
                }
            };
        });

        return { nodes: newNodes, edges };
    }

    // Default Dagre layout for non-star or small topologies
    nodes.forEach((node) => {
        dagreGraph.setNode(node.id, { width: 100, height: 80 });
    });

    edges.forEach((edge) => {
        dagreGraph.setEdge(edge.source, edge.target);
    });

    dagre.layout(dagreGraph);

    const newNodes = nodes.map((node) => {
        const nodeWithPosition = dagreGraph.node(node.id);
        const newNode = {
            ...node,
            position: {
                x: nodeWithPosition.x - 100 / 2,
                y: nodeWithPosition.y - 80 / 2,
            },
        };
        return newNode;
    });

    return { nodes: newNodes, edges };
};

const TopologyMap: React.FC<TopologyMapProps> = ({ companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [nodes, setNodes, onNodesChange] = useNodesState([]);
    const [edges, setEdges, onEdgesChange] = useEdgesState([]);
    const [loading, setLoading] = useState(true);
    const [uploading, setUploading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [vlanColorsMap, setVlanColorsMap] = useState<Record<string, string>>({});
    const [searchQuery, setSearchQuery] = useState('');
    const [viewMode, setViewMode] = useState<'logical' | 'diagram'>('logical');

    // Sidebar State
    const [selectedDevice, setSelectedDevice] = useState<any | null>(null);
    const [sidebarOpen, setSidebarOpen] = useState(false);
    const [addModalOpen, setAddModalOpen] = useState(false);

    // Edge Edit State
    const [selectedEdge, setSelectedEdge] = useState<Edge | null>(null);
    const [edgeModalOpen, setEdgeModalOpen] = useState(false);
    const [editLinkType, setEditLinkType] = useState('');

    // Multi-selection state
    const [selectedNodeIds, setSelectedNodeIds] = useState<string[]>([]);
    const [bulkEditOpen, setBulkEditOpen] = useState(false);
    const [bulkTargetId, setBulkTargetId] = useState<string | null>(null);

    const onSelectionChange = useCallback(({ nodes }: { nodes: Node[] }) => {
        setSelectedNodeIds(nodes.map((n) => n.id));
    }, []);

    const handleBulkDelete = useCallback(async () => {
        if (selectedNodeIds.length === 0) return;
        if (!window.confirm(`Are you sure you want to delete ${selectedNodeIds.length} devices?`)) return;

        try {
            await axios.post(`http://localhost:8005/api/topology/company/${companyId}/devices/bulk-delete`, {
                device_ids: selectedNodeIds.map(id => parseInt(id))
            });

            // Remove from local state
            setNodes((nds) => nds.filter((n) => !selectedNodeIds.includes(n.id)));
            setEdges((eds) => eds.filter((e) => !selectedNodeIds.includes(e.source) && !selectedNodeIds.includes(e.target)));
            setSelectedNodeIds([]);
        } catch (err) {
            console.error("Error bulk deleting:", err);
            alert("Failed to delete devices");
        }
    }, [selectedNodeIds, setNodes, setEdges, companyId]);

    const fetchTopology = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            const response = await axios.get(`http://localhost:8005/api/topology/company/${companyId}`);
            const data = response.data;

            if (!data || !data.devices) {
                setLoading(false);
                return;
            }

            const vColors: Record<string, string> = {};
            if (data.vlan_colors) {
                data.vlan_colors.forEach((vc: any) => {
                    vColors[vc.vlan_name] = vc.color;
                });
            }
            setVlanColorsMap(vColors);

            let hasSavedPositions = false;

            // Map DB devices to React Flow Nodes
            const initialNodes: Node[] = data.devices.map((device: any) => {
                if (device.position_x !== null && device.position_y !== null) {
                    hasSavedPositions = true;
                }
                return {
                    id: device.id.toString(),
                    type: 'device',
                    data: {
                        id: device.id,
                        ip: device.ip_address,
                        mac: device.mac_address,
                        name: device.display_name,
                        type: device.device_type,
                        vendor: device.vendor,
                        vlan: device.vlan,
                        vlanColorOverride: vColors[device.vlan] || undefined,
                        viewMode: viewMode,
                        isGateway: device.is_gateway === 1 || device.is_gateway === true
                    },
                    position: {
                        x: device.position_x !== null ? device.position_x : 0,
                        y: device.position_y !== null ? device.position_y : 0
                    },
                };
            });

            // Map DB links to React Flow Edges
            const ipToIdMap: Record<string, string> = {};
            data.devices.forEach((d: any) => {
                if (d.ip_address) ipToIdMap[d.ip_address] = d.id.toString();
                // Map the node ID to itself so manual links (saved as IDs) resolve correctly
                ipToIdMap[d.id.toString()] = d.id.toString();
            });

            const initialEdges: Edge[] = [];
            data.links.forEach((link: any, index: number) => {
                const srcId = ipToIdMap[link.source_ip];
                const tgtId = ipToIdMap[link.target_ip];

                if (srcId && tgtId) {
                    const lType = (link.link_type || 'physical').toLowerCase();
                    const isWireless = lType.includes('wireless') || lType.includes('wifi');
                    const isVirtual = lType.includes('virtual');
                    const isActive = lType.includes('active') || lType.includes('monitor');

                    initialEdges.push({
                        id: `e${link.id}`, // Use explicit database ID prefixed with e for edge uniqueness
                        source: srcId,
                        target: tgtId,
                        animated: isActive,
                        style: {
                            strokeDasharray: (isWireless || isVirtual) ? '5 5' : 'none',
                            strokeWidth: 2,
                            stroke: '#b1b1b7',
                        },
                        interactionWidth: 40,
                        data: { dbId: link.id, linkType: link.link_type } // Store database ID here to use for deletion
                    });
                }
            });

            // If we have no saved positions, run auto-layout on initial load
            if (!hasSavedPositions && initialNodes.length > 0) {
                const { nodes: layoutedNodes, edges: layoutedEdges } = getLayoutedElements(
                    initialNodes,
                    initialEdges,
                    'TB'
                );
                setNodes(layoutedNodes);
                setEdges(layoutedEdges);
            } else {
                setNodes(initialNodes);
                setEdges(initialEdges);
            }

        } catch (err: any) {
            if (err.response?.status === 404) {
                // No topology found yet, this is fine
            } else {
                setError(err.message || 'Failed to load topology');
            }
        } finally {
            setLoading(false);
        }
    }, [companyId, setNodes, setEdges, viewMode]);

    useEffect(() => {
        if (companyId) {
            fetchTopology();
        }
    }, [companyId, fetchTopology]);

    // Apply search filter
    useEffect(() => {
        setNodes((nds) => nds.map((n) => {
            if (!searchQuery) {
                return { ...n, style: { ...n.style, opacity: 1, pointerEvents: 'auto' } };
            }
            const query = searchQuery.toLowerCase();
            const { name, ip, vlan, mac, type } = n.data;
            const isMatch = [name, ip, vlan, mac, type].some(val =>
                val && String(val).toLowerCase().includes(query)
            );
            return {
                ...n,
                style: {
                    ...n.style,
                    opacity: isMatch ? 1 : 0.15,
                    pointerEvents: isMatch ? 'auto' : 'none',
                    transition: 'opacity 0.2s'
                }
            };
        }));
    }, [searchQuery, setNodes]);

    // Apply View Mode
    useEffect(() => {
        setNodes((nds) => nds.map((n) => ({
            ...n,
            data: { ...n.data, viewMode }
        })));
    }, [viewMode, setNodes]);

    const handleExportPng = () => {
        const flowElement = document.querySelector('.react-flow__viewport') as HTMLElement;
        if (!flowElement) return;
        toPng(flowElement, { backgroundColor: '#ffffff' }).then((dataUrl) => {
            const a = document.createElement('a');
            a.setAttribute('download', 'network_topology.png');
            a.setAttribute('href', dataUrl);
            a.click();
        }).catch((err) => {
            console.error('Failed to export PNG', err);
            enqueueSnackbar('Export failed', { variant: 'error' });
        });
    };

    const handleExportSvg = () => {
        const flowElement = document.querySelector('.react-flow__viewport') as HTMLElement;
        if (!flowElement) return;
        toSvg(flowElement, { backgroundColor: '#ffffff' }).then((dataUrl) => {
            const a = document.createElement('a');
            a.setAttribute('download', 'network_topology.svg');
            a.setAttribute('href', dataUrl);
            a.click();
        }).catch((err) => {
            console.error('Failed to export SVG', err);
            enqueueSnackbar('Export failed', { variant: 'error' });
        });
    };

    const handleClearTopology = async () => {
        if (!window.confirm("Are you sure you want to delete all topology data? This cannot be undone.")) return;

        setLoading(true);
        try {
            await axios.delete(`http://localhost:8005/api/topology/company/${companyId}/clear`);
            enqueueSnackbar('Topology cleared successfully', { variant: 'success' });
            fetchTopology();
        } catch (error) {
            console.error("Failed to clear topology", error);
            enqueueSnackbar('Failed to clear topology', { variant: 'error' });
            setLoading(false);
        }
    };

    const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
        const files = event.target.files;
        if (!files || files.length === 0) return;

        setUploading(true);
        let successCount = 0;
        let lastError = null;

        for (let i = 0; i < files.length; i++) {
            const file = files[i];
            try {
                const formData = new FormData();
                formData.append('file', file);

                await axios.post(`http://localhost:8005/api/topology/company/${companyId}/upload_file`, formData, {
                    headers: { 'Content-Type': 'multipart/form-data' }
                });
                successCount++;
            } catch (uploadError: any) {
                console.error(`Upload error for ${file.name}:`, uploadError);
                lastError = uploadError;
            }
        }

        if (successCount > 0) {
            enqueueSnackbar(`Successfully uploaded ${successCount} file(s)!`, { variant: 'success' });
            fetchTopology(); // Refresh the map
        }

        if (lastError) {
            let errorMessage = 'Failed to parse or upload one or more files';
            if (lastError.response && lastError.response.data && lastError.response.data.detail) {
                errorMessage = typeof lastError.response.data.detail === 'string'
                    ? lastError.response.data.detail
                    : JSON.stringify(lastError.response.data.detail);
            } else if (lastError.message) {
                errorMessage = lastError.message;
            }
            enqueueSnackbar(errorMessage, { variant: 'error' });
        }

        setUploading(false);
        if (event.target) event.target.value = '';
    };

    const onConnect = useCallback(
        async (params: Edge | Connection) => {
            if (!params.source || !params.target) return;

            const startNode = nodes.find(n => n.id === params.source);
            const endNode = nodes.find(n => n.id === params.target);

            if (startNode && endNode) {
                try {
                    const response = await axios.post(`http://localhost:8005/api/topology/link?company_id=${companyId}`, {
                        source_ip: startNode.id,
                        target_ip: endNode.id,
                        link_type: 'physical'
                    });
                    enqueueSnackbar('Link created', { variant: 'success' });
                    // Store the dbId in the new edge
                    setEdges((eds) => addEdge({
                        ...params,
                        id: `e${response.data.id}`,
                        animated: false,
                        style: { strokeWidth: 2, stroke: '#b1b1b7' },
                        interactionWidth: 40,
                        data: { dbId: response.data.id, linkType: 'physical' }
                    } as Edge, eds));
                } catch (e) {
                    console.error('Failed to create link', e);
                    enqueueSnackbar('Failed to save link to DB', { variant: 'error' });
                    return; // Stop execution to prevent ghost visual edge
                }
            }
        },
        [nodes, setEdges, enqueueSnackbar, companyId]
    );

    const onEdgesDelete = useCallback(
        async (edgesToDelete: Edge[]) => {
            for (const edge of edgesToDelete) {
                if (edge.data?.dbId) {
                    try {
                        await axios.delete(`http://localhost:8005/api/topology/link/${edge.data.dbId}`);
                        enqueueSnackbar('Link deleted', { variant: 'success' });
                    } catch (e) {
                        console.error('Failed to delete link', e);
                        enqueueSnackbar('Failed to delete link from DB', { variant: 'error' });
                    }
                }
            }
        },
        [enqueueSnackbar]
    );

    const onNodeClick = (event: React.MouseEvent, node: Node) => {
        setSelectedDevice(node);
        setSidebarOpen(true);
    };

    const onEdgeClick = (event: React.MouseEvent, edge: Edge) => {
        setSelectedEdge(edge);
        setEditLinkType(edge.data?.linkType || 'physical');
        setEdgeModalOpen(true);
    };

    const handleSaveEdge = async () => {
        if (!selectedEdge || !selectedEdge.data?.dbId) return;
        try {
            await axios.patch(`http://localhost:8005/api/topology/link/${selectedEdge.data.dbId}`, {
                link_type: editLinkType
            });
            enqueueSnackbar('Link updated', { variant: 'success' });

            const lType = editLinkType.toLowerCase();
            const isWireless = lType.includes('wireless') || lType.includes('wifi');
            const isVirtual = lType.includes('virtual');
            const isActive = lType.includes('active') || lType.includes('monitor');

            setEdges((eds) => eds.map((e) => {
                if (e.id === selectedEdge.id) {
                    return {
                        ...e,
                        animated: isActive,
                        style: {
                            strokeDasharray: (isWireless || isVirtual) ? '5 5' : 'none',
                            strokeWidth: 2,
                            stroke: '#b1b1b7',
                        },
                        data: { ...e.data, linkType: editLinkType }
                    };
                }
                return e;
            }));
            setEdgeModalOpen(false);
        } catch (err) {
            console.error(err);
            enqueueSnackbar('Failed to update link', { variant: 'error' });
        }
    };

    const handleDeviceUpdate = async (updatedDeviceParams: any, newlySavedColor?: { vlan_name: string, color: string }) => {
        if (updatedDeviceParams._deleted) {
            setNodes((nds) => nds.filter((n) => n.id !== updatedDeviceParams.id));
            setEdges((eds) => eds.filter((e) => e.source !== updatedDeviceParams.id && e.target !== updatedDeviceParams.id));
            return;
        }

        let updatedVlanColorsMap = { ...vlanColorsMap };
        if (newlySavedColor) {
            updatedVlanColorsMap[newlySavedColor.vlan_name] = newlySavedColor.color;
            setVlanColorsMap(updatedVlanColorsMap);
        }

        // Optimistically update UI node list
        setNodes((nds) =>
            nds.map((n) => {
                if (n.id === updatedDeviceParams.id) {
                    return {
                        ...n,
                        data: {
                            ...n.data,
                            name: updatedDeviceParams.data.name,
                            type: updatedDeviceParams.data.type,
                            ip: updatedDeviceParams.data.ip,
                            mac: updatedDeviceParams.data.mac,
                            vendor: updatedDeviceParams.data.vendor,
                            vlan: updatedDeviceParams.data.vlan,
                            vlanColorOverride: updatedDeviceParams.data.vlanColorOverride || updatedVlanColorsMap[updatedDeviceParams.data.vlan]
                        }
                    }
                } else if (newlySavedColor && n.data.vlan === newlySavedColor.vlan_name) {
                    // Update any other nodes that share this VLAN
                    return {
                        ...n,
                        data: {
                            ...n.data,
                            vlanColorOverride: newlySavedColor.color
                        }
                    }
                }
                return n;
            })
        );
    };

    const handleNewDeviceAdded = (newDevice: any) => {
        const newNode: Node = {
            id: newDevice.id.toString(),
            type: 'device',
            data: {
                id: newDevice.id,
                ip: newDevice.ip_address,
                mac: newDevice.mac_address,
                name: newDevice.display_name,
                type: newDevice.device_type,
                vendor: newDevice.vendor,
                vlan: newDevice.vlan,
                vlanColorOverride: vlanColorsMap[newDevice.vlan] || undefined,
                viewMode: viewMode
            },
            position: { x: Math.random() * 200, y: Math.random() * 200 },
        };
        setNodes((nds) => [...nds, newNode]);
    };

    const { fitView } = useReactFlow();

    const onLayoutRefresh = useCallback(() => {
        const { nodes: layoutedNodes, edges: layoutedEdges } = getLayoutedElements(
            nodes,
            edges,
            'TB'
        );
        setNodes([...layoutedNodes]);
        setEdges([...layoutedEdges]);
        // Use timeout to ensure nodes are rendered before fitting
        setTimeout(() => fitView({ duration: 800 }), 50);
    }, [nodes, edges, setNodes, setEdges, fitView]);

    const [bulkUpdateData, setBulkUpdateData] = useState({
        device_type: '',
        vendor: '',
        vlan: ''
    });

    const handleBulkUpdate = async () => {
        try {
            const updatePayload: any = {};
            if (bulkUpdateData.device_type) updatePayload.device_type = bulkUpdateData.device_type;
            if (bulkUpdateData.vendor) updatePayload.vendor = bulkUpdateData.vendor;
            if (bulkUpdateData.vlan) updatePayload.vlan = bulkUpdateData.vlan;

            if (Object.keys(updatePayload).length === 0) return;
            setLoading(true);

            await axios.patch(`http://localhost:8005/api/topology/company/${companyId}/devices/bulk-update`, {
                device_ids: selectedNodeIds.map(id => parseInt(id)),
                update_data: updatePayload
            });

            // Update local state
            setNodes((nds) => nds.map((node) => {
                if (selectedNodeIds.includes(node.id)) {
                    return {
                        ...node,
                        data: {
                            ...node.data,
                            ...updatePayload
                        }
                    };
                }
                return node;
            }));

            setBulkEditOpen(false);
            setBulkUpdateData({ device_type: '', vendor: '', vlan: '' });
            setSelectedNodeIds([]);
        } catch (err) {
            console.error("Error bulk updating:", err);
            alert("Failed to update devices");
        } finally {
            setLoading(false);
        }
    };
    const onNodeDragStop = useCallback(
        async (event: React.MouseEvent, node: Node) => {
            try {
                await axios.patch(`http://localhost:8005/api/topology/device/${node.id}`, {
                    position_x: Math.round(node.position.x),
                    position_y: Math.round(node.position.y)
                });
            } catch (err) {
                console.error("Failed to save node position", err);
                enqueueSnackbar('Failed to save layout position', { variant: 'error' });
            }
        },
        [enqueueSnackbar]
    );

    if (loading) return <Box display="flex" justifyContent="center" p={5}><CircularProgress /></Box>;
    if (error) return <Typography color="error">{error}</Typography>;

    return (
        <Box sx={{ width: '100%', height: '700px', border: '1px solid #ddd', borderRadius: 2, overflow: 'hidden', position: 'relative' }}>
            <ReactFlow
                nodes={nodes}
                edges={edges}
                onNodesChange={onNodesChange}
                onEdgesChange={onEdgesChange}
                onEdgesDelete={onEdgesDelete}
                onConnect={onConnect}
                nodeTypes={nodeTypes}
                onNodeClick={onNodeClick}
                onEdgeClick={onEdgeClick}
                onSelectionChange={onSelectionChange}
                onNodeDragStop={onNodeDragStop}
                deleteKeyCode={['Backspace', 'Delete']}
                selectionOnDrag={true}
                selectionMode={['drag'] as any}
                panOnScroll
                selectionKeyCode="Shift"
                fitView
                attributionPosition="bottom-right"
            >
                <MiniMap nodeStrokeColor="#4CAF50" nodeColor="#e8f5e9" nodeBorderRadius={2} />
                <Controls />
                <Background variant={BackgroundVariant.Dots} gap={12} size={1} />
            </ReactFlow>

            {selectedNodeIds.length > 1 && (
                <Paper
                    elevation={10}
                    sx={{
                        position: 'absolute',
                        bottom: 20,
                        left: '50%',
                        transform: 'translateX(-50%)',
                        zIndex: 100,
                        p: 1.5,
                        display: 'flex',
                        alignItems: 'center',
                        gap: 2,
                        borderRadius: 3,
                        backgroundColor: 'rgba(33, 33, 33, 0.9)',
                        color: 'white',
                        border: '1px solid rgba(255,255,255,0.2)'
                    }}
                >
                    <Typography variant="body2" sx={{ fontWeight: 'bold', ml: 1 }}>
                        {selectedNodeIds.length} devices selected
                    </Typography>
                    <Divider orientation="vertical" flexItem sx={{ backgroundColor: 'rgba(255,255,255,0.2)' }} />
                    <Button
                        size="small"
                        variant="contained"
                        color="primary"
                        startIcon={<FormatListBulletedIcon />}
                        onClick={() => setBulkEditOpen(true)}
                    >
                        Bulk Edit
                    </Button>
                    <Button
                        size="small"
                        variant="contained"
                        color="error"
                        onClick={handleBulkDelete}
                    >
                        Delete All
                    </Button>
                    <Button
                        size="small"
                        variant="outlined"
                        sx={{ color: 'white', borderColor: 'white' }}
                        onClick={() => setSelectedNodeIds([])}
                    >
                        Cancel
                    </Button>
                </Paper>
            )}

            {nodes.length === 0 && (
                <Paper sx={{
                    position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)',
                    p: 4, textAlign: 'center', backgroundColor: 'rgba(255, 255, 255, 0.9)', zIndex: 4,
                    pointerEvents: 'none'
                }}>
                    <Typography variant="h6" color="textSecondary">No Devices Found</Typography>
                    <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
                        Add a device manually or use the Scanner Agent.
                    </Typography>
                </Paper>
            )}

            <Box sx={{ position: 'absolute', top: 10, left: 10, zIndex: 5, backgroundColor: 'rgba(255,255,255,0.9)', borderRadius: 1 }}>
                <TextField
                    size="small"
                    placeholder="Search by IP, Name, VLAN..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    sx={{ width: 300, '& .MuiInputBase-root': { backgroundColor: 'white' } }}
                />
            </Box>

            <Box sx={{ position: 'absolute', top: 10, right: 10, zIndex: 5, display: 'flex', gap: 1, backgroundColor: 'rgba(255,255,255,0.9)', p: 0.5, borderRadius: 1 }}>
                <ToggleButtonGroup
                    size="small"
                    value={viewMode}
                    exclusive
                    onChange={(e, newMode) => { if (newMode) setViewMode(newMode); }}
                    aria-label="view mode"
                >
                    <ToggleButton value="logical" aria-label="logical view" title="Logical View (Cards)">
                        <FormatListBulletedIcon fontSize="small" />
                    </ToggleButton>
                    <ToggleButton value="diagram" aria-label="diagram view" title="Diagram View (Icons)">
                        <AccountTreeIcon fontSize="small" />
                    </ToggleButton>
                </ToggleButtonGroup>

                <Button variant="outlined" size="small" onClick={onLayoutRefresh}>
                    Auto Layout
                </Button>

                <>
                    <input
                        accept=".json,.csv,.html"
                        style={{ display: 'none' }}
                        id="toolbar-upload-file"
                        type="file"
                        multiple
                        onChange={handleFileUpload}
                        disabled={uploading}
                    />
                    <label htmlFor="toolbar-upload-file">
                        <Button
                            variant="contained"
                            component="span"
                            color="primary"
                            size="small"
                            startIcon={uploading ? <CircularProgress size={16} color="inherit" /> : <CloudUploadIcon fontSize="small" />}
                            disabled={uploading}
                            sx={{ height: '100%' }}
                        >
                            Upload
                        </Button>
                    </label>
                </>

                <IconButton size="small" onClick={handleExportPng} title="Export PNG" color="primary">
                    <DownloadIcon fontSize="small" />
                </IconButton>
                <Button size="small" variant="text" onClick={handleExportSvg} sx={{ minWidth: 'auto', p: 1 }} title="Export SVG">
                    SVG
                </Button>
                <Button size="small" color="error" variant="outlined" onClick={handleClearTopology} sx={{ ml: 1 }}>
                    Clear Map
                </Button>
            </Box>

            <Fab
                color="primary"
                aria-label="add"
                sx={{ position: 'absolute', bottom: 20, right: 60, zIndex: 5 }}
                onClick={() => setAddModalOpen(true)}
            >
                <AddIcon />
            </Fab>

            <DeviceSidebar
                device={selectedDevice}
                open={sidebarOpen}
                onClose={() => setSidebarOpen(false)}
                onUpdate={handleDeviceUpdate}
                companyId={companyId}
                vlanColorsMap={vlanColorsMap}
            />

            <AddDeviceModal
                open={addModalOpen}
                onClose={() => setAddModalOpen(false)}
                companyId={companyId}
                onDeviceAdded={handleNewDeviceAdded}
            />

            <Dialog open={edgeModalOpen} onClose={() => setEdgeModalOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>Edit Link Connectivity</DialogTitle>
                <DialogContent>
                    <Box sx={{ pt: 1 }}>
                        <FormControl fullWidth size="small">
                            <InputLabel>Link Type</InputLabel>
                            <Select
                                value={editLinkType}
                                label="Link Type"
                                onChange={(e) => setEditLinkType(e.target.value)}
                            >
                                <MenuItem value="physical">Physical (Solid)</MenuItem>
                                <MenuItem value="wireless">Wireless (Dashed)</MenuItem>
                                <MenuItem value="virtual">Virtual (Dashed)</MenuItem>
                                <MenuItem value="active">Active Monitor (Animated Solid)</MenuItem>
                                <MenuItem value="wireless active">Wireless Active (Animated Dashed)</MenuItem>
                            </Select>
                        </FormControl>
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEdgeModalOpen(false)}>Cancel</Button>
                    <Button variant="contained" onClick={handleSaveEdge}>Save</Button>
                </DialogActions>
            </Dialog>
            <Dialog open={bulkEditOpen} onClose={() => setBulkEditOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>Bulk Edit Devices ({selectedNodeIds.length})</DialogTitle>
                <DialogContent>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                        <TextField
                            label="Device Type"
                            select
                            value={bulkUpdateData.device_type}
                            onChange={(e) => setBulkUpdateData({ ...bulkUpdateData, device_type: e.target.value })}
                            variant="outlined"
                            fullWidth
                        >
                            <MenuItem value=""><em>No change</em></MenuItem>
                            <MenuItem value="Gateway">Gateway</MenuItem>
                            <MenuItem value="Switch">Switch</MenuItem>
                            <MenuItem value="Router">Router</MenuItem>
                            <MenuItem value="Access Point">Access Point</MenuItem>
                            <MenuItem value="Server">Server</MenuItem>
                            <MenuItem value="Workstation">Workstation</MenuItem>
                        </TextField>

                        <TextField
                            label="Vendor"
                            value={bulkUpdateData.vendor}
                            onChange={(e) => setBulkUpdateData({ ...bulkUpdateData, vendor: e.target.value })}
                            variant="outlined"
                            fullWidth
                            placeholder="e.g. Cisco, MikroTik"
                        />

                        <TextField
                            label="VLAN"
                            value={bulkUpdateData.vlan}
                            onChange={(e) => setBulkUpdateData({ ...bulkUpdateData, vlan: e.target.value })}
                            variant="outlined"
                            fullWidth
                            placeholder="e.g. 10"
                        />

                        <Typography variant="caption" color="text.secondary">
                            Empty fields will not be updated.
                        </Typography>
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setBulkEditOpen(false)}>Cancel</Button>
                    <Button
                        onClick={handleBulkUpdate}
                        variant="contained"
                        color="primary"
                        disabled={!bulkUpdateData.device_type && !bulkUpdateData.vendor && !bulkUpdateData.vlan}
                    >
                        Apply Changes
                    </Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};

export default TopologyMap;
