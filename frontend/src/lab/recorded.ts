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
export type OdorRow = {
  fly: string;
  date: string;
  odors: number;
  specific: number;
  general: number;
  combined: number;
  optical: number;
  two_ranks: number;
  strongest?: number;
};
export type OdorComparison = {
  kind: 'odor';
  status: Status;
  rows: OdorRow[];
  gain: number;
  interval: [number, number];
  dates: number;
  met: number;
  total: number;
  external?: string;
};
type Status = 'exploratory' | 'pass' | 'fail' | 'inconclusive';
type Recorded =
  | OdorComparison
  | {kind: 'maze'; status: Status; rows: MazeRow[]}
  | {kind: 'legs'; status: Status; rows: LegRow[]};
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

function isOdorRow(x: unknown): x is OdorRow {
  if (
    !isRow(x) ||
    !isLabel(x.fly) ||
    typeof x.date !== 'string' ||
    !/^20\d\d-\d\d-\d\d$/.test(x.date) ||
    !isNumber(x.odors) ||
    !isCount(x.odors) ||
    x.odors < 5 ||
    x.odors > 12
  )
    return false;
  const values = [x.combined, x.specific, x.general, x.optical, x.two_ranks];
  return values.every(isNumber) && values.every((v) => v >= 0 && v <= 2);
}

const transferReferences = {
  specific: 'Same odor with blank',
  general: 'Other odors with blank',
  peak_adjusted: 'Same odor, blank and peak criterion',
  specific_plain: 'Same response features',
  general_plain: 'Other response features',
  specific_no_blank: 'Same odor with pre-pulse controls',
  general_no_blank: 'Other odors with pre-pulse controls',
  optical: 'Blank and pre-pulse controls',
  pre: 'Pre-pulse variation',
  same_rank: 'Scaled same rank',
  other_mean: 'Mean of other ranks',
  detected: 'Peak above threshold',
  repeat: 'Earlier rank',
  zero: 'Midrank',
};

function asTransfer(
  summary: Record<string, unknown>,
  rows: unknown[],
  status: Status,
): OdorComparison | null {
  const {nominal, dates, records, rules} = summary;
  const development = status === 'exploratory';
  const total = development ? 6 : 7;
  if (
    !isRow(nominal) ||
    !isRow(rules) ||
    status === 'inconclusive' ||
    records !== (development ? 11 : 6) ||
    rows.length !== records ||
    dates !== (development ? 7 : 5) ||
    !rows.every(isRow)
  )
    return null;
  const {gain, best, interval} = nominal;
  const checks = Object.values(rules);
  const met = checks.filter((x) => x === true).length;
  if (
    typeof best !== 'string' ||
    !Object.hasOwn(transferReferences, best) ||
    !isNumber(gain) ||
    !Array.isArray(interval) ||
    interval.length !== 2 ||
    !interval.every(isNumber) ||
    interval[0] > interval[1] ||
    interval.some((v) => Math.abs(v) > 2) ||
    checks.length !== total ||
    checks.some((v) => typeof v !== 'boolean') ||
    (!development && (status === 'pass') !== (met === total)) ||
    rules['gain_at_least_0.001'] !== gain >= 0.001 ||
    rules.positive_interval !== interval[0] > 0
  )
    return null;
  const refs = Object.keys(transferReferences);
  const converted: OdorRow[] = [];
  const means: Record<string, number> = {};
  for (const row of rows) {
    const {recording, group, odors, combined, specific, general, optical, two_ranks} = row;
    const strongest = row[best];
    if (
      typeof recording !== 'string' ||
      !isLabel(recording) ||
      typeof group !== 'string' ||
      !(development ? /^20\d{2}-\d{2}-\d{2}$/.test(group) : /^\d{6}(\d{2})?$/.test(group)) ||
      (!development && recording.split('_')[0] !== group) ||
      !isNumber(odors) ||
      !isCount(odors) ||
      odors < 5 ||
      odors > 12 ||
      !isNumber(combined) ||
      !isNumber(specific) ||
      !isNumber(general) ||
      !isNumber(optical) ||
      !isNumber(two_ranks) ||
      !isNumber(strongest) ||
      Math.min(combined, two_ranks) < 0 ||
      Math.max(combined, two_ranks) > 2
    )
      return null;
    for (const name of refs) {
      const v = row[name];
      if (!isNumber(v) || v < 0 || v > 2) return null;
      means[name] = (means[name] ?? 0) + (v - combined) / records;
    }
    converted.push({
      fly: recording,
      date: group,
      odors,
      combined,
      specific,
      general,
      optical,
      two_ranks,
      strongest,
    });
  }
  if (
    new Set(converted.map((r) => r.fly)).size !== records ||
    new Set(converted.map((r) => r.date)).size !== dates ||
    Math.abs(gain - means[best]) > 1e-9 ||
    Math.abs(gain - Math.min(...Object.values(means))) > 1e-9
  )
    return null;
  return {
    kind: 'odor',
    status,
    rows: converted,
    gain,
    interval: [interval[0], interval[1]],
    dates,
    met,
    total,
    external: transferReferences[best as keyof typeof transferReferences],
  };
}

function asOdor(
  summary: Record<string, unknown>,
  rows: unknown[],
  status: Status,
): OdorComparison | null {
  if (summary.study === 'cross-study') return asTransfer(summary, rows, status);
  if (summary.study !== undefined) return null;
  const {channels, dates, rules} = summary;
  const development = status === 'exploratory';
  if (
    status === 'inconclusive' ||
    (development ? rows.length !== 11 : rows.length < 8 || rows.length > 9) ||
    summary.flies !== rows.length ||
    !rows.every(isOdorRow) ||
    new Set(rows.map((r) => r.fly)).size !== rows.length ||
    !isNumber(dates) ||
    dates < 6 ||
    dates !== new Set(rows.map((r) => r.date)).size ||
    !isRow(channels) ||
    !isRow(channels.cell) ||
    !isRow(rules)
  )
    return null;
  const {gain, interval} = channels.cell;
  const checks = Object.values(rules);
  const met = checks.filter((v) => v === true).length;
  const difference = (key: 'specific' | 'general') =>
    rows.reduce((s, r) => s + r[key] - r.combined, 0) / rows.length;
  if (
    checks.length !== 7 ||
    checks.some((v) => typeof v !== 'boolean') ||
    (!development && (status === 'pass') !== (met === 7)) ||
    !isNumber(gain) ||
    Math.abs(gain - Math.min(difference('specific'), difference('general'))) > 1e-9 ||
    !Array.isArray(interval) ||
    interval.length !== 2 ||
    !interval.every(isNumber) ||
    interval[0] > interval[1] ||
    interval.some((v) => Math.abs(v) > 2) ||
    rules['gain_at_least_0.001'] !== gain >= 0.001 ||
    rules.positive_interval !== interval[0] > 0
  )
    return null;
  return {
    kind: 'odor',
    status,
    rows,
    dates,
    gain,
    interval: [interval[0], interval[1]],
    met,
    total: 7,
  };
}

export function asRecorded(command: string | null, summary: unknown): Recorded | null {
  if (!isRow(summary) || summary.command !== command) return null;
  const {status, phase, rows} = summary;
  if (
    !Array.isArray(rows) ||
    !rows.length ||
    rows.length > (command === 'odor-rank' ? 11 : 5) ||
    (status !== 'exploratory' &&
      status !== 'pass' &&
      status !== 'fail' &&
      status !== 'inconclusive') ||
    (status === 'exploratory' ? phase !== 'development' : phase !== 'confirmation')
  )
    return null;
  if (command === 'odor-rank') return asOdor(summary, rows, status);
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
