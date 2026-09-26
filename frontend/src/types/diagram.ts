// Diagram module (draw.io editor): API types

export interface DiagramListItem {
  id: string;
  company_id: string;
  name: string;
  version: number;
  has_preview: boolean;
  updated_by_name?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DiagramRecord {
  id: string;
  company_id: string;
  name: string;
  /** draw.io document (<mxfile>) */
  xml: string;
  version: number;
  has_preview: boolean;
  updated_by_name?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DiagramSaveResult {
  id: string;
  name: string;
  version: number;
  updated_at: string;
}

export interface DiagramVersionItem {
  id: string;
  version: number;
  name: string;
  reason: 'edit' | 'restore' | 'migration' | string;
  created_by_name?: string | null;
  created_at: string;
}

export interface DiagramVersionRecord extends DiagramVersionItem {
  xml: string;
}

/** GET /infra-diagrams/library: our shape library for the editor */
export interface DiagramLibrary {
  libraries: string;
  title: string;
  entries: { xml: string; w: number; h: number; title: string; aspect?: string }[];
}

/** 409 body of a content save when someone else saved in between */
export interface DiagramConflict {
  message: string;
  version: number;
  updated_by?: string | null;
  updated_at?: string | null;
}
