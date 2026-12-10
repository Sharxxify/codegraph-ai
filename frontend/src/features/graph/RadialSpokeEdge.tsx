import { BaseEdge, EdgeLabelRenderer, type EdgeProps } from "@xyflow/react";

export interface RadialSpokeEdgeData extends Record<string, unknown> {
  relationshipType: string;
  color: string;
  sourceRadius: number;
  targetRadius: number;
  showLabel: boolean;
  dimmed: boolean;
}

/**
 * Straight radial spoke edge between circular hub and outer nodes.
 * Trims the line cleanly at each circle's circumference and renders a subtle
 * hub-side connector ring dot inspired by hub-and-spoke diagrams.
 */
export function RadialSpokeEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  data,
  selected,
}: EdgeProps) {
  const edgeData = data as RadialSpokeEdgeData | undefined;
  const color = edgeData?.color ?? "#818cf8";
  const srcR = edgeData?.sourceRadius ?? 42;
  const tgtR = edgeData?.targetRadius ?? 42;
  const showLabel = Boolean(edgeData?.showLabel || selected);
  const dimmed = Boolean(edgeData?.dimmed && !selected);

  const dx = targetX - sourceX;
  const dy = targetY - sourceY;
  const dist = Math.hypot(dx, dy) || 1;
  const ux = dx / dist;
  const uy = dy / dist;

  // Trim line cleanly to circle boundaries with slight breathing room
  const padStart = Math.min(srcR + 6, dist * 0.4);
  const padEnd = Math.min(tgtR + 6, dist * 0.4);

  const sx = sourceX + ux * padStart;
  const sy = sourceY + uy * padStart;
  const tx = targetX - ux * padEnd;
  const ty = targetY - uy * padEnd;

  const midX = (sx + tx) / 2;
  const midY = (sy + ty) / 2;

  // Hub-side endpoint dot (sits on whichever end is the larger center hub)
  const dotX = srcR >= tgtR ? sx : tx;
  const dotY = srcR >= tgtR ? sy : ty;
  const tipX = srcR >= tgtR ? tx : sx;
  const tipY = srcR >= tgtR ? ty : sy;

  const path = `M ${sx} ${sy} L ${tx} ${ty}`;

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        style={{
          stroke: color,
          strokeWidth: showLabel ? 2.4 : 1.75,
          opacity: dimmed ? 0.16 : 0.85,
        }}
      />
      {/* Hub-side ring dot */}
      <circle
        cx={dotX}
        cy={dotY}
        r={4}
        fill="#09090b"
        stroke={color}
        strokeWidth={2}
        opacity={dimmed ? 0.16 : 0.95}
      />
      {/* Outer-side terminal dot */}
      <circle
        cx={tipX}
        cy={tipY}
        r={2.5}
        fill={color}
        opacity={dimmed ? 0.16 : 0.85}
      />

      {showLabel && edgeData?.relationshipType && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${midX}px, ${midY}px)`,
              pointerEvents: "none",
            }}
            className="rounded border border-zinc-700 bg-zinc-950/95 px-1.5 py-0.5 text-[10px] font-mono text-zinc-200 shadow"
          >
            {edgeData.relationshipType}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
