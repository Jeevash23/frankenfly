// Only draw the known paired comparisons. Older or malformed summaries keep their Markdown.
export type MazeMetric = 'loss' | 'brier' | 'accuracy';
export type MazeRow = {
  cohort: string;
  records: number;
  choices: number;
} & Record<`${'reference' | 'updated'}_${MazeMetric}`, number>;
export type LegMode = 'change' | 'signed' | 'unsigned' | 'direct';
export const legs = ['front_leg', 'middle_leg', 'hind_leg'] as const;
export type LegRow = {line: string; flies: number; pulses: number} & Record<
  `${LegMode}_${(typeof legs)[number]}`,
  number
>;
type Status = 'exploratory' | 'pass' | 'fail' | 'inconclusive';
type Recorded =
  {kind: 'maze'; status: Status; rows: MazeRow[]} | {kind: 'legs'; status: Status; rows: LegRow[]};
const isNumber = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);
const isCount = (x: unknown) => isNumber(x) && Number.isSafeInteger(x) && x > 0;
const isRow = (x: unknown): x is Record<string, unknown> =>
  !!x && typeof x === 'object' && !Array.isArray(x);
const isLabel = (x: unknown) => typeof x === 'string' && x.trim().length > 0 && x.length < 48;

function isMazeRow(x: unknown): x is MazeRow {
  if (!isRow(x) || !isLabel(x.cohort) || !isCount(x.records) || !isCount(x.choices)) return false;
  return ['reference', 'updated'].every((name) =>
    ['loss', 'brier', 'accuracy'].every((metric) => {
      const v = x[`${name}_${metric}`];
      return isNumber(v) && v >= 0 && (metric === 'loss' ? v < 100 : v <= 1);
    }),
  );
}

function isLegRow(x: unknown): x is LegRow {
  if (!isRow(x) || !isLabel(x.line) || !isCount(x.flies) || !isCount(x.pulses)) return false;
  return ['change', 'signed', 'unsigned', 'direct'].every((mode) => {
    const values = legs.map((leg) => x[`${mode}_${leg}`]);
    return (
      values.every(isNumber) &&
      values.every((v) => v >= (mode === 'change' ? -1 : 0) && v <= 1.0000001) &&
      (mode === 'change' || Math.abs(values.reduce((a, b) => a + b, 0) - 1) < 1e-6)
    );
  });
}

export function asRecorded(command: string | null, summary: unknown): Recorded | null {
  if (!isRow(summary) || summary.command !== command) return null;
  const {status, phase, rows} = summary;
  if (
    !Array.isArray(rows) ||
    !rows.length ||
    rows.length > 5 ||
    (status !== 'exploratory' &&
      status !== 'pass' &&
      status !== 'fail' &&
      status !== 'inconclusive') ||
    (status === 'exploratory' ? phase !== 'development' : phase !== 'confirmation')
  )
    return null;
  if (
    command === 'maze-study' &&
    rows.every(isMazeRow) &&
    new Set(rows.map((r) => r.cohort)).size === rows.length
  ) {
    if (status === 'inconclusive') {
      const {completed, required} = summary;
      if (
        !isRow(summary.failure) ||
        !Array.isArray(required) ||
        required.length !== 3 ||
        !required.every(isLabel) ||
        new Set(required).size !== 3 ||
        !Array.isArray(completed) ||
        completed.length !== rows.length ||
        rows.length >= required.length ||
        !rows.every((r, i) => r.cohort === completed[i] && r.cohort === required[i])
      )
        return null;
    } else if (rows.length !== (status === 'exploratory' ? 1 : 3)) return null;
    return {kind: 'maze', status, rows};
  }
  if (
    command === 'leg-response' &&
    status !== 'inconclusive' &&
    (status === 'exploratory' || rows.length === 5) &&
    rows.every(isLegRow) &&
    new Set(rows.map((r) => r.line)).size === rows.length
  )
    return {kind: 'legs', status, rows};
  return null;
}

// Compare signed and unsigned models in the same units as the easy controls.
export function legComparisons(summary: unknown) {
  if (
    !isRow(summary) ||
    summary.command !== 'leg-response' ||
    !isRow(summary.scores) ||
    !isRow(summary.baselines)
  )
    return [];
  const {signed, unsigned} = summary.scores;
  if (!isRow(signed) || !isRow(unsigned)) return [];
  const scores = [
    signed.similarity,
    unsigned.similarity,
    signed.direct,
    summary.baselines.grooming,
  ];
  if (!scores.every(isNumber) || scores.some((x) => Math.abs(x) > 1.0000001)) return [];
  return ['Signed', 'Unsigned', 'Direct', 'Grooming prior'].map((label, i) => ({
    label,
    value: scores[i],
  }));
}

export function mazeChange(row: MazeRow, metric: MazeMetric) {
  const reference = row[`reference_${metric}`];
  const updated = row[`updated_${metric}`];
  return {reference, updated, gain: (reference - updated) * (metric === 'accuracy' ? -1 : 1)};
}
