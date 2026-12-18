import { describe, expect, it } from "vitest";

import { loginPathFor, safeReturnPath } from "@/lib/navigation";

describe("loginPathFor", () => {
  it("encodes the current route as the post-login destination", () => {
    expect(loginPathFor("/documents?status=approved")).toBe(
      "/login?next=%2Fdocuments%3Fstatus%3Dapproved",
    );
  });

  it("does not nest a login redirect inside itself", () => {
    expect(loginPathFor("/login?next=%2Fdocuments")).toBe("/login");
    expect(loginPathFor("/login")).toBe("/login");
  });
});

describe("safeReturnPath", () => {
  it("accepts relative application paths with query and hash", () => {
    expect(safeReturnPath("/documents?status=approved#top")).toBe(
      "/documents?status=approved#top",
    );
  });

  it("falls back for missing, external or protocol-relative destinations", () => {
    expect(safeReturnPath(null)).toBe("/dashboard");
    expect(safeReturnPath("https://evil.example/steal")).toBe("/dashboard");
    expect(safeReturnPath("//evil.example/steal")).toBe("/dashboard");
    expect(safeReturnPath("/\\evil.example/steal")).toBe("/dashboard");
  });

  it("does not return to the login page after a successful login", () => {
    expect(safeReturnPath("/login")).toBe("/dashboard");
    expect(safeReturnPath("/login?next=%2Fdocuments")).toBe("/dashboard");
  });
});
