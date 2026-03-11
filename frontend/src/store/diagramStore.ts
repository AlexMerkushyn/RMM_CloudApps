import { create } from 'zustand';
import { Node, Edge, Viewport } from '@xyflow/react';

interface HistoryEntry {
  nodes: Node[];
  edges: Edge[];
}

interface DiagramState {
  nodes: Node[];
  edges: Edge[];
  viewport: Viewport;
  past: HistoryEntry[];
  future: HistoryEntry[];
  isDirty: boolean;
  isSaving: boolean;
  searchQuery: string;

  setNodes: (nodes: Node[]) => void;
  setEdges: (edges: Edge[]) => void;
  setViewport: (viewport: Viewport) => void;
  setIsSaving: (v: boolean) => void;
  setSearchQuery: (q: string) => void;

  // Commit current state to history (call before significant mutations)
  pushHistory: () => void;
  undo: () => void;
  redo: () => void;

  // Load a diagram from API
  loadDiagram: (data: { nodes: any[]; edges: any[]; viewport: any }) => void;
  markClean: () => void;
}

export const useDiagramStore = create<DiagramState>((set, get) => ({
  nodes: [],
  edges: [],
  viewport: { x: 0, y: 0, zoom: 1 },
  past: [],
  future: [],
  isDirty: false,
  isSaving: false,
  searchQuery: '',

  setNodes: (nodes) => {
    set({ nodes, isDirty: true });
  },

  setEdges: (edges) => {
    set({ edges, isDirty: true });
  },

  setViewport: (viewport) => {
    set({ viewport });
  },

  setIsSaving: (v) => {
    set({ isSaving: v });
  },

  setSearchQuery: (q: string) => {
    set({ searchQuery: q });
  },

  pushHistory: () => {
    const { nodes, edges, past } = get();
    const MAX_HISTORY = 50;
    set({
      past: [...past.slice(-MAX_HISTORY + 1), { nodes, edges }],
      future: [],
    });
  },

  undo: () => {
    const { past, nodes, edges, future } = get();
    if (past.length === 0) return;
    const previous = past[past.length - 1];
    set({
      past: past.slice(0, past.length - 1),
      nodes: previous.nodes,
      edges: previous.edges,
      future: [{ nodes, edges }, ...future],
      isDirty: true,
    });
  },

  redo: () => {
    const { past, nodes, edges, future } = get();
    if (future.length === 0) return;
    const next = future[0];
    set({
      past: [...past, { nodes, edges }],
      nodes: next.nodes,
      edges: next.edges,
      future: future.slice(1),
      isDirty: true,
    });
  },

  loadDiagram: (data) => {
    set({
      nodes: data.nodes || [],
      edges: data.edges || [],
      viewport: data.viewport || { x: 0, y: 0, zoom: 1 },
      past: [],
      future: [],
      isDirty: false,
    });
  },

  markClean: () => {
    set({ isDirty: false });
  },
}));

// No-Store-Actions: мутаторы, независимые от жизненного цикла React
export const diagramActions = {
  pushHistoryAndSetNodes: (nodes: Node[]) => {
    useDiagramStore.getState().pushHistory();
    useDiagramStore.getState().setNodes(nodes);
  },
  pushHistoryAndSetEdges: (edges: Edge[]) => {
    useDiagramStore.getState().pushHistory();
    useDiagramStore.getState().setEdges(edges);
  },
};
