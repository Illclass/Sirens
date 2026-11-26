import { activeReportDay } from "../features/report";
import { monthDays } from "./monthData";

// 달력 카드 아래 "11월 수집 현황": 달력 칸의 색 단계 범례와 선택한 날까지의 누적 건수.
export function MonthOverview() {
  const total = monthDays()
    .slice(0, activeReportDay)
    .reduce((sum, n) => sum + n, 0);
  return (
    <section className="month-overview month-rail" aria-label="11월 수집 현황">
      <div className="heat-legend">
        <span>적음</span>
        <span className="heat-steps" aria-hidden="true">
          {[0, 1, 2, 3, 4].map((level) => (
            <u key={level} data-level={level} />
          ))}
        </span>
        <span>많음</span>
      </div>
      <p className="heat-total">
        <strong>11월 수집 현황</strong>
        <span>
          누적 <b>{total}건</b>
        </span>
      </p>
    </section>
  );
}
