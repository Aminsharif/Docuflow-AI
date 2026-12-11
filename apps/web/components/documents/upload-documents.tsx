"use client";

import {
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  Upload,
  X,
} from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { documentsApi, getErrorMessage } from "@/lib/api/client";
import { cn } from "@/lib/utils";

const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";
const ALLOWED_EXTENSIONS = new Set(["pdf", "jpg", "jpeg", "png"]);

type ItemStatus = "pending" | "uploading" | "done" | "error";

interface QueueItem {
  id: string;
  file: File;
  status: ItemStatus;
  error?: string;
}

function makeId(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
}

function validateFile(file: File): string | null {
  const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (!ALLOWED_EXTENSIONS.has(extension)) {
    return "Only PDF, JPG, JPEG or PNG files are supported.";
  }
  if (file.size === 0) {
    return "The file is empty.";
  }
  if (file.size > MAX_BYTES) {
    return "The file is larger than 10 MB.";
  }
  return null;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

interface UploadDocumentsProps {
  organizationId: string;
  onUploaded?: () => void;
  disabled?: boolean;
}

export function UploadDocuments({
  organizationId,
  onUploaded,
  disabled = false,
}: UploadDocumentsProps) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [items, setItems] = useState<QueueItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [generalError, setGeneralError] = useState<string | null>(null);

  const pendingCount = items.filter(
    (item) => item.status === "pending" || item.status === "error",
  ).length;
  const doneCount = items.filter((item) => item.status === "done").length;

  function addFiles(fileList: FileList | File[]) {
    setGeneralError(null);
    const next = Array.from(fileList).map((file): QueueItem => {
      const error = validateFile(file);
      return {
        id: makeId(),
        file,
        status: error ? "error" : "pending",
        error: error ?? undefined,
      };
    });
    if (next.length > 0) {
      setItems((previous) => [...previous, ...next]);
    }
  }

  function handleInputChange(event: React.ChangeEvent<HTMLInputElement>) {
    if (event.target.files && event.target.files.length > 0) {
      addFiles(event.target.files);
    }
    event.target.value = "";
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled || busy) {
      return;
    }
    if (event.dataTransfer.files.length > 0) {
      addFiles(event.dataTransfer.files);
    }
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!disabled && !busy) {
      setDragging(true);
    }
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) {
      return;
    }
    setDragging(false);
  }

  async function uploadPending() {
    const queue = items.filter(
      (item) => item.status === "pending" || item.status === "error",
    );
    if (queue.length === 0 || !organizationId) {
      return;
    }

    setBusy(true);
    setGeneralError(null);
    let uploaded = 0;

    for (const item of queue) {
      setItems((previous) =>
        previous.map((entry) =>
          entry.id === item.id
            ? { ...entry, status: "uploading", error: undefined }
            : entry,
        ),
      );
      try {
        await documentsApi.upload(organizationId, item.file, {
          idempotencyKey: item.id,
        });
        uploaded += 1;
        setItems((previous) =>
          previous.map((entry) =>
            entry.id === item.id ? { ...entry, status: "done" } : entry,
          ),
        );
        onUploaded?.();
      } catch (caught) {
        setItems((previous) =>
          previous.map((entry) =>
            entry.id === item.id
              ? {
                  ...entry,
                  status: "error",
                  error: getErrorMessage(caught),
                }
              : entry,
          ),
        );
      }
    }

    setBusy(false);
    if (uploaded === queue.length) {
      setGeneralError(null);
    }
  }

  function removeItem(id: string) {
    setItems((previous) => previous.filter((item) => item.id !== id));
  }

  function clearCompleted() {
    setItems((previous) =>
      previous.filter((item) => item.status !== "done"),
    );
  }

  return (
    <section className="space-y-4" aria-labelledby={`${inputId}-heading`}>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 id={`${inputId}-heading`} className="text-lg font-semibold">
            Upload invoices
          </h2>
          <p className="text-sm text-muted-foreground">
            PDF, JPG or PNG up to 10 MB. Files are stored privately and queued
            for extraction.
          </p>
        </div>
        {doneCount > 0 ? (
          <Button type="button" variant="ghost" size="sm" onClick={clearCompleted}>
            Clear completed
          </Button>
        ) : null}
      </div>

      <div
        onDrop={handleDrop}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        className={cn(
          "flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed bg-muted/30 p-6 text-center transition-colors",
          dragging && "border-primary bg-primary/5",
          (disabled || busy) && "opacity-60",
        )}
      >
        <Upload aria-hidden="true" className="h-6 w-6 text-muted-foreground" />
        <div className="space-y-1">
          <p className="text-sm font-medium">Drop files here or choose them</p>
          <p className="text-xs text-muted-foreground">
            Multiple files are uploaded one at a time.
          </p>
        </div>
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          accept={ACCEPT}
          multiple
          aria-label="Invoice files"
          className="sr-only"
          onChange={handleInputChange}
          disabled={disabled || busy}
        />
        <div className="flex flex-wrap items-center justify-center gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => inputRef.current?.click()}
            disabled={disabled || busy}
          >
            Choose files
          </Button>
          <Button
            type="button"
            onClick={() => void uploadPending()}
            disabled={disabled || busy || pendingCount === 0}
          >
            {busy ? "Uploading…" : `Upload ${pendingCount || ""}`.trim()}
          </Button>
        </div>
      </div>

      {generalError ? (
        <p className="text-sm text-destructive" role="alert">
          {generalError}
        </p>
      ) : null}

      <div aria-live="polite" className="space-y-2">
        {items.map((item) => (
          <div
            key={item.id}
            className="flex flex-wrap items-center gap-3 rounded-lg border bg-card px-3 py-2 text-sm"
          >
            <span className="min-w-0 flex-1 truncate font-medium">
              {item.file.name}
            </span>
            <span className="text-xs text-muted-foreground">
              {formatBytes(item.file.size)}
            </span>
            {item.status === "pending" ? (
              <span className="text-xs text-muted-foreground">Ready</span>
            ) : null}
            {item.status === "uploading" ? (
              <span className="flex items-center gap-2 text-xs text-muted-foreground">
                <RefreshCw aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
                Uploading…
              </span>
            ) : null}
            {item.status === "done" ? (
              <span className="flex items-center gap-1 text-xs text-emerald-700">
                <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5" />
                Uploaded
              </span>
            ) : null}
            {item.status === "error" ? (
              <span className="flex items-center gap-1 text-xs text-destructive">
                <AlertCircle aria-hidden="true" className="h-3.5 w-3.5" />
                {item.error ?? "Upload failed."}
              </span>
            ) : null}
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={`Remove ${item.file.name}`}
              onClick={() => removeItem(item.id)}
              disabled={busy && item.status === "uploading"}
            >
              <X aria-hidden="true" />
            </Button>
          </div>
        ))}
      </div>
    </section>
  );
}
