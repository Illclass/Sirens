export function donutGradient(sectors, total) {
  let offset = 0;
  const stops = sectors
    .filter((group) => group.count)
    .map(({ count, color }, i, groups) => {
      const start = offset;
      offset += (count / total) * 100;
      const next = groups[Math.min(i + 1, groups.length - 1)].color;
      const edge = Math.min(0.22, (offset - start) / 8);
      return `white ${start}%, ${color} ${start + edge}%, color-mix(in srgb, ${color} 76%, ${next}) ${offset - edge}%, white ${offset}%`;
    });
  return total ? `conic-gradient(${stops.join(",")})` : "#dce4ef";
}
