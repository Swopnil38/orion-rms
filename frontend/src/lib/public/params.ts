/**
 * A signed token in a link can contain ":" (and a mail client may percent-encode it as %3A). The router
 * hands the segment over as written, and the API client encodes the value again, so decode once here
 * or the server would see "%3A" and reject a perfectly good link.
 */
export function decodeToken(segment: string): string {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment; // a stray "%" that is not an escape: use it as is; the server will say it is invalid
  }
}
