import type { ReactNode } from "react";

type Cite = (n: number) => { href: string; onClick?: () => void } | null;

function inline(text: string, cite?: Cite): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\)|\[\d+\])/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (link) return <a key={index} className="text-focus underline" href={link[2]} target="_blank" rel="noreferrer">{link[1]}</a>;
    if (/^\[\d+\]$/.test(part)) {
      const target = cite?.(Number(part.slice(1, -1)));
      return (
        <sup key={index} className="text-focus">
          {target ? <a href={target.href} title="Open this source in the graph" onClick={(e) => { if (target.onClick) { e.preventDefault(); target.onClick(); } }}>{part}</a> : part}
        </sup>
      );
    }
    return part;
  });
}

/** Small markdown renderer for AI output: headings, bullet lists, paragraphs. No raw HTML is ever injected. */
export function Markdown({ text, cite }: { text: string; cite?: Cite }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={`l${blocks.length}`}>
          {list.map((item, index) => (
            <li key={index}>{inline(item, cite)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  let table: string[][] = [];
  const flushTable = () => {
    if (table.length) {
      const [head, ...body] = table;
      blocks.push(
        <table key={`t${blocks.length}`} style={{ borderCollapse: "collapse", margin: "6px 0 12px", fontSize: 13 }}>
          <thead><tr>{head.map((c, i) => <th key={i} style={{ textAlign: "left", padding: "4px 10px", borderBottom: "1px solid #d5dbd1" }}>{c}</th>)}</tr></thead>
          <tbody>{body.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} style={{ padding: "4px 10px", borderBottom: "1px solid #eef1e9" }}>{inline(c, cite)}</td>)}</tr>)}</tbody>
        </table>,
      );
      table = [];
    }
  };
  for (const line of text.split("\n")) {
    if (line.trim().startsWith("|")) {
      const cells = line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      if (!cells.every((c) => /^-+$/.test(c))) table.push(cells);
      continue;
    }
    flushTable();
    const bullet = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);
    if (bullet) {
      list.push(bullet[1]);
      continue;
    }
    flush();
    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    if (heading) {
      const Tag = (`h${heading[1].length}` as "h1" | "h2" | "h3");
      blocks.push(<Tag key={blocks.length}>{inline(heading[2], cite)}</Tag>);
    } else if (line.trim()) {
      blocks.push(<p key={blocks.length}>{inline(line, cite)}</p>);
    }
  }
  flush();
  flushTable();
  return <div className="md">{blocks}</div>;
}
