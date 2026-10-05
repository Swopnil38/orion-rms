import { DeviceSurface } from "@/components/devices/device-surface";
import { CounterCallScreen } from "@/components/kds/counter-call-screen";

/** Expo "call the number" screen for counter orders (J-02). A registered KDS works with no one signed in. */
export default function CounterCallPage() {
  return (
    <DeviceSurface kind="kds" deviceOnly>
      <CounterCallScreen />
    </DeviceSurface>
  );
}
