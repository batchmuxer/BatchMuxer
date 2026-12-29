// DOM integration. The optional real-service test runs against an isolated backend.
import { afterEach, describe, expect, test, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { App } from '../src/main';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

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

  test('shows service authentication errors', async () => {
    vi.stubGlobal('fetch',vi.fn(async ()=>new Response(JSON.stringify({detail:'Authentication required'}),{status:401})));
    render(<App/>);
    fireEvent.change(screen.getByLabelText('Access token'),{target:{value:'wrong'}});
    fireEvent.click(screen.getByRole('button',{name:'Connect',exact:true}));
    expect((await screen.findByRole('alert')).textContent).toContain('Authentication required');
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
