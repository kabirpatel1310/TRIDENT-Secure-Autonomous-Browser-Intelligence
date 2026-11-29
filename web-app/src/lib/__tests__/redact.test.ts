import assert from "node:assert/strict";
import test from "node:test";
import { redactText, sanitizeLogText, truncateText } from "../redact.ts";

test("redactText hides emails, phones, order IDs, paths, tokens, and long numbers", () => {
  const raw =
    "User john.doe@example.com called +91-9876543210 about ORD-99481201 " +
    "with file C:\\Users\\Alice\\Desktop\\invoice.pdf and /home/alice/secret.txt " +
    "using Bearer eyJhbGciOiJIUzI1NiJ9.abc.def and card 4111 2222 3333 4444.";

  const redacted = redactText(raw);

  assert.equal(redacted.includes("john.doe@example.com"), false);
  assert.equal(redacted.includes("9876543210"), false);
  assert.equal(redacted.includes("ORD-99481201"), false);
  assert.equal(redacted.includes("C:\\Users\\Alice"), false);
  assert.equal(redacted.includes("/home/alice/secret.txt"), false);
  assert.equal(redacted.includes("eyJhbGciOiJIUzI1NiJ9"), false);
  assert.equal(redacted.includes("4111 2222 3333 4444"), false);

  assert.match(redacted, /\[REDACTED_EMAIL\]/);
  assert.match(redacted, /\[REDACTED_ORDER_ID\]/);
  assert.match(redacted, /\[REDACTED_PATH\]/);
  assert.match(redacted, /\[REDACTED_TOKEN\]/);

  const normalProse = redactText("Attempted to upload the invoice for this order.");
  assert.equal(normalProse, "Attempted to upload the invoice for this order.");

  const claimRef = redactText("Claim submitted with reference WR-2026-10482.");
  assert.equal(claimRef, "Claim submitted with reference WR-2026-10482.");
});

test("truncateText and sanitizeLogText cap oversized strings", () => {
  const longText = "a".repeat(500);
  const truncated = truncateText(longText, 100);
  assert.equal(truncated.length, 103);
  assert.ok(truncated.endsWith("..."));

  const sanitized = sanitizeLogText(`email test@example.com ${longText}`, 60);
  assert.equal(sanitized.includes("test@example.com"), false);
  assert.ok(sanitized.length <= 63);
});
