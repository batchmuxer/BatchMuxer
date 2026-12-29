export class Api {
  readonly token: string;
  constructor(token: string, private readonly origin = '') { this.token = token; }
  async request<T>(path: string, data?: unknown): Promise<T> {
    const response = await fetch(this.origin + path, {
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
  async events<T>(path: string, signal: AbortSignal, receive: (snapshot: T) => void): Promise<void> {
    const response = await fetch(this.origin + path, { headers: { Authorization: `Bearer ${this.token}` }, signal, cache: 'no-store' });
    if (!response.ok || !response.body || !response.headers.get('Content-Type')?.startsWith('text/event-stream'))
      throw new Error(`Queue connection failed (HTTP ${response.status})`);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let pending = '';
    try {
      while (!signal.aborted) {
        const { value, done } = await reader.read();
        if (done) return;
        pending += decoder.decode(value, { stream: true });
        const events = pending.split('\n\n');
        pending = events.pop() ?? '';
        for (const event of events) {
          if (event.startsWith('data: ')) receive(JSON.parse(event.slice(6)) as T);
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
  }
}
export function exportJson(data: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
