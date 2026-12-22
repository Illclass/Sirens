import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  PERIOD_PRESETS,
  getPeriod,
  getPeriodUi,
  periodLabel,
  periodRange,
  setPeriod,
  setPeriodUi,
  todayKey,
} from "../features/period";
import { render } from "../features/workspace";

// 전체 아카이빙의 기간 설정: 이번 달 · 지난 7일 · 전체 · 직접 선택(달력에서 날짜 고르기)
export default function PeriodFilter() {
  // 화면이 다시 그려져도(서버 응답 등) 열림·입력 상태가 남도록 period.js에도 함께 저장한다
  const ui = getPeriodUi();
  const [open, setOpenState] = useState(ui.open);
  const [custom, setCustomState] = useState(ui.custom);
  const [from, setFromState] = useState(ui.from);
  const [to, setToState] = useState(ui.to);
  const [error, setErrorState] = useState(ui.error);
  const keep = (set, key) => (value) => {
    set(value);
    setPeriodUi({ [key]: value });
  };
  const setOpen = keep(setOpenState, "open");
  const setCustom = keep(setCustomState, "custom");
  const setFrom = keep(setFromState, "from");
  const setTo = keep(setToState, "to");
  const setError = keep(setErrorState, "error");
  const box = useRef(null);
  const panel = useRef(null);
  // 패널이 화면 왼쪽 밖으로 잘리면(오른쪽 맞춤이라 좁은 창에서 생김) 안쪽으로 밀어 넣는다
  useLayoutEffect(() => {
    const el = panel.current;
    if (!open || !el) return;
    el.style.transform = "";
    const left = el.getBoundingClientRect().left;
    if (left < 12) el.style.transform = `translateX(${Math.ceil(12 - left)}px)`;
  }, [open, custom]);
  const period = getPeriod();
  const label = periodLabel(period);
  const today = todayKey();

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (box.current && !box.current.contains(e.target)) setOpen(false);
    };
    const onKey = (e) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const apply = (next) => {
    setPeriod(next);
    setOpen(false);
    setCustom(false);
    setError("");
    render();
  };
  const choose = (id) => {
    if (id !== "custom") {
      apply({ mode: id });
      return;
    }
    const range = periodRange(period) || { from: today.slice(0, 8) + "01", to: today };
    setFrom(range.from);
    setTo(range.to);
    setError("");
    setCustom(true);
  };
  const submit = () => {
    if (!from || !to) return setError("시작일과 종료일을 모두 골라 주세요.");
    if (from > to) return setError("시작일이 종료일보다 늦어요.");
    return apply({ mode: "custom", from, to });
  };

  return (
    <div className="news-period" ref={box}>
      <button
        type="button"
        className="news-period-button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
          setError("");
          setCustom(period.mode === "custom");
          if (period.mode === "custom") {
            const range = periodRange(period);
            setFrom(range.from);
            setTo(range.to);
          }
        }}
      >
        <span className="news-period-name">{label.name}</span>
        {label.text && <span className="news-period-text">{label.text}</span>}
        <span className="news-period-caret" aria-hidden="true">
          ▾
        </span>
      </button>
      {open && (
        <div className="news-period-panel" ref={panel} role="dialog" aria-label="기간 설정">
          <div className="news-period-presets" role="group" aria-label="기간 선택">
            {PERIOD_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                aria-pressed={preset.id === "custom" ? custom : !custom && period.mode === preset.id}
                onClick={() => choose(preset.id)}
              >
                {preset.label}
              </button>
            ))}
          </div>
          {custom && (
            <div className="news-period-custom">
              <label>
                시작일
                <input type="date" value={from} max={today} onChange={(e) => setFrom(e.target.value)} />
              </label>
              <label>
                종료일
                <input type="date" value={to} max={today} onChange={(e) => setTo(e.target.value)} />
              </label>
              {error && (
                <p className="news-period-error" role="alert">
                  {error}
                </p>
              )}
              <button type="button" className="news-period-apply" onClick={submit}>
                적용
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
