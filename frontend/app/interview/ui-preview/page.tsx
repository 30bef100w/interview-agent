import { notFound } from "next/navigation";

import InterviewPreview from "./preview";

export default function InterviewPreviewPage() {
  if (process.env.NODE_ENV !== "development") notFound();
  return <InterviewPreview />;
}
