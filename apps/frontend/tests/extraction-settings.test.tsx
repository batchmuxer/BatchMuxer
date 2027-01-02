import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { MatroskaMetadata } from '../src/MatroskaMetadata';
import { OutputWorkspace } from '../src/OutputWorkspace';
import { SeasonPolicies } from '../src/SeasonPolicies';
import { Api } from '../src/api';
import type { Inspection } from '../src/types';

const episode = {season: 4, episode: 1};
const inspection: Inspection = {
  session: {id: 'series', name: 'Series', kind: 'series', sources: []}, warnings: [],
  matches: {groups: [{episode, assets: [], primary_path: null}], issues: []},
};

afterEach(cleanup);

test('keeps standalone export type and tracks in output configuration', () => {
  const onChange = vi.fn();
  const onReview = vi.fn();
  const naming = { directory_pattern: null, separator: null } as const;
  const props = { api: new Api('test-token'), request: null, series: true, pattern: '',
    busy: false, onChange, onReview, onMetadata: vi.fn(), children: null };
  const view = render(<OutputWorkspace {...props} naming={naming} />);
  fireEvent.change(screen.getByLabelText('Output type'), { target: { value: 'standalone' } });
  expect(onChange).toHaveBeenLastCalledWith('', { ...naming, mode: 'standalone' });
  view.rerender(<OutputWorkspace {...props} naming={{ ...naming, mode: 'standalone' }} />);
  fireEvent.change(screen.getByLabelText('Extract selected tracks'), { target: { value: 'subtitle' } });
  expect(onChange).toHaveBeenLastCalledWith('', { ...naming, mode: 'standalone', standalone_tracks: 'subtitle' });
  expect(screen.queryByText(/\{show\}/)).toBeNull();
  expect(onReview).not.toHaveBeenCalled();
});

test('opens formatting beside its field and replaces only the selected text', () => {
  const onChange = vi.fn();
  const naming = { directory_pattern: 'Season 00', separator: null } as const;
  render(<OutputWorkspace api={new Api('test-token')} request={null} series pattern="Movie" naming={naming}
    busy={false} onChange={onChange} onReview={vi.fn()} onMetadata={vi.fn()}>Output</OutputWorkspace>);
  expect(screen.queryByRole('button', { name: 'Insert {title}' })).toBeNull();
  const filename = screen.getByRole<HTMLInputElement>('textbox', { name: 'Filename format' });
  filename.focus();
  filename.setSelectionRange(0, 5);
  const directory = screen.getByRole<HTMLInputElement>('textbox', { name: 'Directory format' });
  directory.setSelectionRange(7, 9);
  fireEvent.click(screen.getByRole('button', { name: 'Formatting options for Directory format' }));
  fireEvent.click(screen.getByRole('button', { name: 'Insert {season_number:02}' }));
  expect(onChange).toHaveBeenLastCalledWith('Movie', { ...naming, directory_pattern: 'Season {season_number:02}' });
  const options = screen.getByRole('button', { name: 'Formatting options for Filename format' });
  fireEvent.keyDown(options, { key: 'ArrowDown' });
  expect(screen.getByRole('group', { name: 'Tokens for Filename format' })).toBeTruthy();
  fireEvent.keyDown(screen.getByRole('button', { name: 'Insert {title}' }), { key: 'Escape' });
  expect(options).toHaveProperty('ariaExpanded', 'false');
  expect(document.activeElement).toBe(options);
});

test('named season policy carries the selected source paths and exclusions', () => {
  const onChange = vi.fn();
  const source = {label: 'Dub', origin: 'local' as const, paths: ['/media/dub'], recursive: true, excluded: ['/media/dub/old']};
  render(<SeasonPolicies inspection={inspection} policies={[]} sources={[source]} onChange={onChange} />);
  fireEvent.change(screen.getByLabelText('Season 4 ambiguity policy'), { target: { value: 'prefer_source' } });
  expect(onChange).toHaveBeenCalledWith([{ season: 4, action: 'prefer_source', source_label: 'Dub',
    preferred_paths: ['/media/dub'], excluded_paths: ['/media/dub/old'] }]);
});

test('edits MKV tags and explicitly omits generated metadata', () => {
  const onChange = vi.fn();
  render(<MatroskaMetadata scope="Session" value={{}} onChange={onChange} />);
  fireEvent.change(screen.getByLabelText('Session tag name'), { target: { value: 'summary' } });
  fireEvent.change(screen.getByLabelText('Session tag value'), { target: { value: 'New text' } });
  fireEvent.click(screen.getByRole('button', { name: 'Set tag' }));
  expect(onChange).toHaveBeenLastCalledWith({ extra_tags: [{ name: 'SUMMARY', value: 'New text' }], remove_tags: [] });
  fireEvent.change(screen.getByLabelText('Session tag name'), { target: { value: 'series_title' } });
  fireEvent.click(screen.getByRole('button', { name: 'Omit tag' }));
  expect(onChange).toHaveBeenLastCalledWith({ extra_tags: [], remove_tags: ['SERIES_TITLE'] });
});

test('keeps metadata formatting permission in the field menu', () => {
  const onChange = vi.fn();
  render(<MatroskaMetadata scope="Movie" value={{}} onChange={onChange} />);
  expect(screen.queryByRole('checkbox', { name: 'Format title and tag values' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Formatting options for Movie tag value' }));
  expect(screen.getByRole('button', { name: 'Insert {title}' })).toHaveProperty('disabled', true);
  fireEvent.click(screen.getByRole('checkbox', { name: 'Format title and tag values' }));
  expect(onChange).toHaveBeenLastCalledWith({ format_tokens: true });
});
