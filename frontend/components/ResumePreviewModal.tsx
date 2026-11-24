"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { API_BASE, getToken } from "@/lib/api";

async function readError(res: Response): Promise<string> {
  try {
    const j = await res.json();
    if (typeof j?.detail === "string") return j.detail;
    if (Array.isArray(j?.detail)) {
      return j.detail
        .map((x: { msg?: string }) => x.msg)
        .filter(Boolean)
        .join("；");
    }
  } catch {
    /* ignore */
  }
  if (res.status === 404) return "未找到预览文件，请重新上传简历后再试";
  return `加载失败 (${res.status})`;
}

export default function ResumePreviewModal({
  open,
  resumeId,
  filename,
  hasFile,
  onClose,
}: {
  open: boolean;
  resumeId: number | null;
  filename: string;
  hasFile: boolean;
  onClose: () => void;
}) {
  const [mode, setMode] = useState<"image" | "text">("image");
  const [pages, setPages] = useState(0);
  const [pageNo, setPageNo] = useState(1);
  const [pageUrl, setPageUrl] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const urlRef = useRef<string | null>(null);

  const authHeaders = useCallback(() => {
    const headers: Record<string, string> = {};
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    return headers;
  }, []);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);

  useEffect(() => {
    if (!open || resumeId == null) return;
    setError("");
    setText("");
    setPages(0);
    setPageNo(1);
    setPageUrl(null);
    setMode(hasFile ? "image" : "text");
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current);
      urlRef.current = null;
    }
  }, [open, resumeId, hasFile]);

  useEffect(() => {
    if (!open || resumeId == null || !hasFile || mode !== "image") return;
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const res = await fetch(`${API_BASE}/api/resume/${resumeId}/pages`, {
          headers: authHeaders(),
        });
        if (!res.ok) throw new Error(await readError(res));
        const data = await res.json();
        if (!cancelled) setPages(Number(data.pages) || 0);
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "PDF 页数加载失败");
          setMode("text");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, resumeId, hasFile, mode, authHeaders]);

  useEffect(() => {
    if (!open || resumeId == null || !hasFile || mode !== "image" || pages < 1) return;
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError("");
      try {
        const res = await fetch(`${API_BASE}/api/resume/${resumeId}/page/${pageNo}`, {
          headers: authHeaders(),
        });
        if (!res.ok) throw new Error(await readError(res));
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        urlRef.current = url;
        setPageUrl(url);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "PDF 页面加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, resumeId, hasFile, mode, pageNo, pages, authHeaders]);

  useEffect(() => {
    if (!open || resumeId == null || mode !== "text") return;
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const res = await fetch(`${API_BASE}/api/resume/${resumeId}/text-preview`, {
          headers: authHeaders(),
        });
        if (!res.ok) throw new Error(await readError(res));
        const data = await res.json();
        if (!cancelled) {
          setText(data.text || "（无文本内容）");
          setError("");
        }
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "文本预览失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, resumeId, mode, authHeaders]);

  useEffect(() => {
    return () => {
      if (urlRef.current) {
        URL.revokeObjectURL(urlRef.current);
        urlRef.current = null;
      }
    };
  }, [open]);

  if (!open || resumeId == null) return null;

  const subtitle =
    mode === "image"
      ? pages > 0
        ? `PDF 预览 · 第 ${pageNo} / ${pages} 页`
        : "PDF 预览"
      : "文本预览";

  return (
    <div
      className="fixed inset-0 z-[75] flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex h-[min(90vh,900px)] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-sky-100 bg-white shadow-2xl shadow-sky-900/15"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div className="min-w-0">
            <p className="text-xs font-medium tracking-[0.14em] text-sky-700">RESUME PREVIEW</p>
            <h2 className="mt-1 truncate text-lg font-semibold tracking-tight text-slate-900">
              {filename || "简历预览"}
            </h2>
            <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {hasFile ? (
              <button
                type="button"
                onClick={() => setMode(mode === "image" ? "text" : "image")}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
              >
                {mode === "image" ? "文本预览" : "图片预览"}
              </button>
            ) : null}
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
            >
              关闭
            </button>
          </div>
        </div>

        <div className="flex min-h-0 flex-1 flex-col bg-slate-50">
          {mode === "image" ? (
            <div className="min-h-0 flex-1 overflow-auto p-4">
              {loading && !pageUrl ? (
                <div className="flex h-full items-center justify-center text-sm text-slate-400">
                  正在渲染 PDF 页面…
                </div>
              ) : pageUrl ? (
                <img
                  src={pageUrl}
                  alt={`${filename} 第 ${pageNo} 页`}
                  className="mx-auto block h-auto w-full max-w-3xl rounded-lg bg-white shadow-sm"
                />
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
                  <p className="text-sm font-medium text-red-600">{error || "无法预览"}</p>
                  <button
                    type="button"
                    onClick={() => setMode("text")}
                    className="text-xs text-sky-600 hover:text-sky-700"
                  >
                    切换到文本预览
                  </button>
                </div>
              )}
            </div>
          ) : text ? (
            <div className="min-h-0 flex-1 overflow-auto">
              {error ? (
                <div className="border-b border-amber-100 bg-amber-50 px-5 py-2.5 text-xs text-amber-800">
                  {error}
                </div>
              ) : null}
              <pre className="whitespace-pre-wrap px-5 py-4 text-sm leading-7 text-slate-700">
                {text}
              </pre>
            </div>
          ) : (
            <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
              <p className="text-sm font-medium text-red-600">{error || "无法预览"}</p>
              <p className="text-xs text-slate-400">可重新上传一份 PDF 后再试</p>
            </div>
          )}

          {mode === "image" && pages > 1 ? (
            <div className="flex shrink-0 items-center justify-center gap-3 border-t border-slate-200 bg-white px-5 py-2.5">
              <button
                type="button"
                disabled={pageNo <= 1 || loading}
                onClick={() => setPageNo((n) => Math.max(1, n - 1))}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 transition hover:bg-slate-50 disabled:opacity-40"
              >
                上一页
              </button>
              <span className="text-xs text-slate-500">
                {pageNo} / {pages}
              </span>
              <button
                type="button"
                disabled={pageNo >= pages || loading}
                onClick={() => setPageNo((n) => Math.min(pages, n + 1))}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 transition hover:bg-slate-50 disabled:opacity-40"
              >
                下一页
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}