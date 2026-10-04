import { DeviceSurface } from "@/components/devices/device-surface";
import { KdsScreen } from "@/components/kds/kds-screen";

/** Kitchen Display (KDS-01..06). A registered KDS works with no one signed in. */
export default function KdsPage() {
  return (
    <DeviceSurface kind="kds" deviceOnly>
      <KdsScreen />
    </DeviceSurface>
  );
}
