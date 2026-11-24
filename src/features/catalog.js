import { figmaContent, figmaIcons } from "../data/reports.js";
import { referenceSirens } from "../data/posters.js";
import { intro, news } from "./session.js";
import { sourceTexts } from "../data/sources.js";
let articleById;
const sourceEditions = [
  {
    id: 51,
    kind: "뉴스",
    code: "LAW-HL",
    date: "2024-12-02",
    org: "대한민국 정책브리핑",
    title: "한파 보호대상에 외국인 근로자도 포함…취약사업장 중점 관리",
    body: "고용노동부는 추위에 노출되는 근로자를 위한 겨울철 보호 대책을 발표했다. 외국인 근로자에게는 17개 언어로 한랭질환 예방 자료를 제공한다.",
    url: "https://www.korea.kr/news/policyNewsView.do?newsId=148936946",
  },
  {
    id: 52,
    kind: "사이렌",
    code: "NEWS-SI",
    date: "2024-12",
    org: "고용노동부",
    title: "2024년 11월 중대재해사이렌 공개자료",
    body: "고용노동부가 11월에 배포한 중대재해 발생 알림을 모아 공개했다. 원문에서 사고 알림 자료를 확인할 수 있다.",
    url: "https://www.moel.go.kr/policy/policydata/view.do?bbs_seq=20241200135",
  },
];
function hasOfficialSource(item) {
  try {
    const url = new URL(item.url);
    return (
      url.protocol === "https:" &&
      ["moel.go.kr", "www.moel.go.kr", "www.korea.kr"].includes(url.hostname) &&
      ["bbs_seq", "news_seq", "newsId"].some((key) =>
        /^\d+$/.test(url.searchParams.get(key) || ""),
      )
    );
  } catch {
    return false;
  }
}
let posterArticles;
let sourcedArticles;
let orderedArticles;
const figmaIcon = (name) =>
  `<img class="figma-icon" src="${figmaIcons[name]}" alt="" aria-hidden="true">`;
const cleanIntro = (title) => intro(title, "");
const sampleMail = {
  sourceId: 1,
  shareReason:
    "동절기 건설현장 점검에서 한랭질환과 질식·붕괴·화재 위험을 함께 다룹니다. 담당 현장과 공지의 점검 대상이 어떻게 겹치는지 참고하시면 좋겠습니다.",
  subject: "[안전보건 정보 공유] 동절기 건설현장 사전점검",
  receiver: "M5, M6",
  time: "2026.11.18",
  sender: "기획담당자 <planner@sirens.example>",
  body: "안녕하세요.\n\n고용노동부의 동절기 건설현장 사전점검 안내를 공유드립니다. 강남구 일부 건축현장을 대상으로 한랭질환과 질식·붕괴·화재 관련 위험을 살펴봅니다. 대상 현장과 점검 범위는 공지에서 확인할 수 있습니다.\n\n감사합니다.",
};
export function initCatalog() {
  articleById = new Map(
    figmaContent.articles.map((article) => [article.id, article]),
  );
  posterArticles = referenceSirens.map((asset, index) => ({
    id: [42, 53, 9][index],
    kind: "사이렌",
    code: "NEWS-SI",
    poster: index,
    date: asset.postDate.replaceAll(".", "-"),
    org: "첨부 사이렌 원본",
    title: asset.title,
    body: asset.summary,
    url: asset.img,
  }));
  sourcedArticles = [...news, ...sourceEditions].filter(hasOfficialSource);
  for (const article of sourcedArticles) {
    const source = sourceTexts[article.id];
    if (source)
      Object.assign(article, {
        title: source.title,
        body: source.paragraphs.join("\n\n"),
      });
  }
  news.splice(0, news.length, ...sourcedArticles, ...posterArticles);
  orderedArticles = news
    .filter((article) => article.id !== 1)
    .sort((a, b) => b.date.localeCompare(a.date));
}
export { articleById, cleanIntro, figmaIcon, orderedArticles, sampleMail };
