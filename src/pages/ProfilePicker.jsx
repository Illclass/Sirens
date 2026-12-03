import Wordmark, { sparklePath } from "../Wordmark";
import { state } from "../features/session";
import { setAgentMode } from "../features/mode";
import { switchWorkspace } from "../features/workspaceTransition.js";
import "./picker.css";

const choices = [
  { id: "work", title: "업무 홈" },
  { id: "ax", title: "에이전트 모드" },
];

function choose(choice) {
  setAgentMode(choice.id === "ax");
  switchWorkspace(choice.id === "ax" ? "ax" : "home", { fromPicker: true });
}

export default function ProfilePicker() {
  const user = state.demoUser;
  const name = user?.name;
  return (
    <section className="picker" aria-labelledby="picker-title">
      <header className="picker-top">
        <div className="picker-brand">
          <Wordmark />
          <span>AX 안전보건 에이전트</span>
        </div>
        {/* 로그아웃은 앱 전체의 data-demo-logout 클릭 처리가 맡는다 */}
        <button type="button" className="picker-logout" data-demo-logout>
          로그아웃
        </button>
      </header>
      <div className="picker-body">
        <h1 id="picker-title">{name ? `${name}님, 오늘은 어느 화면부터 시작할까요?` : "오늘은 어느 화면부터 시작할까요?"}</h1>
        <ul className="picker-list">
          {choices.map((choice) => (
            <li key={choice.id}>
              <button type="button" className="picker-card" onClick={() => choose(choice)}>
                <svg className="picker-icon" aria-hidden="true" viewBox={choice.id === "work" ? "0 0 32 32" : "100 -44 104 114"}>
                  {choice.id === "work" ? (
                    <path d="M3 14.5 16 4l13 10.5-2 2.5-2-1.6V28h-7v-8h-4v8H7V15.4l-2 1.6z" />
                  ) : <path d={sparklePath} />}
                </svg>
                <span className="picker-name">{choice.title}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
