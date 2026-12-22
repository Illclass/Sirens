import { useEffect, useState } from "react";
import { apiClient } from "../api/client";

// GET /api/home/agent?date=YYYY-MM-DD
// 응답 data: { date, status, home(HOME_SUMMARY), cases, overview(AGENT_OVERVIEW), weather(AGENT_WEATHER) }
// 날짜에 따라 cases·overview·weather는 null일 수 있어서, 화면에서 영역별로 비어 있는 경우를 따로 처리합니다.
export async function fetchAgentBriefing(date, signal) {
  const res = await apiClient.get("/home/agent", { params: { date }, signal });
  return res.data?.data ?? null;
}

// enabled가 false(데모 모드)면 요청하지 않습니다. status: idle | loading | ok | error
export function useAgentBriefing(date, enabled) {
  const [state, setState] = useState({ date: "", status: "idle", data: null });
  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    const controller = new AbortController();
    setState({ date, status: "loading", data: null });
    fetchAgentBriefing(date, controller.signal).then(
      data => { if (alive) setState({ date, status: "ok", data }); },
      () => { if (alive) setState({ date, status: "error", data: null }); },
    );
    return () => { alive = false; controller.abort(); };
  }, [date, enabled]);
  if (!enabled) return { status: "idle", data: null };
  return state.date === date ? state : { status: "loading", data: null };
}
