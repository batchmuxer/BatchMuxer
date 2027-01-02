// DOM integration. The optional real-service test runs against an isolated backend.
import { afterEach, describe, expect, test, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { App, BatchMuxer } from '../src/main';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.removeItem('batchmuxer-theme'); localStorage.removeItem('batchmuxer-view-layout'); });

const ok = (value: unknown) => new Response(JSON.stringify(value),{status:200,headers:{'Content-Type':'application/json'}});
describe('BatchMuxer app', () => {
  test('connects to a configured workspace and navigates empty states', async () => {
    vi.stubGlobal('fetch',vi.fn(async (path: string) => {
      if(path==='/api/config') return ok({roots:['/media'],workers:1,allow_network:false});
      if(path==='/api/tools') return ok([{name:'ffprobe',available:true,executable:'/usr/bin/ffprobe'}]);
      return ok([]);
    }));
    const { container } = render(<App/>);
    const logo = container.querySelector('.connect-brand img')?.getAttribute('src');
    expect(logo).toContain('batchmuxer-logo.png');
    fireEvent.change(screen.getByLabelText('Access token'),{target:{value:'test-token-long-enough'}});
    fireEvent.click(screen.getByRole('button',{name:'Connect',exact:true}));
    await screen.findByRole('heading',{name:'Sources'});
    expect(container.querySelector('.utility-brand img')?.getAttribute('src')).toBe(logo);
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('classic'));
    fireEvent.click(screen.getByText('Theme', { exact: true }));
    expect(screen.getByRole('button', { name: 'Classic (Qt Fusion)' }).getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(screen.getByRole('button', { name: 'Light', exact: true }));
    expect(localStorage.getItem('batchmuxer-theme')).toBe('light');
    fireEvent.click(screen.getByText('Theme', { exact: true }));
    fireEvent.click(screen.getByRole('button', { name: 'Dark', exact: true }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(screen.getByLabelText(/Media paths/)).toBeTruthy();
    fireEvent.click(screen.getByText('File', { exact: true }));
    expect(screen.getByRole('button', { name: 'Import settings…' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Export settings…' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Home / Sessions' })).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Tracks',exact:true}));
    expect(screen.getByText('Track list unavailable')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Queue',exact:true}));
    expect(screen.getByText('No queued jobs')).toBeTruthy();
  });

  test('renames and reorders tabs and saves view sizes', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/config'
      ? ok({ roots: ['/media'], workers: 1, allow_network: false, version: '1.1.0' })
      : ok([])));
    const { container } = render(<App />);
    fireEvent.change(screen.getByLabelText('Access token'), { target: { value: 'view-token' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    const tabs = within(await screen.findByRole('navigation', { name: 'Batch workspaces' }));
    expect(screen.getByText('v1.1.0')).toBeTruthy();
    fireEvent.click(screen.getByText('View', { exact: true }));
    fireEvent.change(screen.getByLabelText('Rename Queue tab'), { target: { value: 'Jobs' } });
    fireEvent.click(screen.getByRole('button', { name: 'Move Queue tab left' }));
    fireEvent.change(screen.getByLabelText('UI size'), { target: { value: '115' } });
    fireEvent.change(screen.getByLabelText('Font size'), { target: { value: '16' } });
    fireEvent.change(screen.getByLabelText('Tab width'), { target: { value: '128' } });
    expect(tabs.getAllByRole('button').slice(-3).map(button => button.textContent)).toEqual(['Jobs', 'Review', 'History']);
    expect(container.querySelector('.workspace-frame')?.getAttribute('style')).toContain('--workspace-font-size: 16px');
    expect(JSON.parse(localStorage.getItem('batchmuxer-view-layout') ?? '{}')).toMatchObject({ uiSize: 115, tabWidth: 128 });
    fireEvent.click(screen.getByRole('button', { name: 'Reset view' }));
    expect(tabs.getAllByRole('button').slice(-2).map(button => button.textContent)).toEqual(['Queue', 'History']);
  });

  test('switches one open menu with the pointer and closes it from the workspace', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/config'
      ? ok({ roots: ['/media'], workers: 1, allow_network: true }) : ok([])));
    render(<App />);
    fireEvent.change(screen.getByLabelText('Access token'), { target: { value: 'menu-test-token' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    const file = await screen.findByRole('button', { name: 'File', exact: true });
    const view = screen.getByRole('button', { name: 'View', exact: true });
    fireEvent.click(file);
    expect(screen.getByRole('group', { name: 'File options' })).toBeTruthy();
    fireEvent.pointerEnter(view);
    expect(screen.queryByRole('group', { name: 'File options' })).toBeNull();
    expect(screen.getByRole('group', { name: 'View options' })).toBeTruthy();
    fireEvent.pointerDown(screen.getByRole('heading', { name: 'Sources' }));
    expect(screen.queryByRole('group', { name: 'View options' })).toBeNull();
  });

  test('keeps separate source paths and workflows in multiple job tabs', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/config'
      ? ok({ roots: ['/media'], workers: 1, allow_network: false }) : ok([])));
    render(<BatchMuxer desktop={null} />);
    fireEvent.change(screen.getByLabelText('Access token'), { target: { value: 'local-test-token' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    const tabs = within(await screen.findByRole('navigation', { name: 'Open job tabs' }));
    const workspace = () => within(screen.getByRole('main'));
    fireEvent.click(workspace().getByRole('button', { name: 'Single Mux' }));
    fireEvent.change(workspace().getByRole('textbox', { name: /Media paths/ }), { target: { value: '/media/S01E02.mkv' } });
    fireEvent.click(tabs.getByRole('button', { name: 'New job tab' }));
    await waitFor(() => expect((workspace().getByRole('textbox', { name: /Media paths/ }) as HTMLTextAreaElement).value).toBe(''));
    fireEvent.click(workspace().getByRole('button', { name: 'Edit Metadata', exact: true }));
    fireEvent.change(workspace().getByRole('textbox', { name: /Media paths/ }), { target: { value: '/media/Movie.mkv' } });
    fireEvent.click(screen.getByRole('button', { name: 'Job 1: S01E02' }));
    expect((workspace().getByRole('textbox', { name: /Media paths/ }) as HTMLTextAreaElement).value).toBe('/media/S01E02.mkv');
    expect(workspace().getByRole('button', { name: 'Single Mux' }).getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(screen.getByRole('button', { name: 'Job 2: Movie' }));
    expect(workspace().getByRole('button', { name: 'Inspect Matroska files' })).toBeTruthy();
    expect((workspace().getByRole('textbox', { name: /Media paths/ }) as HTMLTextAreaElement).value).toBe('/media/Movie.mkv');
    fireEvent.click(screen.getByRole('button', { name: 'History', exact: true }));
    expect(workspace().getByRole('button', { name: 'Clear history' })).toHaveProperty('disabled', true);
  });

  test('shows service authentication errors', async () => {
    vi.stubGlobal('fetch',vi.fn(async ()=>new Response(JSON.stringify({detail:'Authentication required'}),{status:401})));
    render(<App/>);
    fireEvent.change(screen.getByLabelText('Access token'),{target:{value:'wrong'}});
    fireEvent.click(screen.getByRole('button',{name:'Connect',exact:true}));
    expect((await screen.findByRole('alert')).textContent).toContain('Authentication required');
  });

  test('desktop starts locally and uses native pickers for files, folders and output', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url.endsWith('/api/config')) return ok({ roots: ['/media'], workers: 1, allow_network: false });
      return ok([]);
    }));
    const connect = vi.fn().mockResolvedValue({ port: 18803, token: 'test-desktop-token' });
    const pick = vi.fn().mockResolvedValueOnce(['/outside/A.mkv', '/outside/B.mkv'])
      .mockResolvedValueOnce(['/other/Series']).mockResolvedValueOnce(['/storage/output']);
    render(<App desktop={{ connect, pick }} />);
    expect(screen.getByRole('heading', { name: 'Starting BatchMuxer' })).toBeTruthy();
    expect(screen.queryByLabelText('Access token')).toBeNull();
    await screen.findByRole('navigation', { name: 'Batch workspaces' });
    expect(document.documentElement.dataset.theme).toBe('classic');
    expect(connect).toHaveBeenCalledTimes(1);
    const workspace = within(screen.getByRole('main'));
    fireEvent.click(workspace.getByRole('button', { name: 'Add files…' }));
    const sources = within(screen.getByRole('table', { name: 'Selected media' }));
    expect(await sources.findByText('/outside/B.mkv')).toBeTruthy();
    fireEvent.click(workspace.getByRole('button', { name: 'Add folder…' }));
    expect(await sources.findByText('/other/Series')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Choose directory' }));
    await waitFor(() => expect((screen.getByLabelText('Destination') as HTMLInputElement).value).toBe('/storage/output'));
    expect(pick.mock.calls.map(([kind]) => kind)).toEqual(['files', 'folder', 'destination']);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  test.skipIf(!process.env.BATCHMUXER_TEST_URL)('real service: inspect, select, approve, enqueue and publish', async () => {
    const nativeFetch=globalThis.fetch;
    const base=process.env.BATCHMUXER_TEST_URL!;
    vi.stubGlobal('fetch',(path: string, init?:RequestInit)=>nativeFetch(new URL(path,base),init));
    render(<App/>);
    fireEvent.change(screen.getByLabelText('Access token'),{target:{value:process.env.BATCHMUXER_TEST_TOKEN}});
    fireEvent.click(screen.getByRole('button',{name:'Connect',exact:true}));
    await screen.findByRole('heading',{name:'Sources'},{timeout:15000});
    fireEvent.change(screen.getByLabelText('Batch title'),{target:{value:'Demo'}});
    fireEvent.click(screen.getByRole('button',{name:'Movie',exact:true}));
    fireEvent.change(screen.getByLabelText(/Media paths/),{target:{value:process.env.BATCHMUXER_TEST_SOURCE}});
    fireEvent.click(screen.getByRole('button',{name:'Inspect & match'}));
    await screen.findByRole('heading',{name:'Multiplexer'},{timeout:15000});
    fireEvent.click(screen.getByRole('button',{name:'#1',exact:true}));
    fireEvent.change(screen.getByLabelText('Audio action for stream 1'),{target:{value:'opus'}});
    const clickWhenReady=async (name:string)=>{const button=await screen.findByRole('button',{name,exact:true},{timeout:15000});await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false),{timeout:15000});fireEvent.click(button);};
    await screen.findByText('Ready to plan',{exact:true},{timeout:15000});
    fireEvent.click(screen.getByRole('button',{name:'Configure outputs'}));
    await clickWhenReady('Review outputs');
    await screen.findByRole('heading',{name:'Review exact plan'},{timeout:15000});
    const approve=screen.getByRole('button',{name:'Approve exact plan'});
    expect((approve as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/I reviewed the exact output paths/));
    await clickWhenReady('Approve exact plan');
    await clickWhenReady('Enqueue approved jobs');
    await screen.findByRole('heading',{name:'Queue'},{timeout:15000});
    expect(await screen.findByText('succeeded',{exact:true},{timeout:30000})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'View log'}));
    expect(await screen.findByRole('dialog',{name:'Job log'})).toBeTruthy();
  }, 65000);
});
