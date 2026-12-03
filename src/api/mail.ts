import { apiClient } from "./client";

// 받은 소식 (정기 리포트 메일). 명세서 MAIL-01, MAIL-02

export type MailType = "ALL" | "DAILY" | "CUSTOM";
export type ReportType = "DAILY" | "CUSTOM";

export type MailItem = {
  notificationId: number;
  reportId: number;
  reportType: ReportType;
  reportDate: string;
  domain: { code: string; name: string } | null;
  subject: string;
  receivedAt: string;
  isRead: boolean;
};

export type MailList = {
  items: MailItem[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
  unreadCount: number;
  countByType: { DAILY: number; CUSTOM: number };
};

// REPORT-02의 Section.image는 객체다. 문자열(주소)로 오는 경우도 받는다.
export type MailImage = { contentId?: number | null; url: string; caption?: string | null };
export type MailSection = { title: string; body: string; image: string | MailImage | null };

// REPORT-02와 같은 모양
export type MailReport = {
  reportId: number;
  reportType: ReportType;
  reportDate: string;
  domain: { code: string; name: string } | null;
  title: string;
  summary: string;
  // 서버가 본문 텍스트를 더 이상 주지 않아 없을 수 있다(PDF 주소로 대신한다)
  headline?: string;
  lead?: string;
  sections?: MailSection[];
  otherSections?: MailSection[];
  items: { sortOrder: number; contentId: number; contentType: string; title: string }[];
  pdfUrl: string | null;
  // 내려받기용 주소(없으면 pdfUrl을 쓴다)
  pdfDownloadUrl?: string | null;
  pdfExpiresIn: number | null;
};

export type MailDetail = {
  notificationId: number;
  receivedAt: string;
  isRead: boolean;
  report: MailReport;
};

// MAIL-01: 목록. type 기본 ALL, unread=true면 안 읽은 메일만
export async function fetchMails(
  params: { type?: MailType; unread?: boolean; page?: number; size?: number } = {},
): Promise<MailList> {
  const res = await apiClient.get("/users/me/mails", { params });
  return res.data.data;
}

// MAIL-02: 상세. 처음 열면 서버가 읽음 처리합니다
export async function fetchMail(notificationId: number): Promise<MailDetail> {
  const res = await apiClient.get(`/users/me/mails/${notificationId}`);
  return res.data.data;
}
