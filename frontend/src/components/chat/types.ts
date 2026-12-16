import type { ChatSettings } from "../../core/settings.js";
import type { WebSearchPayload } from "./web-search-block.js";

export interface Me {
  username: string;
  role: string;
  rbac_role?: string;
  permissions: string[];
}

export interface PublicConfig {
  site_name?: string;
  registration_open?: boolean;
}

export interface Conversation {
  id: number;
  hash_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  match_snippet?: string;
}

export interface Attachment {
  name: string;
  text: string;
}

export interface Timings {
  predicted_n?: number;
  predicted_ms?: number;
  prompt_n?: number;
  prompt_ms?: number;
}

export interface LiveStats {
  tokens: number;
  tok_s: number;
  elapsed_ms?: number;
  phase?: string;
}

export interface Message {
  id?: number;
  /** Client-side stable key used while streaming before the DB id exists. */
  localKey?: string;
  role: string;
  content: string;
  reasoning?: string;
  pending?: boolean;
  timings?: Timings;
  liveStats?: LiveStats;
  search_json?: unknown;
  search?: WebSearchPayload;
}

export interface ModelInfo {
  up: boolean;
  model: string | null;
  path: string | null;
  context?: number;
  slots?: number;
  kv_dtype?: string;
  dense_dtype?: string;
  vision?: boolean;
  tools?: boolean;
  reasoning?: boolean;
  gpu?: string;
  cuda?: string;
  version?: string;
  uptime_seconds?: number;
  decode_tps?: number;
}

export interface ChatState {
  me: Me | null;
  config: PublicConfig;
  setupNeeded: boolean;
  conversations: Conversation[];
  currentId: number | null;
  busy: boolean;
  model: ModelInfo | null;
  messages: Message[];
  openReasoning: Set<string>;
  search: string;
  searchResults: Conversation[] | null;
  searching: boolean;
  searchError: string | null;
  variant: Map<number, number>;
  attachments: Attachment[];
  settings: ChatSettings;
  searchReady: boolean;
  draft: string;
  sidebarCollapsed: boolean;
  drawerOpen: boolean;
}
