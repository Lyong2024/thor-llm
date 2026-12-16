import type { ChatSettings } from "../../core/settings.js";

export type SectionId = "general" | "display" | "sampling" | "tools" | "developer" | "io";

export type NumKey = {
  [K in keyof ChatSettings]: ChatSettings[K] extends number ? K : never;
}[keyof ChatSettings];

export type BoolKey = {
  [K in keyof ChatSettings]: ChatSettings[K] extends boolean ? K : never;
}[keyof ChatSettings];

export interface ProviderInfo {
  id: number;
  name: string;
  base_url: string;
  model: string;
  enabled: boolean;
  builtin?: boolean;
  has_key?: boolean;
}

export interface SearchProviderState {
  provider: string;
  api_key: string;
  has_key: boolean;
  usable: boolean;
  mcp_url: string;
  tool_name: string;
  active: boolean;
}

export interface SearchState {
  providers: SearchProviderState[];
  valid_count: number;
  enabled: boolean;
  mode: "random" | "merge";
}

export interface SearchResult {
  title: string;
  url: string;
  snippet: string;
}

export interface SearchTestResponse {
  results?: SearchResult[];
  error?: string;
}

export interface SearchPutBody {
  provider: string;
  api_key?: string;
  mcp_url?: string;
  tool_name?: string;
  active?: boolean;
}

export interface ConversationSummary {
  id: number;
  title: string;
  created_at?: string;
  updated_at?: string;
}

export interface ConversationDetail {
  id: number;
  title: string;
  messages?: Array<{ role: string; content: string }>;
}

/** Shared state and callbacks handed to every settings section builder. */
export interface SettingsContext {
  draft: ChatSettings;
  syncers: Array<() => void>;
  refreshDirty(): void;
  syncAll(): void;
  providers: ProviderInfo[];
  providersError: string;
  searchProviders: SearchProviderState[];
  searchError: string;
  conversations: ConversationSummary[];
  convError: string;
  customJsonError: string;
  customJsonInput: HTMLTextAreaElement | null;
  customJsonErrorEl: HTMLElement | null;
  paintCustomJsonError(): void;
  previewCustomCss(): void;
  rerenderTools(): void;
}
