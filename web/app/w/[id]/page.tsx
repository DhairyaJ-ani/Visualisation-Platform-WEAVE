"use client";

import { Suspense } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { WorkspaceApp } from "@/components/WorkspaceApp";

function WorkspaceRoute() {
  const params = useParams<{ id: string }>();
  const search = useSearchParams();
  const id = Array.isArray(params.id) ? params.id[0] : params.id;
  return <WorkspaceApp id={id} focus={search.get("focus")} group={search.get("group")} />;
}

export default function WorkspacePage() {
  return (
    <Suspense fallback={<div className="grid h-dvh place-items-center bg-ink text-mute">Opening workspace…</div>}>
      <WorkspaceRoute />
    </Suspense>
  );
}
