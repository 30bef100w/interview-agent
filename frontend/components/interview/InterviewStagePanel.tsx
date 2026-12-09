"use client";

import { useLayoutEffect, useRef } from "react";
import MarkdownRenderer from "@/components/MarkdownRenderer";

import type { ChatMsg } from "./MessageTimeline";
import s from "./InterviewWorkspace.module.css";

const STAGE_LABEL: Record<string, string> = {
  INTRO: "自我介绍",
  ASKING: "项目与技术问答",
  SUMMARIZING: "总结与报告",
  FINISHED: "已结束",
};

type Props = {
  messages: ChatMsg[];
  stage: string;
  roundsUsed: number;
  totalRounds: number;
  abandoned?: boolean;
  finalizing?: boolean;
};

export default function InterviewStagePanel({
  messages,
  stage,
  roundsUsed,
  totalRounds,
  abandoned = false,
  finalizing = false,
}: Props) {
  const questionRef = useRef<HTMLDivElement>(null);
  let lastIndex = messages.length - 1;
  while (lastIndex >= 0 && messages[lastIndex].role !== "interviewer") lastIndex -= 1;
  const last = messages[lastIndex];

  useLayoutEffect(() => {
    if (questionRef.current) questionRef.current.scrollTop = 0;
  }, [lastIndex]);

  const streaming = Boolean(last?.streaming);
  const finished = stage === "FINISHED" || abandoned;
  const summarizing = finalizing || stage === "SUMMARIZING";
  return (
    <section className={s.questionSheet} aria-label="当前面试题目">
      <div className={s.questionMeta}>
        <span className={s.questionNumber}>{totalRounds ? String(Math.min(roundsUsed + 1, totalRounds)).padStart(2, "0") : "—"}</span>
        <div><span className={s.questionKicker}>{summarizing ? "INTERVIEW STATUS" : "CURRENT QUESTION"}</span><p>{summarizing ? "总结与报告" : STAGE_LABEL[stage] ?? "正在加载题目"}</p></div>
        <span className={s.interviewerState}><i />{abandoned ? "已退出" : finished ? "已完成" : summarizing ? "正在整理报告" : streaming ? "面试官正在提问" : "AI 面试官"}</span>
      </div>

      <div ref={questionRef} className={s.questionText} role="region" aria-label="题目正文" tabIndex={0} aria-live={streaming ? "off" : "polite"}>
        {finished ? (
          <p className="text-[16px] leading-relaxed text-zinc-500 dark:text-zinc-400">
            {abandoned ? "本场已中途退出，没有生成完整报告。" : "本场面试已结束，报告已生成。"}
          </p>
        ) : summarizing ? (
          <p className="text-[16px] leading-relaxed text-zinc-500 dark:text-zinc-400">
            最后一题已完成，正在汇总你的表现并生成报告，请稍候…
          </p>
        ) : last ? (
          streaming ? (
            <div className="whitespace-pre-wrap font-brand">
              {last.text}
              <span className="streaming-typing" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
            </div>
          ) : (
            <div className="font-brand">
              <MarkdownRenderer content={last.text || "…"} size="inherit" />
            </div>
          )
        ) : (
          <p className="text-sm text-zinc-400">等待面试官开场…</p>
        )}
      </div>

    </section>
  );
}
