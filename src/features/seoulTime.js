// "오늘"은 서버(한국 시간) 기준이라, 브라우저 시간대와 상관없이 서울 날짜로 계산한다.
const fmt = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" });
export function seoulToday(now = new Date()) {
  const parts = Object.fromEntries(fmt.formatToParts(now).map((p) => [p.type, p.value]));
  return { year: Number(parts.year), month: Number(parts.month), day: Number(parts.day) };
}
