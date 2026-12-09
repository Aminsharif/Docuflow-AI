import { FileCheck2 } from "lucide-react";

import { cn } from "@/lib/utils";

export function Brand({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/10 ring-1 ring-white/20">
        <FileCheck2 aria-hidden="true" className="h-5 w-5" />
      </span>
      <span className="text-base font-semibold tracking-tight">
        DocuFlow AI
      </span>
    </div>
  );
}

export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-primary-foreground",
        className,
      )}
    >
      <FileCheck2 aria-hidden="true" className="h-5 w-5" />
    </span>
  );
}
