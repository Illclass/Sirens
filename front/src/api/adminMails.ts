import { apiClient } from "./client";
import type { MailReport } from "./mail";

// 발송 현황 (기획담당자 전용). 명세서 ADMIN-01, ADMIN-02, ADMIN-03

export type ReportMailSummary = {
  reportId: number;
  reportType: "DAILY" | "CUSTOM";
  reportDate: string;
  domainCode: string | null;
  domainName: string | null;
  title: string;
  totalCount: number;
  sentCount: number;
  failedCount: number;
  pendingCount: number;
  lastSentAt: string | null;
  // 열람 정보(서버가 보내 줄 때만 있음). lastReadAt은 가장 늦게 읽은 시각, 아무도 안 읽었으면 null
  readCount?: number;
  lastReadAt?: string | null;
};

export type ReportMailList = { date: string; reports: ReportMailSummary[] };

export type RecipientStatus = "ALL" | "SENT" | "FAILED" | "PENDING";

export type ReportMailRecipient = {
  notificationId: number;
  userId: number;
  userName: string;
  userEmail: string;
  domainCode: string | null;
  emailStatus: string;
  emailLastError: string | null;
  emailAttemptCount: number;
  emailedAt: string | null;
  readAt?: string | null; // 그 수신자가 읽은 시각, 안 읽었으면 null
};

export type ReportMailRecipientPage = {
  items: ReportMailRecipient[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
};

// ADMIN-01: 날짜를 생략하면 서버가 가장 최근 발송일을 골라 줍니다
export async function fetchReportMails(date?: string): Promise<ReportMailList> {
  const res = await apiClient.get("/admin/report-mails", { params: date ? { date } : {} });
  return res.data.data;
}

// ADMIN-02: 리포트 한 건의 수신자별 발송 상태. status=FAILED면 실패 사유 팝업에 바로 씁니다
export async function fetchReportMailRecipients(
  reportId: number,
  params: { status?: RecipientStatus; page?: number; size?: number } = {},
): Promise<ReportMailRecipientPage> {
  const res = await apiClient.get(`/admin/report-mails/${reportId}`, { params });
  return res.data.data;
}

// ADMIN-03: 리포트 한 건의 내용과 PDF (모든 분야). 받은 소식 상세(MAIL-02)의 report와 같은 모양으로 받는다
export async function fetchAdminReport(reportId: number): Promise<MailReport> {
  const res = await apiClient.get(`/admin/report-mails/${reportId}/report`);
  return res.data.data;
}
