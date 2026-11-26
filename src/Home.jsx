import { useLayoutEffect, useRef } from "react";
import { state } from "./features/session";
import { MailSummary } from "./briefing/MailSummary";
import { HomeCalendar } from "./briefing/HomeCalendar";
import { StatsSummary } from "./briefing/StatsSummary";
import { MonthOverview } from "./briefing/MonthOverview";
import { AgentMark } from "./briefing/AgentMark";
import { BriefingPlayback } from "./briefing/BriefingPlayback";
import { useRailMotion } from "./briefing/useRailMotion";
import { IssueBody } from "./briefing/IssueBody";
import "./briefing/briefing.css";

export default function Home() {
  const delivery = useRef(null);
  useRailMotion();
  // 처음 들어오면 인사 연출만 보여준다(소식 수집 연출은 생략).
  useLayoutEffect(() => {
    const playback = new BriefingPlayback(delivery.current, { greetingOnly: true });
    return () => playback.dispose();
  }, []);
  return (
    <div className="workspace-home">
      <div className="home-left-rail">
        <aside className="personal-rail mail-rail" aria-label="받은메일함">
          <MailSummary />
        </aside>
        <StatsSummary />
      </div>
      <div className="brief-center">
        <article className="reading-brief">
          <div className="brief-delivery" ref={delivery}>
            <dialog className="arrival-stage" aria-label="브리핑 시작">
              <div className="delivery-entry" data-name={state.demoUser.name}>
                <div className="arrival-brand" aria-hidden="true">
                  <AgentMark />
                </div>
                <div className="arrival-caption">
                  <p role="status" className="arrival-copy" />
                </div>
              </div>
            </dialog>
            <div className="delivery-status" hidden>
              <span className="agent-dock" aria-hidden="true" />
              <span role="status" />
            </div>
            <div className="delivery-paper" hidden>
              <IssueBody />
            </div>
          </div>
        </article>
      </div>
      <div className="home-left-rail home-right-rail">
        <aside className="personal-rail home-calendar-rail" aria-label="수집 날짜 달력">
          <HomeCalendar />
          <MonthOverview />
        </aside>
      </div>
    </div>
  );
}
