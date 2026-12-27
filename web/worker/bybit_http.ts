export type BybitHttpDiagnostics = {
  status: number;
  body?: string;
  cfRay?: string | null;
  server?: string | null;
  contentType?: string | null;
  observedEgressIp?: string | null;
};

function clean(value: string, limit: number): string {
  return value
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, limit);
}

export function formatBybitHttpFailure(input: BybitHttpDiagnostics): string {
  const body = clean(input.body ?? "", 220);
  const geoBlocked =
    input.status === 403 &&
    /cloudfront distribution is configured to block access from your country/i.test(body);

  const details = [
    body ? "body=" + body : "",
    input.cfRay ? "cf-ray=" + clean(input.cfRay, 100) : "",
    input.server ? "server=" + clean(input.server, 80) : "",
    input.contentType ? "content-type=" + clean(input.contentType, 100) : "",
    geoBlocked && input.observedEgressIp
      ? "observed_egress_ip=" + clean(input.observedEgressIp, 64)
      : ""
  ].filter(Boolean).join("; ");

  if (geoBlocked) {
    return "bybit_geo_blocked: CloudFront geographic restriction (HTTP 403)" +
      (details ? "; " + details : "");
  }
  return "bybit_http_" + input.status + (details ? ": " + details : "");
}

export function isBybitGeoBlockedError(message: string): boolean {
  return message.startsWith("bybit_geo_blocked:");
}

export function formatBybitApiFailure(code: unknown, retMsg: unknown, retExtInfo?: unknown): string {
  const numericCode = typeof code === "number" || (typeof code === "string" && /^-?\\d+$/.test(code))
    ? String(code)
    : "unknown";
  const message = typeof retMsg === "string" ? clean(retMsg, 220) : "";
  let extended = "";
  if (retExtInfo !== undefined && retExtInfo !== null) {
    try {
      const serialized = typeof retExtInfo === "string" ? retExtInfo : JSON.stringify(retExtInfo);
      extended = clean(serialized ?? "", 180);
    } catch {
      extended = "";
    }
  }
  return "bybit_api_" + numericCode +
    (message ? ": " + message : "") +
    (extended && extended !== "{}" ? " (retExtInfo=" + extended + ")" : "");
}
