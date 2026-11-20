export default function Wordmark({ light = false }) {
  return (
    <svg
      className="sirens-wordmark"
      viewBox="73 328 741 277"
      role="img"
      aria-label="SIRENS"
    >
      <use
        href="/assets/wordmark.svg#mark"
        fill={light ? "white" : "#172b49"}
      />
    </svg>
  );
}
