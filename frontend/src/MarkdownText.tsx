import Markdown, { type Components } from "react-markdown";

const inlineElements = ["strong", "em", "code", "a", "img", "br"];

// Keep external references readable without creating interactive links or loading images.
const components: Components = {
  a: ({ children }) => <>{children}</>,
  img: ({ alt }) => alt,
};

export function MarkdownText({
  children,
  className,
  inline = false,
}: {
  children: string;
  className?: string;
  inline?: boolean;
}) {
  if (inline) {
    return (
      <span className={["markdown-inline", className].filter(Boolean).join(" ")}>
        <Markdown components={components} allowedElements={inlineElements} unwrapDisallowed>
          {children}
        </Markdown>
      </span>
    );
  }

  return (
    <div className={["markdown-content", className].filter(Boolean).join(" ")}>
      <Markdown components={components}>{children}</Markdown>
    </div>
  );
}
