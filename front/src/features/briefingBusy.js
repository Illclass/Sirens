// 첫 인사 창이 열려 있거나, 인사 뒤 "소식을 모으는" 연출이 진행 중이면 true.
// 이때 화면을 다시 그리면 연출이 중간에 끊기므로, 늦게 도착한 응답은 연출이 끝난 뒤에 그린다.
export function briefingBusy() {
  return Boolean(document.querySelector("dialog.arrival-stage[open], .delivery-status:not([hidden])"));
}
