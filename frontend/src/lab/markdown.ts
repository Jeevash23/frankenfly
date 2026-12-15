// A small Markdown reader for toolkit reports: headings, paragraphs, lists, fenced code and pipe
// tables, with `code`, **bold** and *italic* inside. It returns blocks of plain text; the page
// renders them as React text, so nothing in a report is ever read as HTML.

export type Inline = {text: string; code?: boolean; strong?: boolean; em?: boolean};
export type Block =
  | {kind: 'heading'; level: number; text: Inline[]}
  | {kind: 'paragraph'; text: Inline[]}
  | {kind: 'list'; ordered: boolean; items: Inline[][]}
  | {kind: 'code'; text: string}
  | {kind: 'table'; head: Inline[][]; rows: Inline[][][]; align: ('left' | 'right')[]};

export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  const pattern = /`([^`]+)`|\*\*([^*]+)\*\*|(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])/g;
  let last = 0;
  for (const m of text.matchAll(pattern)) {
    if (m.index! > last) out.push({text: text.slice(last, m.index)});
    if (m[1] !== undefined) out.push({text: m[1], code: true});
    else if (m[2] !== undefined) out.push({text: m[2], strong: true});
    else out.push({text: m[3], em: true});
    last = m.index! + m[0].length;
  }
  if (last < text.length) out.push({text: text.slice(last)});
  return out;
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split(/(?<!\\)\|/)
    .map((c) => c.trim().replace(/\\\|/g, '|'));

const isRule = (line: string) => /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/.test(line);

export function parseMarkdown(source: string): Block[] {
  const lines = source.replace(/\r\n?/g, '\n').split('\n');
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    const fence = line.match(/^\s*```/);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
      i++;
      blocks.push({kind: 'code', text: body.join('\n')});
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      blocks.push({kind: 'heading', level: heading[1].length, text: inline(heading[2].trim())});
      i++;
      continue;
    }
    if (line.trim().startsWith('|') && i + 1 < lines.length && isRule(lines[i + 1])) {
      const head = cells(line);
      const align = cells(lines[i + 1]).map((c) =>
        c.endsWith(':') && !c.startsWith(':') ? 'right' : 'left',
      ) as ('left' | 'right')[];
      i += 2;
      const rows: Inline[][][] = [];
      while (i < lines.length && lines[i].trim().startsWith('|'))
        rows.push(cells(lines[i++]).map(inline));
      // Numbers read better right-aligned, as in a printed table.
      const numeric = head.map(
        (_, c) =>
          rows.length > 0 &&
          rows.every((r) =>
            /^[−+-]?[\d.,]+(e[−+-]?\d+)?%?$|^—$|^$/.test(r[c]?.map((x) => x.text).join('') ?? ''),
          ),
      );
      blocks.push({
        kind: 'table',
        head: head.map(inline),
        rows,
        align: align.map((a, c) => (numeric[c] ? 'right' : a)),
      });
      continue;
    }
    const bullet = /^\s*(?:[-*+]|\d+[.)])\s+/;
    if (bullet.test(line)) {
      const ordered = /^\s*\d/.test(line);
      const items: Inline[][] = [];
      while (i < lines.length && bullet.test(lines[i])) {
        let text = lines[i++].replace(bullet, '');
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !bullet.test(lines[i]))
          text += ` ${lines[i++].trim()}`;
        items.push(inline(text));
      }
      blocks.push({kind: 'list', ordered, items});
      continue;
    }
    const body: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*```/.test(lines[i]) &&
      !/^#{1,6}\s/.test(lines[i]) &&
      !bullet.test(lines[i]) &&
      !(lines[i].trim().startsWith('|') && i + 1 < lines.length && isRule(lines[i + 1]))
    )
      body.push(lines[i++].trim());
    blocks.push({kind: 'paragraph', text: inline(body.join(' '))});
  }
  return blocks;
}
