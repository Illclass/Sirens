import axios, { type AxiosInstance, type InternalAxiosRequestConfig } from 'axios';

const attachAuthToken = (config: InternalAxiosRequestConfig): InternalAxiosRequestConfig => {
  const token = localStorage.getItem('accessToken');
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
};

/**
 * Spring Boot 메인 API 클라이언트 (/api)
 */
export const apiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true,
});

apiClient.interceptors.request.use(attachAuthToken);

/**
 * FastAPI AI 챗봇 API 클라이언트 (/ai)
 */
export const aiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_AI_BASE_URL || '/ai',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true,
});

aiClient.interceptors.request.use(attachAuthToken);

