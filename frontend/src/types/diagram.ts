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

/** A KB article linked to a diagram */
export interface LinkedArticle {
  id: string;
  title: string;
}

/** A diagram linked to a KB article (block under the article) */
export interface LinkedDiagram {
  id: string;
  company_id: string;
  name: string;
  version: number;
  has_preview: boolean;
  updated_at: string;
}

/** Link inside article text that opens a diagram */
export const diagramHref = (companyId: string, diagramId: string) => `/portfolio/${companyId}/diagram?open=${diagramId}`;
export const DIAGRAM_HREF_RE = /^\/portfolio\/[0-9a-f-]+\/diagram\?open=[0-9a-f-]+$/i;

/** 409 body of a content save when someone else saved in between */
export interface DiagramConflict {
  message: string;
  version: number;
  updated_by?: string | null;
  updated_at?: string | null;
}
