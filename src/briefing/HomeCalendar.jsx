import { useEffect, useId, useRef } from "react";
import { activeReportDay } from "../features/report";
import { render } from "../features/workspace";
import { isServerNews } from "../features/newsApi";
import { isDayOpen, monthDays, selectBriefingDay, setViewMonth, viewMonth } from "./monthData";

// 샘플(데모)은 2026년 11월에만 리포트가 있고, 서버 모드는 어느 달이든 서버 데이터를 불러온다.
const REPORT_YEAR = 2026;
const REPORT_MONTH = 11;
const months = Array.from({ length: 12 }, (_, index) => index + 1);
const baseYears = [2025, 2026, 2027];
// 하루 수집 건수 → 색 단계(0: 없음, 1: 1~3, 2: 4~6, 3: 7~9, 4: 10건 이상)
const levelOf = (n) => (n === 0 ? 0 : n <= 3 ? 1 : n <= 6 ? 2 : n <= 9 ? 3 : 4);

function CalendarPicker({ label, value, choices, suffix = "", onPick }) {
  const id = useId();
  const panel = useRef(null);
  const trigger = useRef(null);
  useEffect(() => {
    const menu = panel.current;
    function closeOnPageScroll(event) {
      // 목록 안의 스크롤은 선택을 이어가고, 바깥 스크롤은 버튼과 목록이 떨어지기 전에 닫는다.
      if (menu.matches(":popover-open") && !menu.contains(event.target)) menu.hidePopover();
    }
    document.addEventListener("scroll", closeOnPageScroll, true);
    return () => document.removeEventListener("scroll", closeOnPageScroll, true);
  }, []);

  function position() {
    const box = trigger.current.getBoundingClientRect();
    // 팝오버가 닫혀 있을 때도 CSS에 지정한 너비로 버튼과 중심을 맞춘다.
    const width = parseFloat(getComputedStyle(panel.current).width);
    const gutter = 8;
    const centeredLeft = box.left + (box.width - width) / 2;
    const left = Math.max(gutter, Math.min(centeredLeft, document.documentElement.clientWidth - width - gutter));
    Object.assign(panel.current.style, { left: left + "px", top: box.bottom + 4 + "px" });
  }
  return <>
    <button type="button" ref={trigger} className={suffix ? "calendar-select" : "calendar-select calendar-year"}
      aria-label={label} popoverTarget={id} onClick={position}>{value}{suffix}</button>
    <div id={id} ref={panel} popover="auto" className="calendar-options" role="group" aria-label={label}
      onToggle={event => {
        if (event.nativeEvent.newState === "open") panel.current.querySelector('[aria-pressed="true"]')?.focus();
      }}
      onKeyDown={event => {
        const buttons = Array.from(panel.current.children);
        const index = buttons.indexOf(document.activeElement);
        const next = { ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: buttons.length - 1 }[event.key];
        if (next !== undefined) {
          event.preventDefault();
          buttons[Math.max(0, Math.min(buttons.length - 1, next))].focus();
        }
      }}>
      {choices.map(choice => <button key={choice} type="button" aria-pressed={choice === value}
        onClick={() => { panel.current.hidePopover(); trigger.current.focus(); onPick(choice); }}>
        {choice}{suffix}
      </button>)}
    </div>
  </>;
}

// 홈의 리포트 달력. 연·월을 고를 수 있고, 날짜를 누르면 홈의 수집 소식·AI 전체 요약이 그날 것으로 바뀐다.
export function HomeCalendar({ onSelect, onDateChange }) {
  // 고른 달은 화면이 다시 그려져도 남도록 monthData에 보관한다
  const { year, month } = viewMonth();
  const years = [...new Set([...baseYears, year])].sort();
  const hasReports = isServerNews() || (year === REPORT_YEAR && month === REPORT_MONTH);
  const pick = (nextYear, nextMonth) => {
    onDateChange?.();
    setViewMonth(nextYear, nextMonth);
    render();
  };
  const stepMonth = (offset) => {
    const next = new Date(year, month - 1 + offset, 1);
    pick(next.getFullYear(), next.getMonth() + 1);
  };
  const counts = hasReports ? monthDays() : [];
  const lastDay = new Date(year, month, 0).getDate();
  const firstWeekday = new Date(year, month - 1, 1).getDay();
  return (
    <section className="home-calendar" aria-label="리포트 달력">
      <h2>
        <span className="calendar-month-nav">
          <button type="button" className="calendar-step" aria-label="이전 달" onClick={() => stepMonth(-1)} />
          <CalendarPicker label="월 선택" value={month} choices={months}
            suffix="월" onPick={m => pick(year, m)} />
          <button type="button" className="calendar-step" aria-label="다음 달" onClick={() => stepMonth(1)} />
        </span>
        <CalendarPicker label="연도 선택" value={year} choices={years} onPick={y => pick(y, month)} />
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
        {Array.from({ length: lastDay }, (_, i) => i + 1).map((d) => {
          const count = counts[d - 1];
          if (hasReports && isDayOpen(d, counts)) {
            const level = count == null ? 0 : levelOf(count);
            return (
              <button
                type="button"
                key={d}
                className="heat"
                data-level={level}
                title={count == null ? `${month}/${d}` : `${month}/${d} · ${count}건`}
                aria-pressed={d === activeReportDay}
                aria-label={count == null ? `${month}월 ${d}일 수집 소식 보기` : `${month}월 ${d}일 수집 소식 보기 · ${count}건`}
                onClick={() => {
                  const apply = () => {
                    selectBriefingDay(d);
                    render();
                    onSelect?.();
                  };
                  if (onDateChange) onDateChange(apply, d === activeReportDay, d);
                  else apply();
                }}
              >
                {d}
              </button>
            );
          }
          if (count != null) {
            return (
              <span
                key={d}
                className="heat"
                data-level={levelOf(count)}
                title={`${month}/${d} · ${count}건`}
              >
                {d}
              </span>
            );
          }
          return (
            <span key={d} className="muted">
              {d}
            </span>
          );
        })}
      </div>
    </section>
  );
}
