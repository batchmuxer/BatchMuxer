const shared = [
  ['{title}', 'Batch or movie title'], ['{year}', 'Release year'],
  ['{resolution}', 'Video resolution'], ['{videoCodec}', 'Video codec'], ['{audioCodec}', 'Audio codec'],
];
const episodes = [
  ['{series}', 'Series title'], ['{season_number:02}', 'Two-digit season number'],
  ['{episode_number:02}', 'Two-digit episode number'], ['{episode_label}', 'Season and episode label'],
  ['{episode_title}', 'Episode reference title'], ['{release_date}', 'Episode reference release date'],
];

export function FormatTokens({ series, onInsert }: {
  series: boolean;
  onInsert: (token: string) => void;
}) {
  return <div className="format-tokens" aria-label="Formatting tokens">
    {(series ? [...episodes, ...shared] : shared).map(([token, description]) =>
      <button type="button" key={token} title={description} aria-label={`Insert ${token}`} onClick={() => onInsert(token)}>
        <code>{token}</code>
      </button>)}
  </div>;
}

export function insertToken(value: string, token: string, input: HTMLInputElement | HTMLTextAreaElement | null,
                            onChange: (value: string) => void) {
  const start = input?.selectionStart ?? value.length;
  const end = input?.selectionEnd ?? start;
  onChange(value.slice(0, start) + token + value.slice(end));
  window.requestAnimationFrame(() => {
    input?.focus();
    input?.setSelectionRange(start + token.length, start + token.length);
  });
}
