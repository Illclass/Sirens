import { shortRoleNames } from "./subscriptions.js";
import { state } from "./session.js";
let activeReportDay = 26;
const areaName = () =>
  shortRoleNames[state.demoUser.person] || state.demoUser.person;
const editorialPhotos = {
  고용노동부: "/assets/82816194843a4f35.webp",
  뉴스: "/assets/f74f09a06036e873.webp",
  법령: "/assets/5ee3f6bcc7618675.webp",
  사이렌: "/assets/87cab89828b051b8.webp",
};

function setActiveReportDay(value) {
  activeReportDay = value;
}
export { activeReportDay, areaName, editorialPhotos, setActiveReportDay };
