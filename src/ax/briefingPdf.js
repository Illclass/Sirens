import { jsPDF } from "jspdf";

async function loadFont(doc) {
  const response = await fetch("/fonts/nanum-gothic/NanumGothic-Regular.ttf");
  if (!response.ok) throw new Error("PDF 글꼴을 불러오지 못했습니다.");
  const bytes = new Uint8Array(await response.arrayBuffer());
  const blocks = [];
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    blocks.push(String.fromCharCode(...bytes.subarray(offset, offset + 8192)));
  }
  doc.addFileToVFS("NanumGothic.ttf", btoa(blocks.join("")));
  doc.addFont("NanumGothic.ttf", "NanumGothic", "normal");
  doc.setFont("NanumGothic");
}

// Export the mounted reports, including evidence, independently of the current scroll and animation.
function reportContent(section) {
  const copy = section.cloneNode(true);
  const heading = copy.querySelector("[data-briefing-index]");
  const title = heading.textContent.trim();
  heading.remove();
  copy.querySelectorAll("svg,nav,.analysis-actions,.donut-labels,.report-chips,.stream-chevron,.typing-cursor,.hub-replay,.digest-category-head button,.other-news-action,.stats-go-row,[data-content-go]").forEach(el => el.remove());
  copy.querySelectorAll(".visually-hidden").forEach(el => {
    if (el.nextElementSibling?.getAttribute("aria-hidden") === "true") el.nextElementSibling.remove();
  });
  copy.querySelectorAll("br").forEach(el => el.replaceWith(" "));
  copy.querySelectorAll("td,th,time,small,.stream-meta > span,.fatal-bar-row > span,.stream-bars div > span,.delta-label,.type-trends span,.quarter-trend-key span").forEach(el => el.append(" "));
  copy.querySelectorAll("small,.team-checklist-source").forEach(el => el.prepend(" "));
  copy.querySelectorAll("p,h1,h2,h3,h4,h5,li,dt,dd,div,summary,tr,figcaption,button,.stream-insight b").forEach(el => {
    el.prepend("\n");
    el.append("\n");
  });
  return {title, lines: copy.textContent.split(/\n+/).map(line => line.trim().replace(/\s+/g, " ")).filter(Boolean)};
}

export async function downloadBriefingPdf(timeline, date, team) {
  // 열지 않은 단계(예: 3.1 데일리 상세 분석)는 제목만 남아 빈 쪽이 되므로 뺀다.
  const sections = Array.from(timeline.children, reportContent).filter(section => section.lines.length);
  const doc = new jsPDF({compress:true, putOnlyUsedFonts:true});
  await loadFont(doc);
  doc.setProperties({title:"Sirens Agent 브리핑 " + date});
  const margin = 18;
  const width = doc.internal.pageSize.getWidth() - margin * 2;
  sections.forEach(({title, lines}, index) => {
    if (index) doc.addPage();
    let y = 22;
    function write(text, size, lineHeight) {
      doc.setFontSize(size);
      for (const line of doc.splitTextToSize(text, width)) {
        if (y > 274) { doc.addPage(); y = 22; }
        doc.text(line, margin, y);
        y += lineHeight;
      }
    }
    doc.setTextColor("#52408d");
    write("Sirens Agent 브리핑  |  " + date + "  |  " + team, 10, 7);
    y += 4;
    write(title, 17, 9);
    y += 3;
    doc.setTextColor("#333333");
    lines.forEach(line => write(line, 11, 6));
  });
  const pages = doc.getNumberOfPages();
  for (let page = 1; page <= pages; page++) {
    doc.setPage(page);
    doc.setTextColor("#68636f");
    doc.setFontSize(9);
    doc.text(page + " / " + pages, 192, 286, {align:"right"});
  }
  doc.save("Sirens_브리핑_" + date.replaceAll(".", "-") + ".pdf");
}
