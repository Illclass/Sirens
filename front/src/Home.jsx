import { IssueBody } from "./briefing/IssueBody";
import "./briefing/briefing.css";
import "./ax/workspace.css";

export default function Home() {
  return (
    <div className="workspace-home daily-layout">
      <div className="brief-center">
        <article className="reading-brief">
          <div className="brief-delivery">
            <div className="delivery-paper"><IssueBody /></div>
          </div>
        </article>
      </div>
    </div>
  );
}
