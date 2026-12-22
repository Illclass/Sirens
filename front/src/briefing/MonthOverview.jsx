import { monthCollected, monthLabel } from "./monthData";

// 달력 카드 아래 "수집 현황": 달력 칸의 색 단계 범례와 보고 있는 달의 누적 건수.
// 서버 모드는 서버가 준 한 달 합계(total)를 쓰므로, 달력에서 다른 날을 눌러도 누적은 바뀌지 않는다.
export function MonthOverview({ showTotal = true }) {
  const total = monthCollected();
  const label = monthLabel();
  return (
    <section className="month-overview month-rail" aria-label={`${label} 수집 현황`}>
      <div className="heat-legend">
        <span>0건</span>
        <span className="heat-steps" aria-hidden="true">
          {[0, 1, 2, 3, 4].map((level) => (
            <u key={level} data-level={level} />
          ))}
        </span>
        <span>10건 이상</span>
      </div>
      {showTotal && <p className="heat-total">
        <strong>{label} 수집 현황</strong>
        <span>
          누적 <b>{total}건</b>
        </span>
      </p>}
    </section>
  );
}
