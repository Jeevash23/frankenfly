import type {MouseEvent} from 'react';
import {useHighlight} from './useHighlight';
import './highlight.css';

// The highlight's one mark, the same on every page: a small red diamond. Its shape says it as well
// as its colour, and screen readers hear "highlighted".
const DIAMOND = 'M5 0.9 9.1 5 5 9.1 0.9 5Z';

export function HighlightMark({title = 'Highlighted'}: {title?: string}) {
  return (
    <span className="hl-mark" role="img" aria-label="highlighted" title={title}>
      <svg viewBox="0 0 10 10" aria-hidden>
        <path d={DIAMOND} />
      </svg>
    </span>
  );
}

// The mark inside a drawing, centred on (x, y).
export function SvgMark({x, y, size = 9}: {x: number; y: number; size?: number}) {
  const h = size / 2;
  return (
    <path
      className="hl-mark-svg"
      d={`M${x} ${y - h}L${x + h} ${y}L${x} ${y + h}L${x - h} ${y}Z`}
      aria-hidden
    />
  );
}

// A part's pick button: an empty diamond that fills red when the part is highlighted. Pointer and
// keyboard; its pressed state is announced.
export function PickButton({
  circuit,
  part,
  label,
  className = '',
}: {
  circuit: string | null | undefined;
  part: string;
  // What the part is called in the button's label, when not its name ("AOTU019, left").
  label?: string;
  className?: string;
}) {
  const highlight = useHighlight(circuit);
  if (!circuit) return null;
  const on = highlight.has(part);
  const toggle = (e: MouseEvent) => {
    e.stopPropagation();
    highlight.toggle(part);
  };
  return (
    <button
      type="button"
      className={`hl-pick${className ? ` ${className}` : ''}`}
      aria-pressed={on}
      aria-label={`Highlight ${label ?? part}`}
      title={on ? `Remove ${label ?? part} from the highlight` : `Highlight ${label ?? part}`}
      onClick={toggle}
    >
      <svg viewBox="0 0 10 10" aria-hidden>
        <path d={DIAMOND} />
      </svg>
    </button>
  );
}

// A part's name with the mark before it when it is highlighted, for lists and tables that are not
// the place to pick it.
export function MarkedName({
  circuit,
  part,
  children,
}: {
  circuit: string | null | undefined;
  part: string;
  children?: React.ReactNode;
}) {
  const highlight = useHighlight(circuit);
  return (
    <>
      {highlight.has(part) && <HighlightMark />}
      {children ?? part}
    </>
  );
}
