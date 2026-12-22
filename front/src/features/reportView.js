// 서버(MAIL-02 report)와 데모 샘플을 받은 소식 화면 모양으로 바꾼다.
export const dotDate = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  return m ? `${m[1]}. ${m[2]}. ${m[3]}.` : iso || "";
};

// MAIL-02 report → 화면용 모양. 실제 응답의 필드가 늘어나면 여기서 맞춘다.
export function serverReportView(report) {
  return {
    kind: "basic",
    reportType: report.reportType,
    domain: report.domain || null,
    publishedDate: dotDate(report.reportDate),
    title: report.title || "",
    summary: report.summary || "",
    headline: report.headline || "",
    lead: report.lead || "",
    sections: report.sections || [],
    otherSections: report.otherSections || [],
    items: report.items || [],
  };
}
