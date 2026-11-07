/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_PORT?: string;
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_AI_BASE_URL?: string;
  readonly VITE_BACKEND_TARGET?: string;
  readonly VITE_AI_TARGET?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

