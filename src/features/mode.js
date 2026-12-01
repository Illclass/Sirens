// 화면 모드: 기본 모드(1안)와 에이전트 모드(2안). 새로고침하면 기본 모드로 돌아온다.
let agentMode = false;
export const isAgentMode = () => agentMode;
export function setAgentMode(value) {
  agentMode = Boolean(value);
}
