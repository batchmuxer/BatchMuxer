import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

const shared = [
  ['{title}', 'Batch or movie title'], ['{year}', 'Release year'],
  ['{resolution}', 'Video resolution'], ['{videoCodec}', 'Video codec'], ['{audioCodec}', 'Audio codec'],
];
const episodes = [
  ['{series}', 'Series title'], ['{season_number:02}', 'Two-digit season number'],
  ['{episode_number:02}', 'Two-digit episode number'], ['{episode_label}', 'Season and episode label'],
  ['{episode_title}', 'Episode reference title'], ['{release_date}', 'Episode reference release date'], ['{rating}', 'Episode rating'],
];

export function FormatField({ label, value, onChange, series, track, placeholder, maxLength, rows, className, formatting, fieldRef }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  series: boolean;
  track?: boolean;
  placeholder?: string;
  maxLength?: number;
  rows?: number;
  className?: string;
  formatting?: { enabled: boolean; onChange: (enabled: boolean) => void };
  fieldRef?: (element: HTMLInputElement | HTMLTextAreaElement | null) => void;
}) {
  const id = useId();
  const field = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ left: number; edge: number; above: boolean; maxHeight: number } | null>(null);
  const tokens = series ? [...episodes, ...shared] : [...shared];
  if (track) tokens.push(['{track_title}', 'Original track name'], ['{track_language}', 'Track language'], ['{track_codec}', 'Output track codec']);

  function toggle() {
    if (position || !trigger.current) {
      setPosition(null);
      return;
    }
    const bounds = trigger.current.getBoundingClientRect();
    const viewport = document.documentElement;
    const below = viewport.clientHeight - bounds.bottom;
    const above = below < 260 && bounds.top > below;
    setPosition({
      left: Math.max(8, Math.min(bounds.right - 330, viewport.clientWidth - 338)),
      edge: above ? viewport.clientHeight - bounds.top + 4 : bounds.bottom + 4,
      above, maxHeight: Math.min(360, Math.max(64, (above ? bounds.top : below) - 12)),
    });
  }

  useEffect(() => {
    if (!position) return;
    menu.current?.querySelector<HTMLElement>('input, button:not(:disabled)')?.focus();
    function dismiss(event: Event) {
      const target = event.target;
      if (target instanceof Node && (menu.current?.contains(target) || trigger.current?.contains(target))) return;
      setPosition(null);
    }
    document.addEventListener('pointerdown', dismiss);
    window.addEventListener('resize', dismiss);
    window.addEventListener('scroll', dismiss, true);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      window.removeEventListener('resize', dismiss);
      window.removeEventListener('scroll', dismiss, true);
    };
  }, [position]);

  const props = {
    id, value, placeholder, maxLength,
    ref: (element: HTMLInputElement | HTMLTextAreaElement | null) => {
      field.current = element;
      fieldRef?.(element);
    },
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onChange(event.target.value),
  };
  return <div className={className ? `field ${className}` : 'field'}>
    <label htmlFor={id}>{label}</label>
    <div className="format-field">
      {rows === undefined ? <input {...props} /> : <textarea {...props} rows={rows} />}
      <button type="button" className="format-trigger" ref={trigger}
        aria-label={`Formatting options for ${label}`} aria-expanded={!!position} aria-controls={position ? `${id}-tokens` : undefined}
        title="Formatting options" onClick={toggle} onKeyDown={event => {
          if (event.key === 'ArrowDown' && !position) {
            event.preventDefault();
            toggle();
          }
        }}><code aria-hidden="true">{'{ }'}</code></button>
    </div>
    {position && createPortal(<div className="format-menu" ref={menu} id={`${id}-tokens`} role="group" aria-label={`Tokens for ${label}`}
      style={{ left: position.left, maxHeight: position.maxHeight, [position.above ? 'bottom' : 'top']: position.edge }}
      onBlur={event => {
        const next = event.relatedTarget;
        if (next && !event.currentTarget.contains(next) && next !== trigger.current) setPosition(null);
      }}
      onKeyDown={event => {
        if (event.key === 'Escape') {
          event.preventDefault();
          setPosition(null);
          trigger.current?.focus();
        }
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          event.preventDefault();
          const options = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('input, button:not(:disabled)'));
          const index = options.indexOf(document.activeElement as HTMLElement);
          options[(index + (event.key === 'ArrowDown' ? 1 : options.length - 1)) % options.length]?.focus();
        }
      }}>
      {formatting && <label className="check-row">
        <input type="checkbox" checked={formatting.enabled} onChange={event => formatting.onChange(event.target.checked)} />
        Format title and tag values
      </label>}
      <div className="format-options">
        {tokens.map(([token, description]) => <button type="button" key={token} aria-label={`Insert ${token}`}
          disabled={formatting?.enabled === false} onClick={() => {
            insertToken(value, token, field.current, onChange);
            setPosition(null);
          }}>
          <code>{token}</code><span>{description}</span>
        </button>)}
      </div>
      <small>Use {'{{ and }}'} for literal braces.</small>
    </div>, trigger.current?.closest('.workspace-frame') ?? document.body)}
  </div>;
}

function insertToken(value: string, token: string, input: HTMLInputElement | HTMLTextAreaElement | null,
                     onChange: (value: string) => void) {
  const start = input?.selectionStart ?? value.length;
  const end = input?.selectionEnd ?? start;
  onChange(value.slice(0, start) + token + value.slice(end));
  window.requestAnimationFrame(() => {
    input?.focus();
    input?.setSelectionRange(start + token.length, start + token.length);
  });
}
