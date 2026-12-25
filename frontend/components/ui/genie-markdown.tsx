"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/utils";

interface GenieMarkdownProps {
  content: string;
  className?: string;
}

export function GenieMarkdown({ content, className }: GenieMarkdownProps) {
  return (
    <div className={cn("text-[14px] leading-6 break-words space-y-2.5", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: ({ children }) => <p className="m-0">{children}</p>,
          strong: ({ children }) => (
            <strong className="font-semibold text-on-surface">{children}</strong>
          ),
          em: ({ children }) => <em className="italic">{children}</em>,
          h1: ({ children }) => (
            <h3 className="font-headline font-semibold text-[18px] leading-6 pt-1">
              {children}
            </h3>
          ),
          h2: ({ children }) => (
            <h4 className="font-headline font-semibold text-[16px] leading-6 pt-1">
              {children}
            </h4>
          ),
          h3: ({ children }) => (
            <h5 className="font-semibold text-[15px] leading-5 pt-0.5">{children}</h5>
          ),
          ul: ({ children }) => (
            <ul className="list-disc pl-5 space-y-1 my-1">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal pl-5 space-y-1 my-1">{children}</ol>
          ),
          li: ({ children }) => <li className="pl-0.5">{children}</li>,
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary font-medium underline underline-offset-2 hover:opacity-85"
            >
              {children}
            </a>
          ),
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-primary pl-3 py-0.5 text-on-surface-variant italic">
              {children}
            </blockquote>
          ),
          code: ({ className: codeClassName, children }) => {
            const isBlock = Boolean(codeClassName?.includes("language-"));
            if (isBlock) {
              return (
                <code className="font-mono text-[12px] leading-5 text-on-surface">
                  {children}
                </code>
              );
            }
            return (
              <code className="font-mono text-[12px] px-1.5 py-0.5 rounded bg-surface-low border border-outline-variant text-on-surface">
                {children}
              </code>
            );
          },
          pre: ({ children }) => (
            <pre className="rounded-xl bg-surface-low border border-outline-variant p-3 overflow-x-auto my-1.5">
              {children}
            </pre>
          ),
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto rounded-xl border border-border-ink bg-surface-lowest">
              <table className="w-full border-collapse text-left text-[13px]">
                {children}
              </table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-surface-low border-b border-border-ink">{children}</thead>
          ),
          th: ({ children }) => (
            <th className="px-3 py-2 font-semibold text-[12px] text-on-surface whitespace-nowrap">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-3 py-2 border-t border-surface-container align-top text-on-surface">
              {children}
            </td>
          ),
          hr: () => <hr className="border-outline-variant my-2" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
