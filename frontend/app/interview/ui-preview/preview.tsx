"use client";

import Link from "next/link";
import { useState } from "react";

import AnswerComposer from "@/components/interview/AnswerComposer";
import InterviewStagePanel from "@/components/interview/InterviewStagePanel";
import { Logo } from "@/components/ui";
import s from "@/components/interview/InterviewWorkspace.module.css";

// Development-only review of the same question and composer used in live sessions.
export default function InterviewPreview() {
  const [answer, setAnswer] = useState("");
  const [submitted, setSubmitted] = useState(false);

  return (
    <div className={s.workspace}>
      <header className={s.topbar}>
        <div className={s.topbarBrand}>
          <Link href="/dashboard" aria-label="返回工作台"><Logo size="sm" /></Link>
          <span className={s.topbarDivider} />
          <Link href="/dashboard" className={s.backLink}>← 工作台</Link>
        </div>
        <div className={s.topbarTitle}><span className={s.liveDot} /><span>界面预览 · 示例内容</span><span className={s.roundText}>不创建面试记录</span></div>
        <div className={s.topbarActions}><Link href="/interview/new">开始真实面试</Link></div>
      </header>
      <div className={s.progressTrack}><div className={s.progressFill} style={{ width: "25%" }} /></div>
      <div className={s.body}>
        <div className={s.paperArea}>
          <div className={s.paper}>
            <div className={s.paperHeading}><span>DEEPASK / 模拟面试</span><span>上下作答 · 布局预览</span></div>
            <div className={s.questionArea}>
              <InterviewStagePanel
                messages={[{ role: "interviewer", text: "请结合一个你做过的项目，介绍你是如何设计缓存方案的。\n\n当缓存与数据库中的数据不一致时，你会如何排查和处理？" }]}
                stage="ASKING"
                roundsUsed={2}
                totalRounds={8}
              />
            </div>
            <div className={s.answerArea}>
              <div className={s.answerHeading}><h2>你的回答<span>YOUR ANSWER</span></h2><span>{answer.trim().length} 字</span></div>
              <div className={s.answerContent}>
                <div className={s.composerArea}>
                  <AnswerComposer
                    value={answer}
                    onChange={text => { setAnswer(text); setSubmitted(false); }}
                    onSend={() => setSubmitted(true)}
                    voiceEnabled
                  />
                </div>
              </div>
              <p className={s.keyboardHint}><span><kbd>Enter</kbd> 发送 · <kbd>Shift + Enter</kbd> 换行</span><span>先组织思路，再从容回答。</span></p>
            </div>
          </div>
        </div>
      </div>
      <footer className={s.footer}><span>本地界面预览</span><span role="status">{submitted ? "已验证发送操作 · 回答未提交到面试系统" : "示例题目 · 输入仅用于预览"}</span></footer>
    </div>
  );
}
