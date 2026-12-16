import type { Me, PublicConfig } from "./types.js";

interface State {
  me: Me | null;
  config: PublicConfig | null;
}

const state: State = { me: null, config: null };

export function setMe(me: Me | null): void {
  state.me = me;
}

export function getMe(): Me | null {
  return state.me;
}

export function setConfig(config: PublicConfig | null): void {
  state.config = config;
}

export function getConfig(): PublicConfig | null {
  return state.config;
}

export function can(permission?: string): boolean {
  if (!permission) return true;
  return state.me?.permissions.includes(permission) ?? false;
}
