import {
  PrintDeliveryError,
  type PrintDriver,
  type PrintDriverId,
  type PrintFailureReason,
  type PrinterTarget,
  type PrintOptions,
  type PrintPayload,
} from "./types";

/** A printer that never touches the network: records what it was asked to print (tests, demos). */
export class FakePrintDriver implements PrintDriver {
  readonly printed: { target: PrinterTarget; bytes: Uint8Array }[] = [];
  private failure: PrintFailureReason | null = null;

  constructor(readonly id: PrintDriverId = "epson_epos") {}

  /** Make every following print fail with this reason; `null` makes it succeed again. */
  failWith(reason: PrintFailureReason | null): void {
    this.failure = reason;
  }

  async print(target: PrinterTarget, payload: PrintPayload, _options?: PrintOptions): Promise<void> {
    if (this.failure) throw new PrintDeliveryError(this.failure, `fake printer: ${this.failure}`);
    this.printed.push({ target, bytes: payload.bytes });
  }
}
