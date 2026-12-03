"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import {
  Badge,
  IconArrowRight,
  IconChat,
  IconMic,
  IconReport,
  IconChart,
  IconHistory,
  IconUpload,
  IconSparkles,
} from "@/components/ui";
import { api } from "@/lib/api";
import s from "./dashboard.module.css";

type HistoryItem = {
  session_id: number;
  mode: string;
  type: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  rounds_used: number;
  question_count: number;
  has_report: boolean;
};

type Resume = {
  id: number;
  filename: string;
  profile: Record<string, unknown> | null;
  has_file?: boolean;
  is_sample?: boolean;
  created_at: string;
};

type DailyQuestionRes = {
  day: string;
  available: boolean;
  reason?: string;
  question?: {
    text: string;
    company: { id: string; name: string };
    roles: string[];
    difficulty: number;
  };
  review?: { reason?: string; difficulty?: number; degraded?: boolean };
};

type GrowthPoint = { session_id?: number; started_at?: string; overall?: number | null };
type GrowthRes = { session_count: number; points: GrowthPoint[] };

function modeLabel(item: HistoryItem): string {
  if (item.mode === "full") return "全流程混合面";
  const typeLabel: Record<string, string> = {
    project: "项目深挖",
    ba_gu: "八股专场",
    hr: "HR 行为面",
  };
  return `专项 · ${typeLabel[item.type] ?? item.type}`;
}

function fmtTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function statusBadge(status: string) {
  if (status === "finished") return <Badge tone="zinc">已结束</Badge>;
  if (status === "abandoned") return <Badge tone="amber">已退出</Badge>;
  if (status === "failed") return <Badge tone="red">规划失败</Badge>;
  return <Badge tone="emerald">进行中</Badge>;
}

function GrowthSparkline({ points }: { points: GrowthPoint[] }) {
  const values = points
    .map((p) => (typeof p.overall === "number" ? p.overall : null))
    .filter((v): v is number => v !== null);
  if (values.length < 2) return null;

  const width = 600;
  const height = 140;
  const pad = 14;
  const step = (width - pad * 2) / Math.max(values.length - 1, 1);
  const coords = values.map((value, index) => {
    const x = pad + index * step;
    const y = height - pad - (Math.max(0, Math.min(10, value)) / 10) * (height - pad * 2);
    return [x, y] as const;
  });
  const line = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x},${y}`).join(" ");
  const area = `${line} L${coords[coords.length - 1][0]},${height - pad} L${coords[0][0]},${height - pad} Z`;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="mt-3 h-32 w-full" role="img" aria-label="最近综合分趋势">
      <defs>
        <linearGradient id="growth-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0284c7" stopOpacity="0.2" />
          <stop offset="1" stopColor="#0284c7" stopOpacity="0" />
        </linearGradient>
      </defs>
      {[0, 0.5, 1].map((t) => (
        <line
          key={t}
          x1={pad}
          x2={width - pad}
          y1={pad + t * (height - pad * 2)}
          y2={pad + t * (height - pad * 2)}
          stroke="#e2e8f0"
          strokeDasharray="4 6"
        />
      ))}
      <path d={area} fill="url(#growth-fill)" className={s.growthArea} />
      <path d={line} fill="none" stroke="#0284c7" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" pathLength={1} className={s.growthLine} />
      {coords.map(([x, y], index) => (
        <circle key={index} cx={x} cy={y} r={index === coords.length - 1 ? 4 : 2.5} fill="#0284c7" />
      ))}
    </svg>
  );
}

const WEEK_LABELS = ["日", "一", "二", "三", "四", "五", "六"];

function weekBars(items: HistoryItem[]) {
  return Array.from({ length: 7 }, (_, index) => {
    const day = new Date();
    day.setHours(0, 0, 0, 0);
    day.setDate(day.getDate() - (6 - index));
    const next = new Date(day);
    next.setDate(next.getDate() + 1);
    const count = items.filter((item) => {
      const t = new Date(item.started_at).getTime();
      return t >= day.getTime() && t < next.getTime();
    }).length;
    return { label: WEEK_LABELS[day.getDay()], count };
  });
}

export default function DashboardPage() {
  const [username, setUsername] = useState<string | null>(null);
  const [quota, setQuota] = useState<number | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [daily, setDaily] = useState<DailyQuestionRes | null>(null);
  const [dailyLoading, setDailyLoading] = useState(true);
  const [growth, setGrowth] = useState<GrowthPoint[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [feishuOn, setFeishuOn] = useState(false);
  const [feishuBound, setFeishuBound] = useState(false);
  const [feishuName, setFeishuName] = useState("");
  const [feishuBusy, setFeishuBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeError, setNoticeError] = useState("");
  const [todayLabel, setTodayLabel] = useState("");
  const [motionEnabled, setMotionEnabled] = useState(true);

  useEffect(() => {
    const now = new Date();
    setTodayLabel(
      now.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", weekday: "short" })
    );
    api<{ username: string; platform_quota?: number; feishu_bound?: boolean; feishu_name?: string }>("/api/auth/me")
      .then((me) => {
        setUsername(me.username);
        if (typeof me.platform_quota === "number") setQuota(me.platform_quota);
        setFeishuBound(Boolean(me.feishu_bound));
        setFeishuName((me.feishu_name || "").trim());
      })
      .catch(() => {});
    api<{ enabled: boolean }>("/api/auth/feishu/config")
      .then((d) => setFeishuOn(Boolean(d.enabled)))
      .catch(() => setFeishuOn(false));
    api<{ items: HistoryItem[] }>("/api/interview/history?page_size=50")
      .then((res) => setHistory(res.items ?? []))
      .catch(() => setLoadFailed(true));
    api<Resume[]>("/api/resume")
      .then((list) => setResumes(Array.isArray(list) ? list : []))
      .catch(() => setResumes([]));
    api<DailyQuestionRes>("/api/daily/question")
      .then((res) => setDaily(res))
      .catch(() => setDaily(null))
      .finally(() => setDailyLoading(false));
    api<GrowthRes>("/api/interview/growth")
      .then((res) => setGrowth((res.points ?? []).slice(-7)))
      .catch(() => setGrowth([]));

    const q = new URLSearchParams(window.location.search);
    if (q.get("feishu") === "1") setNotice("绑定成功");
    const err = (q.get("feishu_error") || "").trim();
    if (err) setNoticeError(err);
    if (q.get("feishu") === "1" || err) {
      window.history.replaceState({}, "", "/dashboard");
    }
  }, []);

  async function bindFeishu() {
    setNotice("");
    setNoticeError("");
    setFeishuBusy(true);
    try {
      const res = await api<{ authorize_url: string }>("/api/auth/feishu/start?mode=bind");
      window.location.assign(res.authorize_url);
    } catch (error) {
      setNoticeError(error instanceof Error ? error.message : "发起飞书绑定失败");
      setFeishuBusy(false);
    }
  }

  const activeSession = history.find((item) => item.status === "active");
  const finished = history.filter((item) => item.status === "finished");
  const recent = history.slice(0, 3);
  const reports = history.filter((item) => item.has_report).slice(0, 2);
  const resume = resumes[0];
  const bars = weekBars(history);
  const weekTotal = bars.reduce((sum, item) => sum + item.count, 0);
  const last7 = weekTotal;

  const kpis = [
    { label: "累计面试", value: history.length },
    { label: "已出报告", value: finished.length },
    { label: "待继续", value: activeSession ? 1 : 0 },
    { label: "近 7 天", value: last7 },
  ];

  const growthFirst = growth.length ? Number(growth[0]?.overall ?? 0) : 0;
  const growthLast = growth.length ? Number(growth[growth.length - 1]?.overall ?? 0) : 0;
  const growthDelta = growthLast - growthFirst;

  return (
    <div className={s.page} data-motion={motionEnabled ? "on" : "off"}>
      <div className={s.content}>
        <header className={s.masthead}>
          <div className={s.headerAccents} aria-hidden="true"><IconSparkles /><span /><span /></div>
          <div className={s.headerTop}>
            <span className={s.eyebrow}>DEEPASK · 我的练习空间</span>
            <div className={s.headerMeta}>
              <span className={s.date}>{todayLabel || "工作台"}</span>
              <button type="button" className={s.motionToggle} aria-pressed={motionEnabled} aria-label="动态效果" title={motionEnabled ? "关闭动态效果" : "开启动态效果"} onClick={() => setMotionEnabled(enabled => !enabled)}><IconSparkles /></button>
            </div>
          </div>
          <div className={s.headerBody}>
            <div className={s.greeting}>
              <h1 className="font-brand">你好，{username ?? "…"}<span className={s.greetingDot}>。</span></h1>
              <p>今天想练点什么？先看看最近的状态。</p>
            </div>
            <div className={s.headerActions}>
              {quota !== null && <span className={s.quota}>剩余 <strong>{quota.toLocaleString("zh-CN")}</strong> 场</span>}
              <div className={s.actionButtons}>
                <Link href="/usage" className={s.secondaryButton}>用量查询</Link>
                <Link href="/interview/new" className={s.primaryButton}>开始面试<IconArrowRight className="h-4 w-4" /></Link>
              </div>
            </div>
          </div>
          <div className={s.headerRule}><span>每一次认真回答，都离理想更近一点。</span><span>练习 · 思考 · 进步</span></div>
        </header>

        {notice && <div role="status" className={s.success}>{notice}</div>}
        {noticeError && <div role="alert" className={s.error}>{noticeError}</div>}

        <section className={s.metrics} aria-label="练习概览">
          {kpis.map((kpi, index) => {
            const Icon = [IconMic, IconReport, IconHistory, IconChart][index];
            return <div key={kpi.label} className={s.metric}>
              <div className={s.metricCaption}><span>{kpi.label}</span><Icon className="h-5 w-5" /></div>
              <div className={s.metricNumber}>{kpi.value}<span>场</span></div>
            </div>;
          })}
        </section>

        {activeSession && <section className={s.resumeSession} aria-label="继续上次面试">
          <span className={s.sessionIcon}><IconMic className="h-6 w-6" /></span>
          <div><span className={s.liveLabel}><i />有一场面试在等你</span><h2>{modeLabel(activeSession)}</h2><p>{fmtTime(activeSession.started_at)} · 已回答 {activeSession.rounds_used} 轮</p></div>
          <Link href={`/interview/${activeSession.session_id}`} className={s.primaryButton}>继续面试<IconArrowRight className="h-4 w-4" /></Link>
        </section>}

        <section className={s.daily} aria-labelledby="daily-title">
          <div className={s.dailyRail}><span>DAILY PRACTICE</span><strong className="font-brand" id="daily-title">每日一题</strong><span>从一个好问题开始</span></div>
          <div className={s.dailyBody}>
            {daily?.available && daily.question ? <>
              <div className={s.dailyMeta}>
                <span className={s.company}><span aria-hidden="true">✦</span>{daily.question.company.name} 原题</span>
                <span className={s.difficulty} aria-label={`难度 ${daily.question.difficulty}，共 5 级`}>难度 <span>{[1,2,3,4,5].map(n => <i key={n} className={n <= daily.question!.difficulty ? s.difficultyActive : ""} />)}</span></span>
                <span className={s.dailyUpdate}>每天更新</span>
              </div>
              <p className={s.dailyQuestion}>{daily.question.text}</p>
              <div className={s.dailyFoot}><span>先在心里组织思路，再去练一场。</span><Link href="/interview/new" className={s.dailyAction}>开始练习<IconArrowRight className="h-4 w-4" /></Link></div>
              {daily.review?.reason && <details className={s.dailyReason}><summary>选题说明</summary><p>{daily.review.reason}</p></details>}
            </> : <div className={s.dailyUnavailable}><p>{dailyLoading ? "正在获取今日题目…" : "今天的题目暂未就绪"}</p><span>也可以从一场面试开始今天的练习。</span><Link href="/interview/new" className={s.dailyAction}>开始面试<IconArrowRight className="h-4 w-4" /></Link></div>}
          </div>
        </section>

        <div className={s.bodyGrid}>
          <div className={s.mainColumn}>
            {growth.length >= 2 && <section className={s.panel}>
              <div className={s.panelHeader}><div><span className={s.sectionKicker}>GROWTH</span><h2>看见每一次进步</h2></div><Link href="/growth" className={s.textLink}>成长档案<IconArrowRight className="h-4 w-4" /></Link></div>
              <div className={s.growthContent}><p>最近 {growth.length} 场 · 综合分，满分 10 分</p><GrowthSparkline points={growth} /><div className={s.growthValues}><span>{growthFirst.toFixed(1)}</span><span>{growthDelta >= 0 ? "↑" : "↓"} {Math.abs(growthDelta).toFixed(1)}</span><span>{growthLast.toFixed(1)}</span></div></div>
            </section>}

            <section className={s.panel} aria-labelledby="recent-title">
              <div className={s.panelHeader}><div><span className={s.sectionKicker}>RECENT SESSIONS</span><h2 id="recent-title">最近面试</h2></div><Link href="/history" className={s.textLink}>全部记录<IconArrowRight className="h-4 w-4" /></Link></div>
              {loadFailed ? <div className={s.empty}><IconHistory className="h-8 w-8" /><p>历史记录加载失败，请刷新重试。</p></div> : recent.length === 0 ? <div className={s.empty}><span className={s.emptyIcon}><IconMic className="h-7 w-7" /></span><h3>第一场练习，从这里开始</h3><p>模拟真实面试，把每一次回答变成经验。</p><Link href="/interview/new" className={s.primaryButton}>开始第一场面试<IconArrowRight className="h-4 w-4" /></Link></div> : <div className={s.sessionList}>{recent.map((item, index) => <div key={item.session_id} className={s.sessionRow}>
                <span className={s.rowNumber}>{String(index + 1).padStart(2,"0")}</span>
                <div className={s.sessionInfo}><div><h3>{modeLabel(item)}</h3>{statusBadge(item.status)}</div><p>{fmtTime(item.started_at)}<span>·</span>已回答 {item.rounds_used} 轮</p></div>
                {item.has_report ? <Link href={`/report/${item.session_id}`} className={s.rowAction}>查看报告<IconArrowRight className="h-4 w-4" /></Link> : item.status === "abandoned" || item.status === "failed" ? <Link href="/interview/new" className={s.rowAction}>再练一场<IconArrowRight className="h-4 w-4" /></Link> : <Link href={`/interview/${item.session_id}`} className={s.rowAction}>继续面试<IconArrowRight className="h-4 w-4" /></Link>}
              </div>)}</div>}
            </section>

            <section className={`${s.panel} ${s.weekPanel}`}>
              <div className={s.panelHeader}><div><span className={s.sectionKicker}>KEEP PRACTICING</span><h2>近 7 天练习</h2></div><span className={s.weekCount}>共 <b>{weekTotal}</b> 场</span></div>
              <div className={s.weekBars}>{bars.map((bar, index) => <div key={index}><span>{bar.count}</span><div className={s.barTrack}><i style={{ height: `${bar.count ? Math.max(12, bar.count / Math.max(1, ...bars.map(b => b.count)) * 100) : 5}%` }} /></div><small>周{bar.label}</small></div>)}</div>
            </section>
          </div>

          <aside className={s.sideColumn} aria-label="练习资料">
            <section className={`${s.panel} ${s.resumePanel}`}>
              <div className={s.panelHeader}><div><span className={s.sectionKicker}>YOUR RESUME</span><h2>当前简历</h2></div><IconUpload className="h-5 w-5" /></div>
              <div className={s.resumeContent}>
                {resume ? <><span className={s.fileIcon}><IconReport className="h-6 w-6" /></span><h3>{resume.filename}</h3><p>{resume.is_sample ? "当前为虚拟示例，上传本人简历获得更真实的追问。" : `更新于 ${fmtDate(resume.created_at)}`}</p><Badge tone={resume.is_sample ? "amber" : resume.profile ? "emerald" : "amber"}>{resume.is_sample ? "虚拟体验简历" : resume.profile ? "已解析" : "待解析"}</Badge></> : <><span className={s.fileIcon}><IconUpload className="h-6 w-6" /></span><h3>准备好你的第一份简历</h3><p>也可先用默认虚拟简历体验面试。</p></>}
                <Link href="/resume/upload" className={s.resumeLink}>{resume && !resume.is_sample ? "管理我的简历" : "上传我的简历"}<IconArrowRight className="h-4 w-4" /></Link>
              </div>
            </section>

            <section className={s.panel}>
              <div className={s.panelHeader}><div><span className={s.sectionKicker}>REFLECTION</span><h2>最近报告</h2></div><Link href="/history" className={s.textLink}>全部<IconArrowRight className="h-4 w-4" /></Link></div>
              {reports.length === 0 ? <div className={s.quietEmpty}><IconReport className="h-6 w-6" /><p>练习之后，回头看见成长。</p><span>完成面试后，报告会保存在这里。</span></div> : reports.map(item => <Link key={item.session_id} href={`/report/${item.session_id}`} className={s.reportRow}><IconReport className="h-5 w-5" /><div><h3>{modeLabel(item)}</h3><p>{fmtTime(item.started_at)}</p></div><IconArrowRight className="h-4 w-4" /></Link>)}
            </section>

            {feishuOn && <section id="feishu-bind" className={s.feishu}><IconChat className="h-5 w-5" /><div><h3>把练习带进飞书</h3><p>{feishuBound ? `已绑定${feishuName ? ` · ${feishuName}` : ""}` : "随时随地，继续你的面试练习。"}</p></div>{!feishuBound && <button type="button" disabled={feishuBusy} onClick={() => void bindFeishu()}>{feishuBusy ? "跳转中…" : "绑定 →"}</button>}</section>}
          </aside>
        </div>
        <footer className={s.pageFoot}><span>深问 DEEPASK</span><span>让每一次练习，都有所收获。</span></footer>
      </div>
    </div>
  );
}
