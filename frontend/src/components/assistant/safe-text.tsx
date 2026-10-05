import type { ReactNode } from "react";

import { parseMarkdown, type Inline } from "@/lib/assistant/markdown";

function runs(inline: Inline[]): ReactNode[] {
  return inline.map((run, i) =>
    run.kind === "bold" ? (
      <strong key={i}>{run.text}</strong>
    ) : run.kind === "code" ? (
      <code key={i} className="rounded-sm bg-surface-sunken px-1 font-mono text-label">
        {run.text}
      </code>
    ) : (
      <span key={i}>{run.text}</span>
    ),
  );
}

/**
 * Assistant output is untrusted: it is parsed into plain runs and rendered as React text, never
 * as HTML, and links are never made clickable.
 */
export function SafeText({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-2 text-body break-words">
      {parseMarkdown(text).map((block, i) => {
        if (block.kind === "heading") {
          return (
            <p key={i} className="font-semibold">
              {runs(block.inline)}
            </p>
          );
        }
        if (block.kind === "list") {
          const List = block.ordered ? "ol" : "ul";
          return (
            <List key={i} className={block.ordered ? "ml-5 list-decimal" : "ml-5 list-disc"}>
              {block.items.map((item, j) => (
                <li key={j}>{runs(item)}</li>
              ))}
            </List>
          );
        }
        return <p key={i}>{runs(block.inline)}</p>;
      })}
    </div>
  );
}
