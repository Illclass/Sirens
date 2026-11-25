import { useLayoutEffect, useRef } from "react";
import { state } from "./features/session";
import { MailSummary } from "./briefing/MailSummary";
import { StatsSummary } from "./briefing/StatsSummary";
import { AgentMark } from "./briefing/AgentMark";
import { BriefingPlayback } from "./briefing/BriefingPlayback";
import { useRailMotion } from "./briefing/useRailMotion";
import { IssueBody } from "./briefing/IssueBody";
import { issueDate } from "./briefing/issue";
import "./briefing/briefing.css";

export default function Home() {
  const delivery = useRef(null);
  useRailMotion();
  useLayoutEffect(() => {
    const playback = new BriefingPlayback(delivery.current);
    return () => playback.dispose();
  }, []);
  return (
    <div className="workspace-home">
      <aside className="personal-rail mail-rail" aria-label="받은메일함">
        <MailSummary />
      </aside>
      <div className="brief-center">
        <article className="reading-brief">
          <header className="reading-brief-head">
            <div>
              <p>정보 리포트 · 발행본</p>
              <div className="brief-title-line">
                <h1>안전보건 브리핑</h1>
                <time dateTime={issueDate}>
                  {issueDate.replaceAll("-", ".")}
                </time>
              </div>
            </div>
          </header>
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
      <StatsSummary />
    </div>
  );
}
