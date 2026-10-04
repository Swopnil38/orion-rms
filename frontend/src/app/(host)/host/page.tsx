import { DeviceSurface } from "@/components/devices/device-surface";
import { HostStand } from "@/components/host/host-stand";

export default function HostPage() {
  return (
    <DeviceSurface kind="host">
      <HostStand />
    </DeviceSurface>
  );
}
