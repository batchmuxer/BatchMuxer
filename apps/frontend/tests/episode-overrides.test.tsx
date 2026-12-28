import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { EpisodeOverrides } from '../src/EpisodeOverrides';
import type { EpisodeOverride, Inspection, Preview, TrackRule } from '../src/types';

const first = { season: 6, episode: 1 };
const second = { season: 6, episode: 2 };
const third = { season: 6, episode: 3 };
const sessionId = 'sample-session';
const inspection: Inspection = {
  session: { id: sessionId, name: 'Series', kind: 'series', sources: [] }, warnings: [],
  matches: { issues: [], groups: [first, second, third].map(episode => ({ episode, assets: [], primary_path: null })) },
};
const rule: TrackRule = {
  id: 'track-03', selector: { kind: 'subtitle', title: 'Forced English', language: 'eng' },
  action: 'copy', audio_codec: null, language: null, title: null, default: null, forced: null,
};
const preview: Preview = {
  ready: false, issues: [], match_issues: [], inspection_warnings: [],
  selections: [
    { episode: first, tracks: [], issues: [] },
    { episode: second, tracks: [], issues: [{ code: 'missing_track', rule_id: rule.id, message: 'Missing' }] },
    { episode: third, tracks: [], issues: [{ code: 'ambiguous_track', rule_id: rule.id, message: 'Ambiguous' }] },
  ],
};

afterEach(cleanup);

test('omits only missing optional tracks and can reset an episode to inheritance', () => {
  const onChange = vi.fn<(items: EpisodeOverride[]) => void>();
  const { rerender } = render(<EpisodeOverrides inspection={inspection} rules={[rule]} overrides={[]} preview={preview} onChange={onChange} />);
  fireEvent.click(screen.getByRole('button', { name: 'Omit where missing (1)' }));
  const expected = [{ episode: second, rules: [{ rule_id: rule.id, replacement: null }], additional_tracks: [] }];
  expect(onChange).toHaveBeenCalledWith(expected);

  rerender(<EpisodeOverrides inspection={inspection} rules={[rule]} overrides={expected} preview={preview} onChange={onChange} />);
  fireEvent.change(screen.getByLabelText('Edit episode'), { target: { value: '6:2' } });
  expect((screen.getByLabelText('Action for Forced English (track-03)') as HTMLSelectElement).value).toBe('omit');
  fireEvent.click(screen.getByRole('button', { name: 'Reset episode overrides' }));
  expect(onChange).toHaveBeenLastCalledWith([]);
});
