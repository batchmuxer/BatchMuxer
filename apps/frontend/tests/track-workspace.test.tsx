import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { AttachmentsWorkspace } from '../src/AttachmentsWorkspace';
import { TrackWorkspace } from '../src/TrackWorkspace';
import { trackKey } from '../src/types';
import type { Choice, Inspection, Stream } from '../src/types';

afterEach(cleanup);

test('drags selected tracks in their source table and keeps attachments and name formats available', () => {
  const path = '/media/Feature.mkv';
  const track = (index: number, kind: Stream['kind']): Stream => ({ index, kind, codec: null, language: null,
    title: null, channels: null, width: null, height: null, disposition: { default: false, forced: false, attached_pic: false } });
  const source = {path, size: 100, mtime_ns: 0};
  const streams = [track(0, 'video'), track(1, 'audio'), track(2, 'attachment')];
  const inspection: Inspection = { session: {id: 'test', name: 'Feature', kind: 'movie', sources: [source]}, warnings: [],
    matches: { issues: [], groups: [{ episode: null, primary_path: path, assets: [{ source, streams, container: 'matroska', duration_seconds: 1 }] }] } };
  const choices: Record<string, Choice> = Object.fromEntries(streams.slice(0, 2).map(stream => [trackKey(path, stream.index), {
    source_path: path, stream_index: stream.index, kind: stream.kind, action: 'copy', audio_codec: null,
    language: null, title: null, default: null, forced: null }]));
  const onReorder = vi.fn();
  const onEdit = vi.fn();
  render(<TrackWorkspace inspection={inspection} reference={0} choices={choices} preview={null} catalog={{}}
    onReorder={onReorder} onEdit={onEdit} onAddSources={vi.fn()} onReference={vi.fn()} onToggle={vi.fn()}
    onUseOnly={vi.fn()} attachments={<AttachmentsWorkspace attachments={[]} onChange={vi.fn()} onBrowse={vi.fn()} />} />);
  const table = within(screen.getByRole('table', { name: 'Tracks and attachments' }));
  const dataTransfer = { setData: vi.fn(), effectAllowed: '', dropEffect: '' };
  fireEvent.dragStart(table.getByLabelText('Drag Feature.mkv #1'), { dataTransfer });
  const destination = table.getByRole('button', { name: '#0' }).closest('tr')!;
  fireEvent.dragOver(destination, { dataTransfer });
  fireEvent.drop(destination, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith(trackKey(path, 1), trackKey(path, 0));
  expect(table.getByLabelText('Include Feature.mkv #2')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Add attachments' })).toBeTruthy();
  fireEvent.click(table.getByRole('button', { name: '#1' }));
  fireEvent.change(screen.getByLabelText('Track name format'), { target: { value: '{track_codec}' } });
  expect(onEdit).toHaveBeenLastCalledWith([trackKey(path, 1)], { title_format: '{track_codec}' });
});
