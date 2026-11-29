const EMAIL_RE = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
const BEARER_RE = /\bBearer\s+[A-Za-z0-9._\-~+/]+=*/gi;
const TOKEN_RE = /\b(?:sk|pk|tok|token|api_key|secret)[_-]?[A-Za-z0-9]{10,}\b/gi;
const ORDER_ID_RE = /\b(?:ORD|ORDER|INV)(?:[-_#][A-Z0-9-]{3,}|(?=[A-Z0-9]*\d)[A-Z0-9]{4,})\b/gi;
const WIN_PATH_RE = /[A-Za-z]:\\(?:[^\s\\/:*?"<>|]+\\)*[^\s\\/:*?"<>|]*/g;
const UNIX_PATH_RE = /(?<![:/])\/(?:Users|home|var|tmp|etc|opt|srv|app|mnt)\/[^\s,;"']+/g;
const PHONE_RE = /(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)\d{3,5}[\s-]?\d{3,5}/g;
const LONG_DIGITS_RE = /(?<!WR-)\b(?:\d[ -]*?){8,19}\b/g;

/**
 * Redacts emails, phone numbers, order IDs, long digit/card strings,
 * local file paths, and bearer/API tokens from untrusted text.
 */
export function redactText(input: string): string {
  if (!input) {
    return input;
  }

  return input
    .replace(BEARER_RE, "Bearer [REDACTED_TOKEN]")
    .replace(TOKEN_RE, "[REDACTED_TOKEN]")
    .replace(EMAIL_RE, "[REDACTED_EMAIL]")
    .replace(WIN_PATH_RE, "[REDACTED_PATH]")
    .replace(UNIX_PATH_RE, "[REDACTED_PATH]")
    .replace(ORDER_ID_RE, "[REDACTED_ORDER_ID]")
    .replace(PHONE_RE, "[REDACTED_PHONE]")
    .replace(LONG_DIGITS_RE, "[REDACTED_NUMBER]");
}

/**
 * Truncates long untrusted text safely so oversized payloads cannot break the UI.
 */
export function truncateText(input: string, maxLength = 400): string {
  if (!input || input.length <= maxLength) {
    return input;
  }
  return `${input.slice(0, maxLength)}...`;
}

/**
 * Redacts sensitive values and truncates very long strings for log display.
 */
export function sanitizeLogText(input: string, maxLength = 400): string {
  return truncateText(redactText(input), maxLength);
}
