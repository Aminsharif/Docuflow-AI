import Link from "next/link";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export default function HelpPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <p className="text-sm font-medium text-muted-foreground">Help</p>
        <h1 className="text-3xl font-semibold tracking-tight">
          Working with DocuFlow AI
        </h1>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Invoice workflow</CardTitle>
          <CardDescription>
            Upload, review and approve supplier invoices.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm text-muted-foreground">
          <p>
            1. Open <Link href="/documents" className="text-primary underline-offset-4 hover:underline">Documents</Link>{" "}
            and upload a PDF, JPG or PNG up to 10 MB.
          </p>
          <p>
            2. Wait for extraction and validation, then open the document to
            correct fields and line items.
          </p>
          <p>
            3. Reviewers submit the invoice for approval. Approvers decide from
            the document or the approvals queue.
          </p>
          <p>
            4. Approved invoices are delivered to n8n when an integration is
            configured. Execution history shows retries and failures.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Account and demo</CardTitle>
          <CardDescription>Access, recovery and sandbox limits.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm text-muted-foreground">
          <p>
            Use <Link href="/forgot-password" className="text-primary underline-offset-4 hover:underline">forgot password</Link>{" "}
            to receive a single-use reset link.
          </p>
          <p>
            The <Link href="/demo" className="text-primary underline-offset-4 hover:underline">sandbox demo</Link>{" "}
            uses fictional invoices and cannot send real email, payments or
            webhooks.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
