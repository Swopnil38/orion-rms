import { DeviceSurface } from "@/components/devices/device-surface";
import { PosApp } from "@/components/pos/pos-app";

export default function PosPage() {
  return (
    <DeviceSurface kind="pos">
      <PosApp />
    </DeviceSurface>
  );
}
