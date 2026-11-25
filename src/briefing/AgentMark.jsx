export function AgentMark() {
  return (
    <svg className="signal-mark" viewBox="0 0 56 56" aria-hidden="true">
      <circle className="halo" cx="28" cy="28" r="24" />
      <g className="sweep">
        <ellipse
          cx="28"
          cy="28"
          rx="24"
          ry="24"
          fill="none"
          stroke="url(#sirens-spectrum)"
          strokeWidth="1.9"
        />
      </g>
      <use
        href="#sirens-brand"
        x="10"
        y="20"
        width="36"
        height="16"
        fill="#19191C"
      />
    </svg>
  );
}
