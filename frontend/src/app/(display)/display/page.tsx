import { CustomerDisplay } from "@/components/display/customer-display";
import { DeviceSurface } from "@/components/devices/device-surface";

/** Customer-facing display (POS-11). A paired display device works with no one signed in. */
export default function DisplayPage() {
  return (
    <DeviceSurface kind="display">
      <CustomerDisplay />
    </DeviceSurface>
  );
}
