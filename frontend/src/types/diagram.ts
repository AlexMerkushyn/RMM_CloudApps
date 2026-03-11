// Типы для модуля диаграмм инфраструктуры

export interface DiagramRecord {
  id: string;
  company_id: string;
  name: string;
  nodes: any[];
  edges: any[];
  viewport: { x: number; y: number; zoom: number };
  created_at: string;
  updated_at: string;
}

export interface DiagramListItem {
  id: string;
  company_id: string;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface DiagramCreatePayload {
  name: string;
  company_id: string;
}

export interface DiagramUpdatePayload {
  name?: string;
  nodes?: any[];
  edges?: any[];
  viewport?: { x: number; y: number; zoom: number };
}

// Типы узлов диаграммы
export type NodeType = 'infrastructure' | 'text' | 'group';

export interface NodeData {
  label: string;
  deviceType?: string;
  ip?: string;
  description?: string;
  color?: string;
  iconKey?: string;
}
