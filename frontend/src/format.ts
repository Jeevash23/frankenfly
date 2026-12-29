// Fixed-decimal readouts; a dash stands in for a value that has not arrived yet.
export const fmt = (value: number | undefined, digits = 2) =>
  value === undefined ? '—' : value.toFixed(digits);

// "15 Dec 2026, 12:47", in the reader's time zone.
export function when(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// "15 Dec 2026", for times old enough that the hour says nothing.
export const day = (iso: string): string => when(iso).split(',')[0];
