import { useState } from "react";
import { figmaContent } from "../data/reports";
import { activeReportDay, setActiveReportDay } from "../features/report";
import { render } from "../features/workspace";
import { monthDays } from "./monthData";

// 리포트가 있는 달(샘플은 2026년 11월)
const REPORT_YEAR = 2026;
const REPORT_MONTH = 11;
const years = [2025, 2026, 2027];
// 하루 수집 건수 → 색 단계(0: 없음, 1: 1~3, 2: 4~6, 3: 7~9, 4: 10건 이상)
const levelOf = (n) => (n === 0 ? 0 : n <= 3 ? 1 : n <= 6 ? 2 : n <= 9 ? 3 : 4);

// 홈의 리포트 달력. 연·월을 고를 수 있고, 날짜를 누르면 홈의 수집 소식·AI 전체 요약이 그날 것으로 바뀐다.
export function HomeCalendar() {
  const [year, setYear] = useState(REPORT_YEAR);
  const [month, setMonth] = useState(REPORT_MONTH);
  const hasReports = year === REPORT_YEAR && month === REPORT_MONTH;
  const counts = hasReports ? monthDays() : [];
  const lastDay = new Date(year, month, 0).getDate();
  const firstWeekday = new Date(year, month - 1, 1).getDay();
  return (
    <section className="home-calendar" aria-label="리포트 달력">
      <h2>
        <select
          className="calendar-select"
          aria-label="월 선택"
          value={month}
          onChange={(e) => setMonth(Number(e.target.value))}
        >
          {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
            <option key={m} value={m}>
              {m}월
            </option>
          ))}
        </select>
        <select
          className="calendar-select calendar-year"
          aria-label="연도 선택"
          value={year}
          onChange={(e) => setYear(Number(e.target.value))}
        >
          {years.map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
      </h2>
      <div className="home-calendar-grid">
        {["일", "월", "화", "수", "목", "금", "토"].map((d) => (
          <span className="muted" key={d}>
            {d}
          </span>
        ))}
        {Array.from({ length: firstWeekday }, (_, i) => (
          <span key={"blank" + i} aria-hidden="true" />
        ))}
        {Array.from({ length: lastDay }, (_, i) => i + 1).map((d) =>
          hasReports && figmaContent.reports[d] ? (
            <button
              type="button"
              key={d}
              className="heat"
              data-level={levelOf(counts[d - 1] ?? 0)}
              title={`${month}/${d} · ${counts[d - 1] ?? 0}건`}
              aria-pressed={d === activeReportDay}
              aria-label={`${month}월 ${d}일 수집 소식 보기`}
              onClick={() => {
                setActiveReportDay(d);
                render();
              }}
            >
              {d}
            </button>
          ) : counts[d - 1] !== undefined ? (
            <span
              key={d}
              className="heat"
              data-level={levelOf(counts[d - 1])}
              title={`${month}/${d} · ${counts[d - 1]}건`}
            >
              {d}
            </span>
          ) : (
            <span key={d} className="muted">
              {d}
            </span>
          ),
        )}
      </div>
    </section>
  );
}
