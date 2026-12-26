export class Api {
  readonly token: string;
  constructor(token: string) { this.token = token; }
  async request<T>(path: string, data?: unknown): Promise<T> {
    const response = await fetch(path, {
      method: data === undefined ? 'GET' : 'POST',
      headers: {'Authorization': `Bearer ${this.token}`, ...(data !== undefined ? {'Content-Type': 'application/json'} : {})},
      ...(data !== undefined ? {body: JSON.stringify(data)} : {}),
      cache: 'no-store',
    });
    let result: any;
    try { result = await response.json(); } catch { throw new Error(`Server returned HTTP ${response.status}`); }
    if (!response.ok) {
      const detail = result.detail;
      throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(x => x.msg ?? String(x)).join('; ') : `HTTP ${response.status}`);
    }
    return result as T;
  }
}
export function exportJson(data: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
