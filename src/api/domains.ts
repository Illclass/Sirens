import { apiClient } from "./client";

// 담당 분야 목록 (명세서 COMMON-01). code 순서로 내려온다.
export type DomainInfo = {
  code: string;
  name: string;
  tasksDescription: string | null;
};

export const getDomains = () => apiClient.get<{ data: DomainInfo[] }>("/domains");
