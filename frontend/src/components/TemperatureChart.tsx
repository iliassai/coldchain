import type { HistoryRow } from "../types";

interface Props {
  rows: HistoryRow[];
  min: number;
  max: number;
}

const WIDTH = 640;
const HEIGHT = 220;
const PAD = 24;

export function TemperatureChart({ rows, min, max }: Props) {
  if (rows.length === 0) return null;

  const points = [...rows]
    .sort((a, b) => new Date(a.measured_at).getTime() - new Date(b.measured_at).getTime())
    .map((row) => ({ t: new Date(row.measured_at).getTime(), v: Number(row.temperature) }));

  const temperatures = points.map((point) => point.v);
  const low = Math.min(min, ...temperatures) - 1;
  const high = Math.max(max, ...temperatures) + 1;
  const first = points[0].t;
  const last = points[points.length - 1].t;
  const span = Math.max(1, last - first);

  const x = (t: number) => PAD + ((t - first) / span) * (WIDTH - PAD * 2);
  const y = (v: number) => HEIGHT - PAD - ((v - low) / (high - low)) * (HEIGHT - PAD * 2);

  const line = points.map((point) => `${x(point.t)},${y(point.v)}`).join(" ");

  return (
    <svg
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      className="h-56 w-full rounded-lg border border-slate-200 bg-white"
      role="img"
      aria-label="Évolution de la température"
    >
      <rect
        x={PAD}
        y={y(max)}
        width={WIDTH - PAD * 2}
        height={Math.max(0, y(min) - y(max))}
        className="fill-emerald-50"
      />
      <line x1={PAD} x2={WIDTH - PAD} y1={y(max)} y2={y(max)} className="stroke-emerald-500" strokeDasharray="4 4" />
      <line x1={PAD} x2={WIDTH - PAD} y1={y(min)} y2={y(min)} className="stroke-emerald-500" strokeDasharray="4 4" />
      <polyline points={line} fill="none" strokeWidth={2.5} className="stroke-slate-800" />
      {points.map((point) => (
        <circle key={`${point.t}-${point.v}`} cx={x(point.t)} cy={y(point.v)} r={3} className="fill-slate-800" />
      ))}
      <text x={PAD} y={HEIGHT - 4} className="fill-slate-500 text-[11px]">
        {new Date(first).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}
      </text>
      <text x={WIDTH - PAD} y={HEIGHT - 4} textAnchor="end" className="fill-slate-500 text-[11px]">
        {new Date(last).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}
      </text>
      <text x={PAD + 6} y={y(max) - 6} className="fill-emerald-700 text-[11px]">
        max {max} °C
      </text>
      <text x={PAD + 6} y={y(min) + 14} className="fill-emerald-700 text-[11px]">
        min {min} °C
      </text>
    </svg>
  );
}
