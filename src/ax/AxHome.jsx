import { useLayoutEffect, useRef } from "react";
import { state } from "../features/session";
import { AxMailSummary } from "./AxMailSummary";
import { AxStatsSummary } from "./AxStatsSummary";
import { AgentMark } from "../briefing/AgentMark";
import { BriefingPlayback } from "./AxBriefingPlayback";
import { useRailMotion } from "../briefing/useRailMotion";
import { AxIssueBody } from "./AxIssueBody";
import "../briefing/briefing.css";

export default function AxHome() {
  const delivery = useRef(null);
  useRailMotion();
  useLayoutEffect(() => {
    const playback = new BriefingPlayback(delivery.current);
    return () => playback.dispose();
  }, []);
  return (
    <div className="workspace-home">
      <aside className="personal-rail mail-rail" aria-label="받은메일함">
        <AxMailSummary />
      </aside>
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
              <AxIssueBody />
            </div>
          </div>
        </article>
      </div>
      <AxStatsSummary />
    </div>
  );
}
