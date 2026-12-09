import { memo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Components } from "react-markdown";

type Props = {
  content: string;
  className?: string;
  /** inherit：不设字号，交给父容器；默认 sm = 14px */
  size?: "sm" | "inherit";
};

const components: Components = {
  a: ({ ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" />,
  pre: ({ children }) => (
    <pre className="my-2 overflow-x-auto rounded-lg bg-zinc-900/90 px-3 py-2 text-[13px] leading-relaxed text-zinc-100 dark:bg-zinc-950">
      {children}
    </pre>
  ),
  code: ({ className, children, ...props }) => {
    const inline = !className;
    if (inline) {
      return (
        <code
          className="rounded bg-zinc-100 px-1 py-0.5 font-mono text-[0.9em] text-zinc-800 dark:bg-zinc-800 dark:text-zinc-100"
          {...props}
        >
          {children}
        </code>
      );
    }
    return (
      <code className={`font-mono text-[13px] ${className ?? ""}`} {...props}>
        {children}
      </code>
    );
  },
};

/** 快照可能重新发送相同题面；内容没变时不重新解析 Markdown。 */
const MarkdownRenderer = memo(function MarkdownRenderer({ content, className, size = "sm" }: Props) {
  return (
    <div className={`markdown-body leading-relaxed ${size === "inherit" ? "" : "text-sm"} ${className ?? ""}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {content}
      </ReactMarkdown>
    </div>
  );
});

export default MarkdownRenderer;
