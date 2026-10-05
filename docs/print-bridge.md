# ORION print bridge (INT-04)

Network ESC/POS printers cannot be reached from the cloud or from a browser, and many have no
HTTP print API. The bridge is a small program on a mini-PC in the restaurant. It only makes
**outbound HTTPS** calls to ORION, so the restaurant needs no inbound port or VPN.

```
POS / KDS  --POST /print/receipts-->  ORION  (renders ESC/POS bytes, queues a job)
                                        ^
 bridge  --GET /print-bridge/jobs-------+   (polls every ~2 s, leases jobs)
 bridge  --TCP 9100 raw bytes--> printer
 bridge  --POST /print-bridge/jobs/{id}/result--> ORION
```

## Setup

1. In ORION, add a printer under Settings, Printers (API: `POST /api/v1/locations/{id}/print/printers`). Settings, Print queue lists jobs; a manager retries failed ones there.
   Choose its type (`receipt` or `kitchen`), paper width (32, 42 or 48 characters), whether it
   kicks the cash drawer, and for a kitchen printer optionally the KDS station it serves.
2. Copy the **bridge token** (`ob_<prefix>_<secret>`) from the response. It is shown once; only a
   keyed hash is stored. Rotating it (`POST .../printers/{id}/token`) revokes the old one at once.
3. On the mini-PC, one process per printer:

```
ORION_BRIDGE_URL=https://orion.example.com \
ORION_BRIDGE_TOKEN=ob_xxxxxxxx_... \
ORION_PRINTER_HOST=192.168.1.50 \
python -m apps.integrations.printing.bridge
```

Optional: `ORION_PRINTER_PORT` (default 9100), `ORION_POLL_SECONDS` (default 2). The client
uses only the Python standard library (`backend/apps/integrations/printing/bridge.py`).

## Printing straight from the tablet (browser drivers)

Epson (ePOS-Print) and Star (WebPRNT) printers have their own HTTP print API, so the POS or KDS
tablet can print without waiting for the bridge. In Settings, Printers choose **How it prints**:
*Epson ePOS from the tablet* or *Star WebPRNT from the tablet*, and enter the printer's LAN
address (`192.168.1.50`, optionally with `:port`). Tick *https* only if the printer has a
certificate your tablets trust. The default stays *Print bridge only*.

```
POS --POST /print/receipts--> ORION (renders ESC/POS, queues job, answers with the job + driver)
POS --POST /print/jobs/{id}/browser-claim--> ORION (lease 60 s, returns the bytes + printer address)
POS --HTTP/XML--> printer on the LAN
POS --POST /print/jobs/{id}/browser-result {ok}--> ORION
```

- **Fallback to the bridge.** If the browser cannot deliver the job it reports `ok: false`; the job
  goes back to `queued` immediately (no backoff) and the bridge, if one is running for that
  printer, prints it. The tablet shows "queued for the print bridge". Typical causes: ORION is on
  https and the printer is plain http (browsers block this as mixed content; the driver does not
  even try), the printer does not send CORS headers, the tablet is on another network, or the
  printer reported an error (cover open, paper out).
- **No double printing.** Jobs for a browser-driven printer are not offered to the bridge for the
  first 20 seconds, so the tablet that queued the job claims it first. While it holds the lease
  (60 s) the bridge also skips it. If the tablet dies before reporting, the lease expires and the
  bridge prints it: at least once, as above. A lost *success* report after the paper came out can
  print a second copy for the same reason.
- **Permissions.** Claiming and reporting need `print.use` at the job's location; another
  location's job is a 404. A printer set to `bridge` refuses a browser claim (422).
- **Tests.** `frontend/src/lib/print` has a `FakePrintDriver` and injectable `fetch`; no test opens
  a connection.

### Verifying a browser driver

The Epson `<command>` hex envelope and the Star WebPRNT request/response are written from the
vendors' documentation and are covered by unit tests, but have **not been run against real
hardware**. Before enabling a browser driver at a location, print a test page from Settings,
Printers on the real printer and check the paper. If a vendor's wire format differs, only
`lib/print/epson.ts` (`buildEposXml`, `eposUrl`, `parseEposResponse`) or `lib/print/star.ts`
(`buildWebPrntXml`, `webPrntUrl`, `parseWebPrntResponse`) needs changing. Until it is verified, the
fallback keeps printing through the bridge, as long as one is running.

## Protocol

Every bridge request carries `Authorization: Bearer <token>`. The token identifies exactly one
printer; a missing, malformed, unknown, rotated or switched-off token gets
`401 {"error": {"code": "invalid_signature"}}`, the same answer in every case. A bridge can only
see and report the jobs of its own printer (another printer's job id is `404`).

### Poll: `GET /api/v1/print-bridge/jobs?limit=5`

Leases up to `limit` (1 to 20) waiting jobs, oldest first, for 60 seconds, and counts one attempt
for each. Also records the printer as "seen". Response:

```json
{ "jobs": [ { "id": "uuid", "kind": "receipt", "escpos_b64": "G0AbdAA...", "attempt": 1 } ] }
```

`escpos_b64` is the exact byte stream for the printer (initialise, code page 437 text, optional
drawer kick, cut). The bridge sends it unchanged to the printer's raw port.

### Report: `POST /api/v1/print-bridge/jobs/{id}/result`

```json
{ "ok": true }
{ "ok": false, "error": "connection refused" }
```

Response `{"status": "done" | "queued" | "dead" | "claimed"}`. Reporting is safe to repeat: a
job that is already `done` stays done, and a late success after the lease expired still counts.

## Delivery guarantees

- **At least once.** A job whose lease runs out without a report (bridge crashed, mini-PC
  rebooted) is offered again. If the crash came after the paper printed, a receipt can print
  twice. A printer error cannot be told apart from a lost reply, so this is the safe side.
- **Retries.** A reported failure waits 10 s, 30 s, 2 min and 10 min before attempts 2 to 5.
  After 5 attempts the job is `dead` and shows in the printer queue for a manager to retry
  (`POST .../print/jobs/{id}/retry`, permission `print.manage`).
- **No replays from the POS.** `POST .../print/receipts` and `.../chits` require an
  `Idempotency-Key`; the same key never queues a second job. A deliberate reprint uses a new key.
- **Order.** Jobs for one printer print oldest first.

## Safety of the byte stream

Item names, notes, guest names and allergy text are untrusted. The server removes every control
character and forces text into CP437 before it is placed in a job, so customer text cannot embed
ESC/POS commands (drawer kick, cut, printer configuration).

## Testing

`apps/integrations/printing/transport.py` has `FakeTransport`; tests drive the bridge client
against the real API through the Django test client and never open a socket.
