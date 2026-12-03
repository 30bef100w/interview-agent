"use client";

import { useEffect, useRef, useState } from "react";

import { API_BASE, api, errorDetail, getToken } from "@/lib/api";
import { btnCls } from "@/components/ui";

type SampleInfo = {
  filename: string;
  name: string;
  intended_role: string;
  skills: string[];
  projects: string[];
  preview_url: string;
};

export default function DefaultResumeModal({
  open, busy, error, startAfterConfirm, onConfirm, onUpload, onClose,
}: {
  open: boolean;
  busy: boolean;
  error: string;
  startAfterConfirm: boolean;
  onConfirm: () => void;
  onUpload: () => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [info, setInfo] = useState<SampleInfo | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!open) return;
    const dialog = dialogRef.current;
    dialog?.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      dialog?.close();
      document.body.style.overflow = overflow;
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let objectUrl = "";
    setInfo(null); setPreviewUrl(""); setLoadError(""); setLoading(true);
    async function load() {
      try {
        const data = await api<SampleInfo>("/api/resume/sample", { signal: controller.signal });
        if (controller.signal.aborted) return;
        setInfo(data);
        const token = getToken();
        const response = await fetch(`${API_BASE}${data.preview_url}`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {}, signal: controller.signal,
        });
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(errorDetail(body.detail, "虚拟简历预览加载失败"));
        }
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setPreviewUrl(objectUrl);
      } catch (err) {
        if (!controller.signal.aborted) setLoadError(err instanceof Error ? err.message : "虚拟简历加载失败");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [open, retry]);

  if (!open) return null;

  return <dialog ref={dialogRef} aria-labelledby="default-resume-title" aria-describedby="default-resume-description"
    onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}
    onClick={(event) => { if (event.target === event.currentTarget && !busy) onClose(); }}
    className="fixed inset-0 m-auto w-[calc(100%-2rem)] max-w-4xl max-h-[92dvh] overflow-hidden rounded-2xl border border-sky-100 bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-900/45 backdrop:backdrop-blur-sm">
    <div className="flex max-h-[92dvh] flex-col">
      <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4 sm:px-6">
        <div>
          <p className="text-xs font-semibold tracking-[0.14em] text-sky-600">先体验，再上传</p>
          <h2 id="default-resume-title" className="mt-1 text-xl font-semibold">还没有上传简历？先用默认简历试一场</h2>
          <p id="default-resume-description" className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
            你尚未上传个人简历，可以使用下方的虚拟简历体验面试。想体验更真实、贴合本人经历的项目追问，请上传自己的简历。
          </p>
        </div>
        <button type="button" disabled={busy} onClick={onClose} aria-label="关闭默认简历提示"
          className="shrink-0 rounded-lg px-2 py-1 text-sm text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50">关闭</button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto bg-slate-50 px-4 py-4 sm:px-6">
        {info && <div className="mb-4 rounded-xl border border-sky-100 bg-sky-50 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="rounded-full bg-white px-2 py-0.5 text-xs font-medium text-sky-700">虚拟示例 · 非本人经历</span>
            <strong>{info.name}</strong><span className="text-slate-600">{info.intended_role}</span>
          </div>
          <p className="mt-2 text-xs leading-5 text-slate-600">项目：{info.projects.join(" · ")}</p>
          <p className="mt-1 text-xs leading-5 text-slate-500">{info.skills.slice(0, 10).join(" / ")}</p>
        </div>}
        {loading && <p role="status" className="py-12 text-center text-sm text-slate-500">正在加载虚拟简历预览…</p>}
        {loadError && <div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
          {loadError}<button type="button" onClick={() => setRetry(n => n + 1)} className="ml-3 underline">重新加载</button>
        </div>}
        {previewUrl && <img src={previewUrl} alt="默认虚拟简历全文：林远航，Java 后端开发，黑马点评与智能客服机器人项目"
          className="mx-auto block h-auto w-full max-w-2xl rounded-lg border border-slate-200 bg-white shadow-sm" />}
      </div>
      <div className="border-t border-slate-100 bg-white px-5 py-4 sm:px-6">
        {error && <p role="alert" className="mb-3 text-sm text-red-600">{error}</p>}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs leading-5 text-slate-400">面试将围绕这份虚拟简历提问，确认后保存到你的账号。</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={onUpload} disabled={busy} className={btnCls("secondary")}>上传我的简历</button>
            <button type="button" onClick={onConfirm} disabled={busy || loading || !info || !previewUrl}
              className={btnCls("primary")} autoFocus>
              {busy ? "正在准备默认简历…" : startAfterConfirm ? "确认并开始体验" : "确认使用默认简历"}
            </button>
          </div>
        </div>
      </div>
    </div>
  </dialog>;
}
