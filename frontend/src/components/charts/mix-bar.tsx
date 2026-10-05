const TONES = [
  "bg-chart-1",
  "bg-chart-2",
  "bg-chart-3",
  "bg-chart-4",
  "bg-chart-5",
  "bg-chart-6",
  "bg-chart-7",
] as const;

/** One segmented bar with a legend: share of a whole (sales by channel). */
export function MixBar({
  parts,
  label,
}: {
  parts: readonly { key: string; name: string; amount: number; display: string }[];
  label: string;
}) {
  const total = parts.reduce((sum, p) => sum + p.amount, 0);
  return (
    <div className="flex flex-col gap-4">
      <div
        role="img"
        aria-label={label}
        className="flex h-3 w-full gap-0.5 overflow-hidden rounded-full bg-surface-sunken"
      >
        {parts.map((p, i) => (
          <span
            key={p.key}
            className={TONES[i % TONES.length]}
            style={{ width: `${total > 0 ? (p.amount / total) * 100 : 0}%` }}
          />
        ))}
      </div>
      <ul className="flex flex-col gap-2">
        {parts.map((p, i) => (
          <li key={p.key} className="flex items-center gap-2 text-body">
            <span aria-hidden className={`size-2.5 rounded-full ${TONES[i % TONES.length]}`} />
            <span className="text-muted">{p.name}</span>
            <span className="tabular ml-auto font-medium">{p.display}</span>
            <span className="tabular w-12 text-right text-caption text-muted">
              {total > 0 ? `${Math.round((p.amount / total) * 100)}%` : "0%"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
