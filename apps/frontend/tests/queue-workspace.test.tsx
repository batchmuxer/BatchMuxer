import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { QueueWorkspace } from '../src/QueueWorkspace';
import type { Job } from '../src/types';

afterEach(cleanup);

test('batch progress distinguishes published outputs from finished failures', () => {
  const template: Job = {
    id: 'first', plan_id: 'batch', output_job_id: 'first', output_path: '/media/first.mkv',
    state: 'running', stage: 'mux', progress: 60, message: 'Assembling', error: null,
    cancel_requested: false, updated_at: '', result: null,
  };
  const second = { ...template, id: 'second', output_path: '/media/second.mkv',
    state: 'succeeded' as const, stage: 'succeeded', progress: 100 };
  const callbacks = { onLog: vi.fn(), onCancel: vi.fn(), busy: false };
  const view = render(<QueueWorkspace jobs={[template, second]} {...callbacks} />);
  const meter = screen.getByRole('progressbar', { name: 'Batch completion' }) as HTMLProgressElement;
  expect(meter.value).toBe(80);
  expect(screen.getByText('Assembling MKV')).toBeTruthy();
  expect(screen.getByText('1 of 2 finished')).toBeTruthy();

  view.rerender(<QueueWorkspace jobs={[{ ...template, state: 'failed', stage: 'failed', error: 'Validation failed' }, second]} {...callbacks} />);
  expect(meter.value).toBe(100);
  expect(screen.getByText('2 of 2 finished')).toBeTruthy();
  expect(screen.getByText('1 published')).toBeTruthy();
  expect(screen.getByText('1 failed')).toBeTruthy();
  expect(screen.getByText('Validation failed')).toBeTruthy();
});
