"use client";

import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";

import { IconSend } from "@/components/ui";
import { useRecordedTranscription } from "@/hooks/useRecordedTranscription";
import { canUseMicrophone, micBlockedMessage } from "@/lib/mic";
import { appendSpeechDraft } from "@/lib/speech-draft";

export type AnswerComposerHandle = { focus: () => void };

type Props = {
  value: string;
  onChange: (text: string) => void;
  onSend: () => void;
  disabled?: boolean;
  sending?: boolean;
  allowDraftWhileSending?: boolean;
  voiceEnabled?: boolean;
};

const ERROR_HINT = /失败|拒绝|超时|无法|不支持|为空|超过|不可用/;

const AnswerComposer = forwardRef<AnswerComposerHandle, Props>(function AnswerComposer(
  { value, onChange, onSend, disabled = false, sending = false, allowDraftWhileSending = false, voiceEnabled = false }, ref
) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const valueRef = useRef(value);
  valueRef.current = value;
  const [microphone, setMicrophone] = useState({ available: false, hint: "正在检查麦克风…" });
  const micAvailable = microphone.available;

  useEffect(() => {
    setMicrophone({ available: canUseMicrophone(), hint: micBlockedMessage() });
  }, []);

  useImperativeHandle(ref, () => ({ focus: () => textareaRef.current?.focus({ preventScroll: true }) }));

  function updateDraft(text: string) {
    valueRef.current = text;
    onChange(text);
  }

  const recording = useRecordedTranscription(text =>
    updateDraft(appendSpeechDraft(valueRef.current, text))
  );
  const voiceBusy = recording.phase !== "idle";
  const canSend = !disabled && !sending && !voiceBusy && !!value.trim();
  const hintIsError = ERROR_HINT.test(recording.hint);

  useEffect(() => {
    if (disabled || sending || !voiceEnabled) recording.cancel();
  }, [disabled, sending, voiceEnabled, recording.cancel]);

  function cancelVoice() {
    recording.cancel();
    recording.clearHint();
  }

  function toggleVoice() {
    if (
      disabled ||
      sending ||
      !micAvailable ||
      recording.phase === "requesting" ||
      recording.phase === "transcribing"
    ) {
      return;
    }
    if (recording.phase === "recording") {
      recording.stop();
      return;
    }
    recording.clearHint();
    void recording.start();
  }

  const voiceHint = !micAvailable
    ? microphone.hint
    : recording.phase === "recording"
      ? "正在录音… 再点麦克风停止（最长 60 秒）"
      : recording.phase === "requesting"
        ? "等待麦克风权限…"
        : recording.phase === "transcribing"
          ? "正在识别…"
          : recording.hint || "点击麦克风开始录音，停止后自动转文字";

  return (
    <div
      className="answer-composer relative z-20 w-full rounded-2xl border border-zinc-200 bg-white p-3 shadow-sm dark:border-zinc-700 dark:bg-zinc-900"
      onMouseDown={event => {
        const el = event.target as HTMLElement;
        if (el.closest("button, textarea, a, input")) return;
        event.preventDefault();
        textareaRef.current?.focus();
      }}
    >
      <textarea
        ref={textareaRef}
        value={value}
        onChange={event => {
          cancelVoice();
          updateDraft(event.target.value);
        }}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing || event.keyCode === 229) return;
          if (event.key === "Enter" && (!event.shiftKey || event.ctrlKey || event.metaKey)) {
            event.preventDefault();
            if (canSend) onSend();
          }
        }}
        rows={3}
        disabled={disabled || (sending && !allowDraftWhileSending)}
        aria-label="回答输入框"
        placeholder={
          voiceEnabled
            ? "输入回答，或点击麦克风录音转文字，确认后发送"
            : "输入回答，Enter 发送"
        }
        className="answer-input relative z-10 w-full resize-none bg-white text-sm text-zinc-900 caret-zinc-900 outline-none placeholder:text-zinc-400 [transform:translateZ(0)] dark:bg-zinc-900 dark:text-zinc-50 dark:caret-zinc-50"
      />
      <div className="answer-toolbar mt-2 flex items-end justify-between gap-2">
        <div className="answer-tools flex flex-wrap items-center gap-2">
          {voiceEnabled ? (
            <>
              <button
                type="button"
                onClick={toggleVoice}
                disabled={
                  disabled ||
                  sending ||
                  !micAvailable ||
                  recording.phase === "requesting" ||
                  recording.phase === "transcribing"
                }
                className={`flex h-9 w-9 items-center justify-center rounded-full text-white transition-colors disabled:opacity-40 ${
                  recording.phase === "recording"
                    ? "animate-pulse bg-red-500"
                    : "bg-sky-600 hover:bg-sky-500"
                }`}
                aria-label={recording.phase === "recording" ? "停止录音并转文字" : "开始录音转文字"}
                aria-pressed={recording.phase === "recording"}
                title={micAvailable ? "录音结束后上传转文字" : microphone.hint}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M12 14a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v5a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2Z" />
                </svg>
              </button>
              {voiceBusy ? (
                <button
                  type="button"
                  onClick={cancelVoice}
                  className="text-xs text-zinc-500 hover:text-red-500"
                >
                  取消语音
                </button>
              ) : null}
              <span
                role="status"
                aria-live="polite"
                className={`basis-full text-xs ${hintIsError ? "text-red-500" : "text-zinc-500"}`}
              >
                {voiceHint}
              </span>
            </>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => {
            if (canSend) onSend();
          }}
          disabled={!canSend}
          title={voiceBusy ? "请先停止语音，确认文字后再发送" : "发送回答"}
          className="answer-send inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-500 disabled:opacity-40"
        >
          <IconSend className="h-4 w-4" />
          发送
        </button>
      </div>
    </div>
  );
});

export default AnswerComposer;
