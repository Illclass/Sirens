export default function HomePage() {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || '/api';
  const aiBaseUrl = import.meta.env.VITE_AI_BASE_URL || '/ai';

  return (
    <main className="min-h-screen flex items-center justify-center p-6 bg-slate-50">
      <div className="max-w-xl w-full bg-white rounded-2xl shadow-sm border border-slate-200 p-8 space-y-6">
        <div className="space-y-2">
          <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold bg-blue-50 text-blue-700">
            CMP-01 · React Web UI
          </span>
          <h1 className="text-2xl font-bold text-slate-900">SafeSiren Frontend</h1>
          <p className="text-sm text-slate-600">
            프론트엔드 초기 세팅(React + TypeScript + Vite + Tailwind CSS)이 완료되었습니다.
          </p>
        </div>

        <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-2 text-sm">
          <div className="flex justify-between">
            <span className="text-slate-500">Spring Boot API 경로</span>
            <code className="font-mono text-slate-800">{apiBaseUrl}</code>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">FastAPI AI 챗봇 경로</span>
            <code className="font-mono text-slate-800">{aiBaseUrl}</code>
          </div>
        </div>
      </div>
    </main>
  );
}

