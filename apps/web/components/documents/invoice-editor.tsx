"use client";

import { Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, getErrorMessage } from "@/lib/api/client";
import type { Invoice, InvoiceUpdateInput } from "@/lib/api/types";

interface LineRow {
  key: string;
  description: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
  line_total: string;
}

interface InvoiceEditorProps {
  invoice: Invoice;
  canEdit: boolean;
  onSave: (input: InvoiceUpdateInput) => Promise<void>;
  onReload: () => void;
}

function text(value: string | number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function nullable(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

function rowsFromInvoice(invoice: Invoice): LineRow[] {
  return invoice.line_items.map((item) => ({
    key: globalThis.crypto.randomUUID(),
    description: text(item.description),
    quantity: text(item.quantity),
    unit_price: text(item.unit_price),
    tax_rate: text(item.tax_rate),
    line_total: text(item.line_total),
  }));
}

function newRow(): LineRow {
  return {
    key: globalThis.crypto.randomUUID(),
    description: "",
    quantity: "",
    unit_price: "",
    tax_rate: "",
    line_total: "",
  };
}

export function InvoiceEditor({
  invoice,
  canEdit,
  onSave,
  onReload,
}: InvoiceEditorProps) {
  const [values, setValues] = useState(() => ({
    document_type: invoice.document_type,
    vendor_name: text(invoice.vendor_name),
    vendor_address: text(invoice.vendor_address),
    vendor_tax_id: text(invoice.vendor_tax_id),
    invoice_number: text(invoice.invoice_number),
    invoice_date: text(invoice.invoice_date),
    due_date: text(invoice.due_date),
    purchase_order_number: text(invoice.purchase_order_number),
    currency: text(invoice.currency),
    subtotal: text(invoice.subtotal),
    discount_total: text(invoice.discount_total),
    tax_total: text(invoice.tax_total),
    total: text(invoice.total),
    payment_terms: text(invoice.payment_terms),
  }));
  const [rows, setRows] = useState<LineRow[]>(() => rowsFromInvoice(invoice));
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);

  const disabled = !canEdit || saving;
  const totalLabel = useMemo(() => {
    if (!values.total.trim()) {
      return "Total not extracted";
    }
    return `${values.currency || invoice.currency || ""} ${values.total}`.trim();
  }, [invoice.currency, values.currency, values.total]);

  function update(field: keyof typeof values, value: string) {
    setValues((current) => ({ ...current, [field]: value }));
  }

  function updateRow(key: string, field: keyof Omit<LineRow, "key">, value: string) {
    setRows((current) =>
      current.map((row) => (row.key === key ? { ...row, [field]: value } : row)),
    );
  }

  function reset() {
    setValues({
      document_type: invoice.document_type,
      vendor_name: text(invoice.vendor_name),
      vendor_address: text(invoice.vendor_address),
      vendor_tax_id: text(invoice.vendor_tax_id),
      invoice_number: text(invoice.invoice_number),
      invoice_date: text(invoice.invoice_date),
      due_date: text(invoice.due_date),
      purchase_order_number: text(invoice.purchase_order_number),
      currency: text(invoice.currency),
      subtotal: text(invoice.subtotal),
      discount_total: text(invoice.discount_total),
      tax_total: text(invoice.tax_total),
      total: text(invoice.total),
      payment_terms: text(invoice.payment_terms),
    });
    setRows(rowsFromInvoice(invoice));
    setReason("");
    setError(null);
    setConflict(false);
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) {
      return;
    }
    setSaving(true);
    setError(null);
    setConflict(false);
    try {
      await onSave({
        version: invoice.version,
        reason: nullable(reason),
        document_type: values.document_type as InvoiceUpdateInput["document_type"],
        vendor_name: nullable(values.vendor_name),
        vendor_address: nullable(values.vendor_address),
        vendor_tax_id: nullable(values.vendor_tax_id),
        invoice_number: nullable(values.invoice_number),
        invoice_date: nullable(values.invoice_date),
        due_date: nullable(values.due_date),
        purchase_order_number: nullable(values.purchase_order_number),
        currency: nullable(values.currency),
        subtotal: nullable(values.subtotal),
        discount_total: nullable(values.discount_total),
        tax_total: nullable(values.tax_total),
        total: nullable(values.total),
        payment_terms: nullable(values.payment_terms),
        line_items: rows.map((row) => ({
          description: nullable(row.description),
          quantity: nullable(row.quantity),
          unit_price: nullable(row.unit_price),
          tax_rate: nullable(row.tax_rate),
          line_total: nullable(row.line_total),
        })),
      });
    } catch (caught) {
      if (
        caught instanceof ApiError &&
        caught.status === 409 &&
        caught.code === "version_conflict"
      ) {
        setConflict(true);
      } else {
        setError(getErrorMessage(caught));
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} className="space-y-4">
      {conflict ? (
        <Alert variant="destructive">
          <AlertTitle>This invoice changed</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            Someone else saved a newer version. Reload before saving again to
            avoid overwriting their changes.
            <Button type="button" size="sm" variant="outline" onClick={onReload}>
              Reload invoice
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      {!canEdit ? (
        <p className="rounded-lg border bg-muted/40 p-3 text-sm text-muted-foreground">
          This invoice is read-only. Edits are available to reviewers while the
          document is in review.
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="vendor_name">Vendor</Label>
          <Input
            id="vendor_name"
            value={values.vendor_name}
            onChange={(event) => update("vendor_name", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="invoice_number">Invoice number</Label>
          <Input
            id="invoice_number"
            value={values.invoice_number}
            onChange={(event) => update("invoice_number", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="document_type">Document type</Label>
          <Select
            id="document_type"
            value={values.document_type}
            onChange={(event) => update("document_type", event.target.value)}
            disabled={disabled}
          >
            <option value="invoice">Invoice</option>
            <option value="credit_note">Credit note</option>
            <option value="unknown">Unknown</option>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="invoice_date">Invoice date</Label>
          <Input
            id="invoice_date"
            type="date"
            value={values.invoice_date}
            onChange={(event) => update("invoice_date", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="due_date">Due date</Label>
          <Input
            id="due_date"
            type="date"
            value={values.due_date}
            onChange={(event) => update("due_date", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="currency">Currency</Label>
          <Input
            id="currency"
            value={values.currency}
            maxLength={3}
            onChange={(event) => update("currency", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="purchase_order_number">Purchase order</Label>
          <Input
            id="purchase_order_number"
            value={values.purchase_order_number}
            onChange={(event) =>
              update("purchase_order_number", event.target.value)
            }
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="subtotal">Subtotal</Label>
          <Input
            id="subtotal"
            inputMode="decimal"
            value={values.subtotal}
            onChange={(event) => update("subtotal", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="discount_total">Discount</Label>
          <Input
            id="discount_total"
            inputMode="decimal"
            value={values.discount_total}
            onChange={(event) => update("discount_total", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="tax_total">Tax</Label>
          <Input
            id="tax_total"
            inputMode="decimal"
            value={values.tax_total}
            onChange={(event) => update("tax_total", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="total">Total</Label>
          <Input
            id="total"
            inputMode="decimal"
            value={values.total}
            onChange={(event) => update("total", event.target.value)}
            disabled={disabled}
            aria-describedby="total-summary"
          />
          <p id="total-summary" className="text-xs text-muted-foreground">
            {totalLabel}
          </p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="payment_terms">Payment terms</Label>
          <Input
            id="payment_terms"
            value={values.payment_terms}
            onChange={(event) => update("payment_terms", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="vendor_address">Vendor address</Label>
          <Input
            id="vendor_address"
            value={values.vendor_address}
            onChange={(event) => update("vendor_address", event.target.value)}
            disabled={disabled}
          />
        </div>
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="vendor_tax_id">Vendor tax ID</Label>
          <Input
            id="vendor_tax_id"
            value={values.vendor_tax_id}
            onChange={(event) => update("vendor_tax_id", event.target.value)}
            disabled={disabled}
          />
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-semibold">Line items</h3>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setRows((current) => [...current, newRow()])}
            disabled={disabled}
          >
            <Plus aria-hidden="true" /> Add line
          </Button>
        </div>

        {rows.length === 0 ? (
          <p className="rounded-lg border bg-muted/40 p-3 text-sm text-muted-foreground">
            No line items were extracted.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[720px] border-collapse text-sm">
              <caption className="sr-only">Invoice line items</caption>
              <thead className="bg-muted/60 text-left">
                <tr>
                  <th scope="col" className="p-2 font-medium">Description</th>
                  <th scope="col" className="w-24 p-2 font-medium">Qty</th>
                  <th scope="col" className="w-28 p-2 font-medium">Unit price</th>
                  <th scope="col" className="w-24 p-2 font-medium">Tax %</th>
                  <th scope="col" className="w-28 p-2 font-medium">Line total</th>
                  <th scope="col" className="w-12 p-2">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row, index) => (
                  <tr key={row.key} className="border-t">
                    <td className="p-2">
                      <Input
                        aria-label={`Line ${index + 1} description`}
                        value={row.description}
                        onChange={(event) =>
                          updateRow(row.key, "description", event.target.value)
                        }
                        disabled={disabled}
                      />
                    </td>
                    <td className="p-2">
                      <Input
                        aria-label={`Line ${index + 1} quantity`}
                        inputMode="decimal"
                        value={row.quantity}
                        onChange={(event) =>
                          updateRow(row.key, "quantity", event.target.value)
                        }
                        disabled={disabled}
                      />
                    </td>
                    <td className="p-2">
                      <Input
                        aria-label={`Line ${index + 1} unit price`}
                        inputMode="decimal"
                        value={row.unit_price}
                        onChange={(event) =>
                          updateRow(row.key, "unit_price", event.target.value)
                        }
                        disabled={disabled}
                      />
                    </td>
                    <td className="p-2">
                      <Input
                        aria-label={`Line ${index + 1} tax rate`}
                        inputMode="decimal"
                        value={row.tax_rate}
                        onChange={(event) =>
                          updateRow(row.key, "tax_rate", event.target.value)
                        }
                        disabled={disabled}
                      />
                    </td>
                    <td className="p-2">
                      <Input
                        aria-label={`Line ${index + 1} line total`}
                        inputMode="decimal"
                        value={row.line_total}
                        onChange={(event) =>
                          updateRow(row.key, "line_total", event.target.value)
                        }
                        disabled={disabled}
                      />
                    </td>
                    <td className="p-2 text-right">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        aria-label={`Remove line ${index + 1}`}
                        onClick={() =>
                          setRows((current) =>
                            current.filter((item) => item.key !== row.key),
                          )
                        }
                        disabled={disabled}
                      >
                        <Trash2 aria-hidden="true" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="edit_reason">Reason for change (optional)</Label>
        <Textarea
          id="edit_reason"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          disabled={disabled}
          maxLength={500}
          placeholder="Why are you correcting these values?"
        />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={disabled}>
          <Save aria-hidden="true" />
          {saving ? "Saving…" : "Save changes"}
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={reset}
          disabled={disabled}
        >
          <RotateCcw aria-hidden="true" /> Reset
        </Button>
        <span className="text-xs text-muted-foreground">
          Invoice version {invoice.version}. Saving re-runs validation.
        </span>
      </div>
    </form>
  );
}
