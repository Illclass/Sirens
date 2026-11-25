export function Worksites() {
  return (
    <svg
      className="paired-model"
      viewBox="0 0 2172 724"
      role="group"
      aria-label="양주 철골의 이동 구간은 빨강, 광주 컨베이어의 측면 철판은 파랑으로 표시한 비교 모형"
    >
      <defs>
        <image
          id="case-model"
          href="/assets/briefing-worksites.webp"
          width="2172"
          height="724"
        />
        <clipPath id="yangju-half">
          <rect width="1100" height="724" />
        </clipPath>
        <clipPath id="gwangju-half">
          <rect x="1100" width="1072" height="724" />
        </clipPath>
        <filter id="steel-red" colorInterpolationFilters="sRGB">
          <feColorMatrix values="0 0 1 0 0  .88 .12 0 0 0  .8 0 .2 0 0  0 0 0 1 0" />
        </filter>
        <filter id="plate-orange" colorInterpolationFilters="sRGB">
          <feColorMatrix values="0 .79 .21 0 0  0 .91 .09 0 0  0 .19 .81 0 0  0 0 0 1 0" />
        </filter>
      </defs>
      <use
        href="#case-model"
        clipPath="url(#yangju-half)"
        filter="url(#steel-red)"
      />
      <use
        href="#case-model"
        clipPath="url(#gwangju-half)"
        filter="url(#plate-orange)"
      />
    </svg>
  );
}
