"use client";

import { DeviceTabletIcon, LockSimpleIcon, SignOutIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState, type FormEvent, type ReactNode } from "react";

import { FormError } from "@/components/auth/form-error";
import { DisplayShell } from "@/components/shell/display-shell";
import { TouchShell } from "@/components/shell/touch-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PinPad } from "@/components/ui/pin-pad";
import { Spinner } from "@/components/ui/spinner";
import { ApiError } from "@/lib/api/client";
import {
  useCurrentDevice,
  useLogout,
  usePinLogin,
  useRegisterDevice,
  useSession,
  type DeviceKind,
} from "@/lib/api/hooks";
import { SurfaceProvider } from "@/lib/surface";
import { ForceTheme } from "@/lib/theme";

const KIND_KEYS = { pos: "kindPos", kds: "kindKds", host: "kindHost", display: "kindDisplay" } as const;

/** What a registered KDS can do with no one signed in (mirrors accounts.access on the server,
 * which is what actually enforces it). */
const KDS_DEVICE_PERMISSIONS = [
  "kitchen.view",
  "kitchen.bump",
  "menu.view",
  "menu.eighty_six",
  "inventory.prep",
  "print.use",
];

/** A customer display shows what it is given and nothing else: no PIN, no staff controls. */
const DISPLAY_DEVICE_PERMISSIONS = ["display.view"];

/**
 * Entry flow for tablet surfaces (POS, KDS, Host): register the tablet with a one-time code,
 * then switch user with a PIN (PLT-02, PLT-04). Once signed in, renders the surface.
 */
export function DeviceSurface({
  kind,
  children,
  deviceOnly = false,
}: {
  kind: DeviceKind;
  children?: ReactNode;
  /** KDS: the screen works with no one signed in; a PIN is only needed for actions that ask. */
  deviceOnly?: boolean;
}) {
  const t = useTranslations("device");
  const td = useTranslations("devices");
  const tc = useTranslations("common");
  const device = useCurrentDevice();
  const session = useSession();
  const logout = useLogout();

  const theme = kind === "kds" ? <ForceTheme theme="dark" /> : null;

  if (device.isPending || session.isPending) {
    return (
      <TouchShell>
        {theme}
        <div className="flex flex-1 items-center justify-center">
          <Spinner label={tc("loading")} className="size-8" />
        </div>
      </TouchShell>
    );
  }

  if (!device.data) {
    return (
      <TouchShell>
        {theme}
        <RegisterDevice />
      </TouchShell>
    );
  }

  const registered = device.data;
  if (registered.kind !== kind) {
    return (
      <TouchShell locationName={registered.location.name}>
        {theme}
        <div className="flex flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
          <p className="text-h3">{t("wrongKind", { kind: td(KIND_KEYS[registered.kind]) })}</p>
          <Button asChild variant="primary">
            <Link href={`/${registered.kind}`}>{td(KIND_KEYS[registered.kind])}</Link>
          </Button>
        </div>
      </TouchShell>
    );
  }

  if (kind === "display") {
    return (
      <DisplayShell>
        <SurfaceProvider value={{ location: registered.location, permissions: DISPLAY_DEVICE_PERMISSIONS, user: null }}>
          {children}
        </SurfaceProvider>
      </DisplayShell>
    );
  }

  const pinSession =
    session.data?.session_kind === "pin" && session.data.device?.id === registered.id ? session.data : null;

  const access = pinSession?.locations.find((l) => l.location.id === registered.location.id);
  const surface = pinSession
    ? {
        location: registered.location,
        permissions: access?.permissions ?? [],
        user: { id: pinSession.user.id, name: pinSession.user.full_name },
      }
    : deviceOnly
      ? { location: registered.location, permissions: KDS_DEVICE_PERMISSIONS, user: null }
      : null;

  return (
    <TouchShell
      locationName={registered.location.name}
      timeZone={registered.location.timezone}
      userName={pinSession?.user.full_name}
      actions={
        pinSession ? (
          <Button
            variant="ghost"
            size="sm"
            icon={<SignOutIcon aria-hidden className="size-4" />}
            loading={logout.isPending}
            onClick={() => logout.mutate()}
          >
            {tc("signOut")}
          </Button>
        ) : null
      }
    >
      {theme}
      {surface ? (
        <SurfaceProvider value={surface}>
          {children ?? (
            <div className="flex flex-1 items-center justify-center p-6">
              <Card className="max-w-lg text-center">
                <p className="text-h3 font-semibold">{t("signedInAs", { name: surface.user?.name ?? "" })}</p>
              </Card>
            </div>
          )}
        </SurfaceProvider>
      ) : (
        <PinSignIn />
      )}
    </TouchShell>
  );
}

function PinSignIn() {
  const t = useTranslations("device");
  const tp = useTranslations("pinPad");
  const pinLogin = usePinLogin();
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <Card className="flex flex-col items-center gap-2 px-12 py-8">
        <span aria-hidden className="flex size-14 items-center justify-center rounded-full bg-brand text-brand-fg">
          <LockSimpleIcon weight="bold" className="size-7" />
        </span>
        <h1 className="mb-2 text-h2 font-semibold tracking-tight">{t("enterPin")}</h1>
        <PinPad
          disabled={pinLogin.isPending}
          error={error}
          onSubmit={(pin) => {
            setError(null);
            pinLogin.mutate(pin, {
              onError: (e) => setError(e instanceof ApiError ? e.message : t("pinFailed")),
            });
          }}
          labels={{
            pad: tp("label"),
            digit: (digit) => tp("digit", { digit }),
            clear: tp("clear"),
            backspace: tp("backspace"),
            entered: (count, length) => tp("entered", { count, length }),
          }}
        />
      </Card>
    </div>
  );
}

function RegisterDevice() {
  const t = useTranslations("device");
  const tc = useTranslations("common");
  const register = useRegisterDevice();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const fields = register.error instanceof ApiError ? register.error.fields : {};

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    register.mutate({ code: code.trim(), name: name.trim() });
  };

  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <Card className="w-full max-w-lg p-8">
        <span aria-hidden className="mb-4 flex size-14 items-center justify-center rounded-md bg-brand text-brand-fg">
          <DeviceTabletIcon weight="bold" className="size-7" />
        </span>
        <h1 className="text-h1 font-bold tracking-tight">{t("registerTitle")}</h1>
        <p className="mt-1 mb-6 text-muted">{t("registerDescription")}</p>
        <form onSubmit={onSubmit} className="flex flex-col gap-4">
          {!fields.code ? (
            <FormError
              error={register.error}
              fallback={tc("errorGeneric")}
              referenceLabel={(id) => tc("reference", { id })}
            />
          ) : null}
          <Input
            label={t("code")}
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            autoCapitalize="characters"
            autoComplete="off"
            required
            maxLength={16}
            className="font-mono text-h3 tracking-widest"
            error={fields.code ? register.error?.message : undefined}
          />
          <Input
            label={t("deviceName")}
            placeholder={t("deviceNamePlaceholder")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={120}
          />
          <Button type="submit" variant="primary" size="xl" fullWidth loading={register.isPending}>
            {t("register")}
          </Button>
        </form>
      </Card>
    </div>
  );
}
