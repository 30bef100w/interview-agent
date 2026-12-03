"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { btnCls } from "@/components/ui";
import { userStorageKey } from "@/lib/api";

const KEY = "fa_onboarding_done";

const STEPS = [
  {
    title: "准备简历",
    desc: "可上传本人 PDF，也可用默认虚拟简历先体验。",
    href: "/resume/upload",
    cta: "去上传",
  },
  {
    title: "开始模拟面试",
    desc: "选全流程或专项，设置轮次，进入真实技术面节奏。",
    href: "/interview/new",
    cta: "去开练",
  },
  {
    title: "查看报告复盘",
    desc: "逐题评分、雷达图与建议，支持导出 Word / PDF。",
    href: "/history",
    cta: "看记录",
  },
];

export default function OnboardingModal() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    try {
      if (!localStorage.getItem(userStorageKey(KEY))) setOpen(true);
    } catch {
      /* ignore */
    }
  }, []);

  function dismiss() {
    try {
      localStorage.setItem(userStorageKey(KEY), "1");
    } catch {
      /* ignore */
    }
    setOpen(false);
  }

  if (!open || pathname === "/interview/new") return null;

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-sky-100 bg-white p-6 shadow-2xl shadow-sky-900/10">
        <p className="text-xs font-medium tracking-[0.18em] text-sky-700">欢迎使用</p>
        <h2 className="mt-2 text-xl font-semibold tracking-tight text-slate-900">
          三步开始你的第一场模拟面试
        </h2>
        <p className="mt-2 text-sm leading-6 text-slate-500">
          可以先用默认虚拟简历试一场；上传本人简历，项目追问会更贴近你的真实经历。
        </p>
        <ol className="mt-6 space-y-3">
          {STEPS.map((s, i) => (
            <li
              key={s.title}
              className="flex items-start gap-3 rounded-xl border border-slate-100 bg-slate-50/80 px-4 py-3"
            >
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sky-600 text-xs font-semibold text-white">
                {i + 1}
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold text-slate-900">{s.title}</div>
                <p className="mt-0.5 text-xs leading-5 text-slate-500">{s.desc}</p>
              </div>
              <Link href={s.href} onClick={dismiss} className={btnCls("ghost", "sm")}>
                {s.cta}
              </Link>
            </li>
          ))}
        </ol>
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <button type="button" onClick={dismiss} className={btnCls("secondary")}>
            稍后再说
          </button>
          <Link href="/interview/new" onClick={dismiss} className={btnCls("primary")}>
            先体验一场面试
          </Link>
        </div>
      </div>
    </div>
  );
}
