import { issueDate } from "../briefing/issue";
import { isServerNews } from "./newsApi.js";
import { seoulToday } from "./seoulTime.js";

// 소식(전체 아카이빙) 화면의 기간 설정. 처음에는 이번 달 1일부터 오늘까지의 누적을 보여 준다.
export const PERIOD_PRESETS = [
  { id: "month", label: "이번 달" },
  { id: "7d", label: "지난 7일" },
  { id: "all", label: "전체" },
  { id: "custom", label: "직접 선택" },
];

const pad = (n) => String(n).padStart(2, "0");
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
// 샘플 모드는 샘플 소식이 쌓인 기준일을 오늘로 본다(홈 화면과 같은 날짜)
export const todayKey = () => {
  if (!isServerNews()) return issueDate;
  const t = seoulToday();
  return `${t.year}-${pad(t.month)}-${pad(t.day)}`;
};
const todayDate = () => {
  const [y, m, d] = todayKey().split("-").map(Number);
  return new Date(y, m - 1, d);
};

let period = { mode: "month", from: "", to: "" };

export const getPeriod = () => period;

// 기간 팝오버의 열림·입력 상태. 서버 응답으로 화면이 다시 그려져도 팝오버가 닫히지 않게 여기에 보관한다
let ui = { open: false, custom: false, from: "", to: "", error: "" };
export const getPeriodUi = () => ui;
export const setPeriodUi = (patch) => {
  ui = { ...ui, ...patch };
};
export function setPeriod(next) {
  period = { mode: next.mode, from: next.from || "", to: next.to || "" };
}

// 선택한 기간의 시작일·종료일(YYYY-MM-DD). 전체는 null
export function periodRange(p = period) {
  const today = todayKey();
  if (p.mode === "all") return null;
  if (p.mode === "7d") {
    const d = todayDate();
    d.setDate(d.getDate() - 6);
    return { from: ymd(d), to: today };
  }
  if (p.mode === "custom" && p.from && p.to) {
    return p.from <= p.to ? { from: p.from, to: p.to } : { from: p.to, to: p.from };
  }
  return { from: today.slice(0, 8) + "01", to: today };
}

// 올해가 아닌 날짜는 연도까지 보여 준다
const short = (key) =>
  key.slice(0, 4) === todayKey().slice(0, 4) ? key.slice(5).replace("-", ".") : key.replaceAll("-", ".");
export function periodLabel(p = period) {
  const range = periodRange(p);
  const preset = PERIOD_PRESETS.find((x) => x.id === p.mode);
  if (!range) return { name: "전체 기간", text: "", title: "전체 기간" };
  const text = `${short(range.from)} ~ ${short(range.to)}`;
  return { name: p.mode === "custom" ? "직접 선택" : preset?.label || "", text, title: text };
}

// 기간이 바뀌면 목록 쪽 번호를 처음으로 돌리기 위한 키
export const periodKey = (p = period) => {
  const range = periodRange(p);
  return range ? range.from + "~" + range.to : "all";
};

export const inRange = (date, range) => !range || (date >= range.from && date <= range.to);
