import { useId, useState } from "react";
import { sourceColors } from "./issue";
import { kindLabel } from "./monthData";

export function CollectionDonut({ sectors, total, selectedKind, goToKind, headingPrefix, showTotal = false, disabledKinds = [] }) {
  const [hoveredKind, setHoveredKind] = useState(null);
  const [focusedKind, setFocusedKind] = useState(null);
  const highlightedKind = hoveredKind ?? focusedKind;
  let preceding = 0;
  const ringLabels = sectors.filter(({count}) => count > 0).map(({kind, count}) => {
    const start = preceding / total * 100;
    const angle = (preceding + count / 2) / total * Math.PI * 2;
    preceding += count;
    const dx = Math.sin(angle);
    const dy = -Math.cos(angle);
    return {
      kind, count, angle, start, share: count / total * 100,
      x: 50 + 52 * dx, y: 50 + 52 * dy,
      anchorX: Math.abs(dx) < 0.55 ? -50 : dx > 0 ? 0 : -100,
      anchorY: Math.abs(dx) < 0.55 ? (dy > 0 ? 0 : -100) : -50,
    };
  });
  const maskId = useId();
  const stops = ringLabels.map(({kind, start, share}) => ({
    color: sourceColors[kind], position: start + share / 2,
  }));
  const gradientStops = stops.length ? [
    {...stops.at(-1), position: stops.at(-1).position - 100},
    ...stops,
    {...stops[0], position: stops[0].position + 100},
  ] : [];
  const ringPaint = gradientStops.length
    ? `conic-gradient(${gradientStops.map(({color, position}) => `${color} ${position}%`).join(", ")})`
    : "#dedbe9";
  const crowdedLabels = ringLabels.length > 1 && ringLabels.some(({angle}, i) => {
    const next = ringLabels[i + 1]?.angle ?? ringLabels[0].angle + 2 * Math.PI;
    return next - angle < Math.PI / 4;
  });
  return (
    <div className="edition-donut" data-crowded={!showTotal && crowdedLabels} data-total-only={showTotal} role="group" aria-label="수집 유형별 목록으로 이동">
      <div className="donut-canvas"><svg xmlns="http://www.w3.org/2000/svg" className="donut-chart" viewBox="0 0 108 108" aria-hidden="true">
        <defs>
          <mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="108" height="108">
            <circle cx="54" cy="54" r="41.5" fill="none" stroke="white" strokeWidth="17" />
            <g transform="rotate(-90 54 54)" fill="none" pointerEvents="none" strokeLinecap="round">
              {ringLabels.map(({kind, start, share}) => {
                const active = highlightedKind === kind;
                // A zero-length dash with round caps is a dot of exactly the stroke width.
                const length = active ? share : 0;
                return <circle key={kind} className="donut-arc" stroke="white" opacity={active || ringLabels.length > 1 ? 1 : 0} cx="54" cy="54" r="51.7" pathLength="100"
                  strokeWidth=".95" strokeDasharray={length + " " + (100 - length)}
                  transform={`rotate(${start * 3.6} 54 54)`} />;
              })}
            </g>
          </mask>
        </defs>
        <foreignObject x="0" y="0" width="108" height="108" mask={`url(#${maskId})`} pointerEvents="none">
          <div style={{width: "100%", height: "100%", background: ringPaint}} />
        </foreignObject>
        {ringLabels.map(({kind, start, share}) => <circle key={kind} data-kind={kind} data-highlighted={highlightedKind === kind}
          onPointerEnter={() => setHoveredKind(kind)} onPointerLeave={() => setHoveredKind(null)}
          cx="54" cy="54" r="41.5" fill="none" pathLength="100" strokeWidth="17"
          stroke="transparent" strokeDasharray={share + " " + (100 - share)}
          strokeDashoffset={-start} transform="rotate(-90 54 54)" style={disabledKinds.includes(kind) ? { cursor: "default" } : undefined}
          onClick={() => { if (!disabledKinds.includes(kind)) goToKind(kind); }} />)}
      </svg>{showTotal && <strong className="donut-total" aria-label={`총 수집 ${total}건`}>{total}<small>건</small></strong>}</div>
      <div className="donut-labels">
        {ringLabels.map(({kind, count, x, y, anchorX, anchorY}) => <button type="button" className="donut-label" key={kind} disabled={disabledKinds.includes(kind)} onClick={() => goToKind(kind)}
          data-highlighted={highlightedKind === kind}
          onPointerEnter={() => setHoveredKind(kind)} onPointerLeave={() => setHoveredKind(null)}
          onFocus={() => setFocusedKind(kind)} onBlur={() => setFocusedKind(null)}
          aria-controls={headingPrefix + kind} aria-current={selectedKind === kind ? "location" : undefined}
          style={{ "--label-x": x + "%", "--label-y": y + "%", "--anchor-x": anchorX + "%", "--anchor-y": anchorY + "%", "--sector-color": sourceColors[kind] }}>
          <span className="donut-caption">{kindLabel[kind] || kind} {!showTotal && <b>{count}건</b>}</span>
        </button>)}
      </div>
    </div>
  );
}
