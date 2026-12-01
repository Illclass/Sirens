// Step 3 "이번 주 확인할 것" 화면 검증용 샘플입니다.
// 백엔드 응답(report.checklist)이 오면 이 값 대신 응답을 넘겨 주세요. 문장은 가공하지 않고 그대로 보여 줍니다.
// 항목 모양: { text: 점검 문장, evidence: [{ label: 근거 이름, url: 원문 링크 }] } (근거가 없으면 빈 배열)
export const weeklyChecklistSample = {
  basis: "거제 선박 제조 비계 자재 유도 중 추락",
  items: [
    {
      text: "비계 작업 전 점검표와 현장 사진을 대조해 작업발판 고정 상태와 추락 위험 장소의 안전난간 설치 여부를 확인합니다.",
      evidence: [
        { label: "안전보건규칙 제56조(작업발판의 구조)", url: "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=273603&efYd=20260302" },
        { label: "사이렌 공식 예방대책", url: "https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile?atcflNo=CSA2026111715105675355704&atcflSeq=1" },
      ],
    },
    {
      text: "안전대 부착설비 점검 기록과 작업 위치를 대조하고, 작업자가 안전대를 실제로 체결할 수 있는 위치인지 확인합니다.",
      evidence: [
        { label: "사이렌 공식 예방대책", url: "https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile?atcflNo=CSA2026111715105675355704&atcflSeq=1" },
      ],
    },
    {
      text: "작업계획서와 작업 전 신호방법 기록을 확보해 인양 경로·유도 위치·운전자 신호방법을 현장 배치와 대조합니다.",
      evidence: [],
    },
  ],
};
