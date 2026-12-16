import type { IconName } from "./dom.js";

export interface Me {
  id?: number;
  username: string;
  role: string;
  rbac_role: string;
  permissions: string[];
}

export interface PublicConfig {
  site_name: string;
  registration_open: boolean;
  gateway_version?: string;
}

export interface Ctx {
  me: Me;
  config: PublicConfig;
  route: Route;
  outlet: HTMLElement;
  signal: AbortSignal;
  navigate(path: string, options?: { replace?: boolean }): void;
  refresh(): Promise<void>;
}

export type RouteRender = (ctx: Ctx) => Node | void | Promise<Node | void>;

export interface Route {
  path: string;
  label: string;
  icon: IconName;
  permission?: string;
  group?: string;
  render: RouteRender;
}
