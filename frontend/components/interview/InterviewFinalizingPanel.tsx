"use client";

export default function InterviewFinalizingPanel({
  abandoned = false,
  finished = false,
}: {
  abandoned?: boolean;
  finished?: boolean;
}) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-5 rounded-xl border border-sky-100 bg-sky-50/50 px-6 py-10 text-center dark:border-sky-900/50 dark:bg-sky-950/20">
      <span className="relative flex h-16 w-16 items-center justify-center">
        <span className="absolute inset-0 animate-ping rounded-full bg-sky-200/60 dark:bg-sky-900/40" />
        <span className="absolute inset-1 rounded-full bg-white dark:bg-zinc-900" />
        <span className="absolute inset-1 animate-spin rounded-full border-2 border-transparent border-t-sky-600 border-r-sky-300" />
        <span className="relative flex h-7 w-7 items-center justify-center rounded-full bg-sky-600 text-white">
          <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="m5 13 4 4L19 7" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
      </span>

      <div>
        <p className="text-base font-semibold text-zinc-900 dark:text-zinc-50">
          {abandoned ? "本场已中途退出" : finished ? "面试已结束" : "最后一题已完成"}
        </p>
        <p className="mt-1.5 text-sm text-zinc-500 dark:text-zinc-400">
          {abandoned
            ? "本场没有生成完整报告。可以回到工作台再开一场。"
            : finished
              ? "面试报告已生成，可以查看本场结果。"
              : "正在评估你的表现并生成面试报告…"}
        </p>
      </div>

      {!abandoned && !finished ? (
        <>
          <div className="flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-sky-500" style={{ animationDelay: "0ms" }} />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-sky-500" style={{ animationDelay: "120ms" }} />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-sky-500" style={{ animationDelay: "240ms" }} />
          </div>
          <p className="text-[11px] text-zinc-400">回答已提交，请先不要关闭本页</p>
        </>
      ) : null}
    </div>
  );
}
