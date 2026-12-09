"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type PointerEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import CodeEditor, { type CodingProblem } from "@/components/CodeEditor";
import AnswerComposer, { type AnswerComposerHandle } from "@/components/interview/AnswerComposer";
import DisconnectOverlay from "@/components/interview/DisconnectOverlay";
import InterviewFinalizingPanel from "@/components/interview/InterviewFinalizingPanel";
import InterviewStagePanel from "@/components/interview/InterviewStagePanel";
import MessageTimeline, { type ChatMsg } from "@/components/interview/MessageTimeline";
import { Badge, ErrorBanner, IconSparkles, Logo } from "@/components/ui";
import s from "@/components/interview/InterviewWorkspace.module.css";
import { useToast } from "@/components/Toast";
import { ApiError, api, getToken, newSubmissionId } from "@/lib/api";
import { friendlyInterviewError } from "@/lib/interviewError";
import { streamPost } from "@/lib/sse";
import { useInterviewWebSocket } from "@/hooks/useInterviewWebSocket";
import { useVoiceEnabled } from "@/lib/voice";
import { loadDraft, removeDraft, saveDraft } from "@/lib/drafts";

type SessionInfo = {
  session_id: number;
  status: string;
  stage: string;
  history: ChatMsg[];
  topics: string[];
  current_coding: CodingProblem | null;
  rounds_used: number;
  total_rounds: number;
  version: number;
  processing: boolean;
  last_submission_id?: string | null;
};
type StreamDone = {
  message: string;
  stage: string;
  status: string;
  finished: boolean;
};
type NextQuestionDraft = { question: string; text: string };

const TTS_KEY = "fa_tts_autoplay";

function ResizableCodingFrame({ children }: { children: ReactNode }) {
  const [height, setHeight] = useState<number | null>(null);
  const drag = useRef<{ y: number; h: number } | null>(null);

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.parentElement;
    if (!box) return;
    drag.current = { y: e.clientY, h: box.getBoundingClientRect().height };
    e.currentTarget.setPointerCapture(e.pointerId);
    e.preventDefault();
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    const next = drag.current.h + (drag.current.y - e.clientY);
    const max = typeof window === "undefined" ? next : window.innerHeight * 0.9;
    setHeight(Math.round(Math.min(Math.max(next, 240), max)));
  };
  const onPointerUp = () => {
    drag.current = null;
  };

  return (
    <div
      className="relative mx-auto w-full max-w-5xl"
      style={{ height: height ?? "58vh", minHeight: 240, maxHeight: "90vh" }}
    >
      <div
        role="separator"
        aria-orientation="horizontal"
        aria-label="拖动调整编辑器高度"
        title="拖动调整高度"
        className="absolute -top-1 left-0 right-0 z-10 flex h-3 cursor-ns-resize touch-none items-center justify-center"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <span className="h-1 w-12 rounded-full bg-zinc-300 dark:bg-zinc-600" />
      </div>
      <div className="h-full min-h-0">{children}</div>
    </div>
  );
}

export default function ChatPage() {
  const params = useParams();
  const sessionId = params.sessionId as string;
  const router = useRouter();
  const toast = useToast();
  const [info, setInfo] = useState<SessionInfo | null>(null);
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [nextDraft, setNextDraft] = useState<NextQuestionDraft | null>(null);
  const [questionReady, setQuestionReady] = useState(false);
  const nextDraftRef = useRef<NextQuestionDraft | null>(null);
  const [sending, setSending] = useState(false);
  const [streaming, setStreaming] = useState(false);
  // 最后一题的总结文本会先于终评报告完成。单靠 info.processing 会让
  // 流式文本已经结束后仍显示“正在评估”的三个点，因此单独记录终评阶段。
  const [finalizing, setFinalizing] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [openingReport, setOpeningReport] = useState(false);
  const [quitting, setQuitting] = useState(false);
  const [disconnected, setDisconnected] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);
  const [ttsAutoPlay, setTtsAutoPlay] = useState(false);
  const voiceEnabled = useVoiceEnabled();
  const composerRef = useRef<AnswerComposerHandle>(null);

  const tokenBuffer = useRef("");
  const streamFrame = useRef<number | null>(null);
  const streamedText = useRef("");
  const lastStreamTokenAt = useRef<number | null>(null);
  const sendingRef = useRef(false);
  const streamingRef = useRef(false);
  const pendingSubmission = useRef<{ id: string; text: string; version: number } | null>(null);
  const wsSubmissionId = useRef<string | null>(null);
  const terminalRef = useRef(false);
  const [draftSession, setDraftSession] = useState<string | null>(null);

  useEffect(() => {
    const saved = loadDraft<{ text: string; pending: typeof pendingSubmission.current }>(`answer:${sessionId}`);
    setInput(saved?.text ?? "");
    pendingSubmission.current = saved?.pending ?? null;
    setDraftSession(sessionId);
  }, [sessionId]);

  useEffect(() => {
    if (draftSession === sessionId) saveDraft(`answer:${sessionId}`, { text: input, pending: pendingSubmission.current });
  }, [input, sessionId, draftSession]);

  const acknowledge = useCallback((question?: string) => {
    const pending = pendingSubmission.current;
    if (!pending) return;
    const staged = nextDraftRef.current ?? loadDraft<NextQuestionDraft>(`next-answer:${sessionId}`);
    pendingSubmission.current = null;
    if (question && staged?.question === question) {
      setInput(staged.text);
      saveDraft(`answer:${sessionId}`, { text: staged.text, pending: null });
      removeDraft(`next-answer:${sessionId}`);
    } else {
      setInput((value) => value.trim() === pending.text ? "" : value);
      removeDraft(`answer:${sessionId}`);
    }
    nextDraftRef.current = null;
    setNextDraft(null);
  }, [sessionId]);

  const acceptSnapshot = useCallback((d: SessionInfo) => {
    if (terminalRef.current && d.status !== "finished" && d.stage !== "FINISHED") return;
    if (pendingSubmission.current?.id === d.last_submission_id) {
      acknowledge(d.history[d.history.length - 1]?.text);
    }
    else if (!d.processing && pendingSubmission.current) {
      // Server confirmed no operation is running; a fresh retry may use the new version.
      pendingSubmission.current = null;
    }
    setInfo(d);
    setMsgs(d.history);
    if (d.stage === "SUMMARIZING") setFinalizing(true);
    if (d.status === "finished" || d.stage === "FINISHED") {
      terminalRef.current = true;
      setFinalizing(false);
    }
    setDisconnected(false);
  }, [acknowledge]);

  const resetStream = useCallback(() => {
    if (streamFrame.current !== null) {
      window.cancelAnimationFrame(streamFrame.current);
      streamFrame.current = null;
    }
    tokenBuffer.current = "";
    streamedText.current = "";
    lastStreamTokenAt.current = null;
    streamingRef.current = false;
  }, []);

  useEffect(() => {
    if (!voiceEnabled) {
      setTtsAutoPlay(false);
      return;
    }
    try {
      setTtsAutoPlay(localStorage.getItem(TTS_KEY) === "1");
    } catch {
      setTtsAutoPlay(false);
    }
  }, [voiceEnabled]);

  const refreshSession = useCallback(async () => {
    const pending = pendingSubmission.current;
    try {
      const d = await api<SessionInfo>(`/api/interview/session/${sessionId}`);
      // An older poll must not replace the in-flight or newly confirmed question.
      if (pendingSubmission.current !== pending) return;
      const confirmed = pending && pending.id === d.last_submission_id && !d.processing;
      if (pending && sendingRef.current && !confirmed) return;
      // The database can commit before paced text finishes reaching the browser.
      // Only use a confirmed snapshot as fallback once the stream has gone quiet.
      if (confirmed && lastStreamTokenAt.current !== null &&
          performance.now() - lastStreamTokenAt.current < 1000) return;
      // WebSocket 的 done 事件偶尔可能在问题已经落库后丢失。此时服务端
      // 快照是最终事实：同一 submission 已确认且没有 pending operation，
      // 必须关闭前端 loading，否则会一直停留在“准备下一问”。
      if (confirmed) {
        resetStream();
        sendingRef.current = false;
        setSending(false);
        setStreaming(false);
      }
      acceptSnapshot(d);
    } catch {
      setDisconnected(true);
    }
  }, [sessionId, acceptSnapshot, resetStream]);

  const handleStreamToken = useCallback((text: string, submissionId: string | null) => {
    if (!text || nextDraftRef.current || terminalRef.current || !submissionId || pendingSubmission.current?.id !== submissionId) return;
    lastStreamTokenAt.current = performance.now();
    streamedText.current += text;
    if (streamedText.current.includes("本轮面试已全部结束") || streamedText.current.includes("汇总你的表现")) {
      setFinalizing(true);
    }
    if (!streamingRef.current) {
      streamingRef.current = true;
      setStreaming(true);
    }
    tokenBuffer.current += text;
    if (streamFrame.current !== null) return;
    // Coalesce bursts into one paint, without replaying already received text.
    streamFrame.current = window.requestAnimationFrame(() => {
      streamFrame.current = null;
      const chunk = tokenBuffer.current;
      tokenBuffer.current = "";
      setMsgs((messages) => {
        const last = messages[messages.length - 1];
        if (last?.role === "interviewer" && last.streaming) {
          return [...messages.slice(0, -1), { ...last, text: last.text + chunk }];
        }
        return [...messages, { role: "interviewer", text: chunk, streaming: true }];
      });
    });
  }, []);

  const handleQuestionReady = useCallback((question: string, submissionId: string | null) => {
    if (!question || !submissionId || pendingSubmission.current?.id !== submissionId ||
        terminalRef.current || nextDraftRef.current) return;
    resetStream();
    setStreaming(false);
    const saved = loadDraft<NextQuestionDraft>(`next-answer:${sessionId}`);
    const draft = saved?.question === question ? saved : { question, text: "" };
    nextDraftRef.current = draft;
    setNextDraft(draft);
    setQuestionReady(true);
    setMsgs((messages) => {
      const last = messages[messages.length - 1];
      const ready: ChatMsg = { role: "interviewer", text: question };
      return last?.role === "interviewer" && last.streaming
        ? [...messages.slice(0, -1), ready]
        : [...messages, ready];
    });
    window.requestAnimationFrame(() => composerRef.current?.focus());
  }, [resetStream, sessionId]);

  const handleStreamDone = useCallback(
    (raw: StreamDone, submissionId: string | null) => {
      if (!submissionId || pendingSubmission.current?.id !== submissionId) return;
      const message = raw.message || streamedText.current;
      const readyQuestion = nextDraftRef.current?.question;
      resetStream();
      setStreaming(false);
      acknowledge(message);
      const finished = raw.finished || raw.status === "finished" || raw.stage === "FINISHED";
      if (raw.stage === "SUMMARIZING") setFinalizing(true);
      if (finished) setFinalizing(false);
      if (finished) {
        terminalRef.current = true;
        // done 已经携带最终状态，先更新 UI，不等待下一次轮询才显示结束页。
        setInfo((current) => current ? {
          ...current,
          status: raw.status || "finished",
          stage: raw.stage || "FINISHED",
          processing: false,
        } : current);
      }
      if (!finished && message && message !== readyQuestion) {
        setMsgs((messages) => {
          const last = messages[messages.length - 1];
          const confirmed: ChatMsg = { role: "interviewer", text: message };
          return last?.role === "interviewer" && (last.streaming || readyQuestion)
            ? [...messages.slice(0, -1), confirmed]
            : [...messages, confirmed];
        });
      }
      // Keep input locked until the latest submission version / coding state arrives.
      void refreshSession().finally(() => {
        sendingRef.current = false;
        setSending(false);
        window.requestAnimationFrame(() => composerRef.current?.focus());
      });
    },
    [acknowledge, resetStream, refreshSession]
  );

  const handleStreamError = useCallback(
    (msg: string) => {
      resetStream();
      sendingRef.current = false;
      setSending(false);
      setStreaming(false);
      setFinalizing(false);
      setQuestionReady(false);
      // Do not leave a provisional question paired with an editable old answer.
      // The pending answer and any next-question draft have separate storage.
      if (nextDraftRef.current) {
        nextDraftRef.current = null;
        setNextDraft(null);
        setMsgs((messages) => messages.slice(0, -1));
      }
      void refreshSession();
      const text = friendlyInterviewError(msg);
      toast.err(text);
      setDisconnected(text === "发送失败，请再试一次");
    },
    [refreshSession, resetStream, toast]
  );

  const wsEnabled =
    !!info && !finalizing && info.status === "active" && info.stage !== "FINISHED" && info.stage !== "SUMMARIZING";

  const { resync, sendAnswer } = useInterviewWebSocket(
    sessionId,
    {
      onOpen: () => {
        setWsConnected(true);
        setDisconnected(false);
      },
      onClose: () => {
        setWsConnected(false);
        if (wsEnabled && !sendingRef.current && !streamingRef.current) {
          setDisconnected(true);
        }
      },
      onSnapshot: (data) => {
        if (sendingRef.current || streamingRef.current) return;
        acceptSnapshot(data as SessionInfo);
      },
      onToken: (text) => handleStreamToken(text, wsSubmissionId.current),
      onQuestionReady: (text) => handleQuestionReady(text, wsSubmissionId.current),
      onDone: (data) => {
        const id = wsSubmissionId.current;
        wsSubmissionId.current = null;
        handleStreamDone(data, id);
      },
      onError: (message) => {
        const id = wsSubmissionId.current;
        wsSubmissionId.current = null;
        if (id && pendingSubmission.current?.id !== id) return;
        handleStreamError(message);
      },
    },
    wsEnabled
  );

  useEffect(() => resetStream, [resetStream]);

  function updateNextDraft(text: string) {
    const draft = nextDraftRef.current;
    if (!draft) return;
    const updated = { ...draft, text };
    nextDraftRef.current = updated;
    setNextDraft(updated);
    saveDraft(`next-answer:${sessionId}`, updated);
  }

  function toggleTts() {
    setTtsAutoPlay((v) => {
      const next = !v;
      try {
        localStorage.setItem(TTS_KEY, next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
  }

  function openReport() {
    if (openingReport) return;
    setOpeningReport(true);
    window.location.assign(`/report/${sessionId}`);
  }

  async function quitInterview() {
    if (quitting || sending || streaming) return;
    const ok = window.confirm(
      "确定中途退出本场面试吗？退出后不会生成完整报告，可随时再开一场。"
    );
    if (!ok) return;
    setQuitting(true);
    try {
      await api(`/api/interview/session/${sessionId}/abandon`, { method: "POST" });
      window.location.assign("/dashboard");
    } catch (e) {
      setQuitting(false);
      alert(e instanceof Error ? e.message : "退出失败，请重试");
    }
  }

  function load() {
    setLoadError("");
    api<SessionInfo>(`/api/interview/session/${sessionId}`)
      .then((d) => {
        acceptSnapshot(d);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          router.replace("/login");
        } else {
          setLoadError(e instanceof Error ? e.message : "加载失败");
          setDisconnected(true);
        }
      });
  }

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    load();
  }, [sessionId, router]);

  useEffect(() => {
    if (!info || info.status !== "active" || info.stage === "FINISHED") return;
    // 提交期间即使 WebSocket 仍在线也要保留快照轮询，作为 done 事件
    // 丢失、代理中断或服务端重连时的最终状态兜底。
    const waitingForFinalReport = finalizing || info.stage === "SUMMARIZING";
    if (wsConnected && !waitingForFinalReport && !info.processing && !sending && !streaming) return;
    const id = window.setInterval(() => {
      void refreshSession();
    }, waitingForFinalReport ? 1500 : sending || streaming ? 5000 : 20000);
    return () => window.clearInterval(id);
  }, [info?.status, info?.stage, info?.processing, refreshSession, wsConnected, sending, streaming, finalizing]);

  useEffect(() => {
    if (!info?.current_coding || info.stage !== "ASKING") return;
    if (info.current_coding.templates_by_mode) return;
    api<SessionInfo>(`/api/interview/session/${sessionId}`)
      .then((d) => {
        if (d.current_coding?.templates_by_mode) setInfo(d);
      })
      .catch(() => {});
  }, [info?.current_coding, info?.stage, sessionId]);

  async function send() {
    const text = input.trim();
    if (!text || sendingRef.current || sending || streaming || !info || info.processing) return;
    const pending = pendingSubmission.current?.text === text ? pendingSubmission.current : {
      id: newSubmissionId(), text, version: info.version,
    };
    pendingSubmission.current = pending;
    saveDraft(`answer:${sessionId}`, { text: input, pending });
    sendingRef.current = true;
    setSending(true);
    setFinalizing(false);
    setQuestionReady(false);
    resetStream();
    setMsgs((m) => [...m, { role: "candidate", text }]);
    try {
      if (sendAnswer(text, pending.id, pending.version)) {
        wsSubmissionId.current = pending.id;
        return;
      }

      await streamPost(
        `/api/interview/session/${sessionId}/answer/stream?question_ready=true`,
        { text, submission_id: pending.id, expected_version: pending.version },
        {
          onToken: (chunk) => handleStreamToken(chunk, pending.id),
          onQuestionReady: (question) => handleQuestionReady(question, pending.id),
          onDone: (raw) => handleStreamDone(raw as StreamDone, pending.id),
          onError: (msg) => {
            if (pendingSubmission.current?.id === pending.id) handleStreamError(msg);
          },
        }
      );
    } catch (e) {
      if (pendingSubmission.current?.id === pending.id) {
        handleStreamError(e instanceof Error ? e.message : "发送失败，请刷新进度后重试");
      }
    }
  }

  async function onCodingSubmitted(_judge: unknown, _review: unknown, message: string) {
    setMsgs((m) => [...m, { role: "interviewer", text: message, kind: "coding" }]);
    try {
      const d = await api<SessionInfo>(`/api/interview/session/${sessionId}`);
      setInfo(d);
      setMsgs(d.history);
    } catch {
      setDisconnected(true);
    }
  }

  const showCoding = info?.current_coding && info.stage === "ASKING";
  const isSummarizing = finalizing || info?.stage === "SUMMARIZING";
  const isActive =
    info?.status === "active" && info?.stage !== "FINISHED" && !isSummarizing;
  const isAbandoned = info?.status === "abandoned";
  const isFinished = info?.status === "finished" || info?.stage === "FINISHED";
  // `total_rounds` is the answer budget used to decide whether a follow-up is
  // allowed.  Reaching it does not mean the plan has ended: the current
  // answer may still advance to the next planned question.  The previous
  // `processing && rounds_used >= total_rounds` shortcut showed the report
  // panel while that next question was being generated, which made the page
  // say "面试已结束" and then display another question.  Only an explicit
  // summarizing/terminal state may enter the finalizing UI.
  const isFinalizingStage = isSummarizing;
  const progressPercent =
    info && info.total_rounds > 0
      ? Math.max(0, Math.min(100, Math.round((info.rounds_used / info.total_rounds) * 100)))
      : 0;

  return (
    <div className={s.workspace}>
      <DisconnectOverlay
        visible={disconnected && isActive}
        onRetry={() => {
          resync();
          void refreshSession();
        }}
      />

      <header className={s.topbar}>
        <div className={s.topbarBrand}><Link href="/dashboard" aria-label="返回工作台"><Logo size="sm" /></Link><span className={s.topbarDivider} /><Link href="/dashboard" className={s.backLink}>← 工作台</Link></div>
        <div className={s.topbarTitle}><span className={s.liveDot} /><span>{!info ? "正在连接面试" : isAbandoned ? "已中途退出" : isFinalizingStage ? "正在生成报告" : isActive ? "面试进行中" : "面试已结束"}</span><span className={s.roundText}>{info ? `${info.rounds_used} / ${info.total_rounds} 已作答` : ""}</span></div>
        <div className={s.topbarActions}>{isActive && <button type="button" onClick={quitInterview} disabled={quitting || sending || streaming || Boolean(info?.processing)}>{quitting ? "退出中…" : "中途退出"}</button>}<Link href="/interview/new">新建面试</Link></div>
      </header>

      <div className={s.progressTrack} role="progressbar" aria-label="面试进度" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progressPercent}>
        <div
          className={s.progressFill}
          style={{ width: `${progressPercent}%` }}
        />
      </div>

      <div className={s.body}>
        {loadError ? <ErrorBanner message={loadError} onRetry={load} /> : null}

        {showCoding && info?.current_coding ? (
          <div className={s.codingArea}>
            <div className="mx-auto flex w-full max-w-5xl flex-col gap-4">
              <MessageTimeline messages={msgs} ttsAutoPlay={ttsAutoPlay} voiceEnabled={voiceEnabled} />
              <ResizableCodingFrame>
                <CodeEditor
                  key={`${sessionId}-${info.current_coding.slug}-${info.current_coding.templates_by_mode ? "v2" : "v1"}`}
                  sessionId={sessionId}
                  version={info.version}
                  problem={info.current_coding}
                  onSubmitted={onCodingSubmitted}
                />
              </ResizableCodingFrame>
            </div>
          </div>
        ) : (
          <div className={s.paperArea}>
          <div className={s.paper}>
            <div className={s.paperHeading}><span>DEEPASK / 模拟面试</span><span>{info ? `共 ${info.total_rounds} 轮练习` : "正在同步进度"}</span></div>
            <div className={s.questionArea}>
              <InterviewStagePanel
                messages={msgs}
                stage={info?.stage ?? ""}
                roundsUsed={info?.rounds_used ?? 0}
                totalRounds={info?.total_rounds ?? 0}
                abandoned={isAbandoned}
                finalizing={isFinalizingStage}
              />
            </div>

            <div className={s.answerArea}>
              {!isFinalizingStage && !isFinished && !isAbandoned ? (
                <div className={s.answerHeading}>
                  <h2>你的回答<span>YOUR ANSWER</span></h2>
                  {sending || info?.processing ? (
                    <span role="status">{questionReady ? "上一轮保存中，可先作答" : streaming ? "正在接收题目…" : pendingSubmission.current ? "正在评估回答，准备下一问…" : "正在同步题目…"}</span>
                  ) : <span>{input.trim().length} 字</span>}
                </div>
              ) : null}

              <div className={s.answerContent}>
                {isFinalizingStage ? (
                  <InterviewFinalizingPanel abandoned={isAbandoned} finished={isFinished} />
                ) : isFinished || isAbandoned ? (
                  <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-zinc-200 py-8 dark:border-zinc-700">
                    <span className="inline-flex items-center gap-1.5 text-sm text-zinc-500">
                      <IconSparkles className="h-4 w-4 text-sky-500" />
                      {isAbandoned ? "本场已中途退出" : "面试已结束"}
                    </span>
                    {!isAbandoned ? (
                      <button
                        type="button"
                        onClick={openReport}
                        disabled={openingReport}
                        className="rounded-xl bg-sky-600 px-5 py-2 text-sm font-medium text-white hover:bg-sky-500 disabled:opacity-70"
                      >
                        {openingReport ? "正在打开报告…" : "查看面试报告"}
                      </button>
                    ) : (
                      <Link
                        href="/interview/new"
                        className="rounded-xl bg-sky-600 px-5 py-2 text-sm font-medium text-white hover:bg-sky-500"
                      >
                        再开一场
                      </Link>
                    )}
                  </div>
                ) : (
                  <div className={s.composerArea}>
                    <AnswerComposer
                      ref={composerRef}
                      value={nextDraft?.text ?? input}
                      onChange={nextDraft ? updateNextDraft : setInput}
                      onSend={send}
                      disabled={!isActive}
                      sending={sending || streaming || Boolean(info?.processing)}
                      allowDraftWhileSending={questionReady}
                      voiceEnabled={voiceEnabled}
                    />
                  </div>
                )}
              </div>

              {!isFinalizingStage && !isFinished && !isAbandoned ? (
                <p className={s.keyboardHint}><span><kbd>Enter</kbd> 发送 · <kbd>Shift + Enter</kbd> 换行</span><span>先组织思路，再从容回答。</span></p>
              ) : null}
            </div>
          </div>
          </div>
        )}
      </div>

      <footer className={s.footer}>
        <span>
          已作答 <b>{info?.rounds_used ?? 0}</b> 题
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-sky-300" />
          {sending ? "正在提交回答" : isFinished || isAbandoned ? "本场记录已保存" : input.trim() ? "草稿已保存在本机" : "准备好后开始回答"}
        </span>
      </footer>
    </div>
  );
}
