import type {
  Document,
  Invoice,
  ValidationReport,
} from "@/lib/api/types";

export const DOCUMENT: Document = {
  id: "11111111-1111-1111-1111-111111111111",
  organization_id: "22222222-2222-2222-2222-222222222222",
  filename: "invoice.pdf",
  mime_type: "application/pdf",
  size_bytes: 2048,
  checksum: "abc",
  page_count: 1,
  status: "review_required",
  version: 3,
  created_at: "2026-12-10T10:00:00Z",
};

export const INVOICE: Invoice = {
  id: "33333333-3333-3333-3333-333333333333",
  organization_id: DOCUMENT.organization_id,
  document_id: DOCUMENT.id,
  document_type: "invoice",
  vendor_name: "Demo Supplies Ltd",
  vendor_address: "1 Example Street",
  vendor_tax_id: "GB123",
  invoice_number: "DEMO-2026-001",
  invoice_date: "2026-12-01",
  due_date: "2026-12-31",
  purchase_order_number: "PO-7",
  currency: "USD",
  subtotal: "100.00",
  discount_total: null,
  tax_total: "5.00",
  total: "105.00",
  payment_terms: "Net 30",
  version: 1,
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:00Z",
  line_items: [
    {
      position: 1,
      description: "Demo widget",
      quantity: "2.00",
      unit_price: "50.00",
      tax_rate: "5.00",
      line_total: "100.00",
    },
  ],
};

export const VALIDATION: ValidationReport = {
  document_id: DOCUMENT.id,
  invoice_id: INVOICE.id,
  invoice_version: 1,
  findings: [
    {
      rule_code: "totals.arithmetic_mismatch",
      severity: "error",
      message: "Subtotal minus discount plus tax does not match the invoice total.",
      field_path: "total",
      expected: "105.00",
      actual: "106.00",
      rule_version: "1.0",
      details: {},
    },
  ],
  error_count: 1,
  warning_count: 0,
  info_count: 0,
  has_errors: true,
};
