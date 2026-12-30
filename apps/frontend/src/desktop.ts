export type NativePicker = 'files' | 'folder' | 'destination' | 'attachments' | 'archive' | 'staging';

export interface DesktopBridge {
  connect(): Promise<{ port: number; token: string }>;
  openWeb(): Promise<string>;
  pick(kind: NativePicker, start?: string): Promise<string[]>;
}

declare global {
  interface Window {
    __TAURI__?: { core: { invoke<T>(command: string, args?: Record<string, unknown>): Promise<T> } };
  }
}

const core = window.__TAURI__?.core;
export const desktopBridge: DesktopBridge | null = core ? {
  connect: () => core.invoke('desktop_connect'),
  openWeb: () => core.invoke('desktop_open_web'),
  pick: (kind, start) => core.invoke('desktop_pick', { kind, start: start || null }),
} : null;
