export interface ScatterPoint {
  mixBp: number;
  margin: number;
}

export interface ScatterLayout {
  width: number;
  height: number;
  pad: { left: number; right: number; top: number; bottom: number };
}

/**
 * Maps menu-matrix values to SVG coordinates: popularity (basis points of sales) across, margin per
 * plate up, with headroom beyond both thresholds so the dividers never sit on an edge.
 */
export function scatterScales(
  points: readonly ScatterPoint[],
  xThreshold: number,
  yThreshold: number,
  { width, height, pad }: ScatterLayout,
) {
  const xMax = Math.max(xThreshold * 1.6, ...points.map((p) => p.mixBp)) * 1.1 || 1;
  const yMin = Math.min(0, ...points.map((p) => p.margin));
  const yMax = Math.max(yThreshold * 1.4, ...points.map((p) => p.margin)) * 1.2 || 1;
  const sx = (v: number) => pad.left + (v / xMax) * (width - pad.left - pad.right);
  const sy = (v: number) => height - pad.bottom - ((v - yMin) / (yMax - yMin || 1)) * (height - pad.top - pad.bottom);
  return { sx, sy };
}
