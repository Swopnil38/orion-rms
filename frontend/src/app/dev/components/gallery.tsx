"use client";

import { SparkleIcon, WarningOctagonIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { ThemeToggle } from "@/components/shell/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { PinPad } from "@/components/ui/pin-pad";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { Toaster, toast } from "@/components/ui/toast";
import { DensityProvider } from "@/lib/density";
import { formatMoney } from "@/lib/format";

const VARIANTS = ["primary", "secondary", "ghost", "danger", "ai"] as const;

export function ComponentGallery() {
  const [dialog, setDialog] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [pinError, setPinError] = useState<string | null>(null);
  return (
    <div className="mx-auto flex max-w-360 flex-col gap-8 p-6">
      <header className="flex items-center justify-between">
        <h1 className="text-h1 font-bold">ORION components</h1>
        <ThemeToggle />
      </header>

      <Card>
        <CardHeader title="Buttons" description="Desk density (md default)" />
        <div className="flex flex-wrap gap-3">
          {VARIANTS.map((v) => (
            <Button key={v} variant={v}>
              {v}
            </Button>
          ))}
          <Button variant="primary" loading>
            Loading
          </Button>
          <Button disabled>Disabled</Button>
        </div>
        <DensityProvider value="touch">
          <div className="mt-4 flex flex-wrap gap-3">
            <Button variant="primary">Touch lg</Button>
            <Button variant="primary" size="xl">
              Send course
            </Button>
          </div>
        </DensityProvider>
      </Card>

      <Card>
        <CardHeader title="Inputs" />
        <div className="grid gap-4 md:grid-cols-3">
          <Input label="Name" placeholder="Ribeye" helper="Shown on the POS tile." />
          <Input label="Price" defaultValue="12.50" error="Price must be zero or more." />
          <Input label="Disabled" disabled defaultValue="Locked" />
        </div>
      </Card>

      <Card>
        <CardHeader title="Badges" />
        <div className="flex flex-wrap gap-2">
          <Badge tone="neutral">Draft</Badge>
          <Badge tone="success">Paid</Badge>
          <Badge tone="warning">Due soon</Badge>
          <Badge tone="danger" icon={<WarningOctagonIcon aria-hidden className="size-4" />}>
            Allergy
          </Badge>
          <Badge tone="info">Info</Badge>
          <Badge tone="ai" icon={<SparkleIcon aria-hidden className="size-4" />}>
            ATLAS
          </Badge>
        </div>
      </Card>

      <Card>
        <CardHeader title="Table" />
        <Table>
          <THead>
            <Tr>
              <Th>Item</Th>
              <Th numeric>Sold</Th>
              <Th numeric>Sales</Th>
            </Tr>
          </THead>
          <TBody>
            <Tr>
              <Td>Ribeye</Td>
              <Td numeric>42</Td>
              <Td numeric>{formatMoney({ amount: 134400, currency: "USD" }, "en-US")}</Td>
            </Tr>
            <Tr>
              <Td>Caesar salad</Td>
              <Td numeric>31</Td>
              <Td numeric>{formatMoney({ amount: 40300, currency: "USD" }, "en-US")}</Td>
            </Tr>
          </TBody>
        </Table>
      </Card>

      <Card>
        <CardHeader title="Overlays and toasts" />
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => setDialog(true)}>Open dialog</Button>
          <Button onClick={() => setSheet(true)}>Open sheet</Button>
          <Button onClick={() => toast({ tone: "success", title: "Saved" })}>Success toast</Button>
          <Button
            onClick={() => toast({ tone: "error", title: "Card declined", description: "Try another card or tender." })}
          >
            Error toast
          </Button>
        </div>
        <Dialog
          open={dialog}
          onOpenChange={setDialog}
          title="Void 2 × Ribeye on table 12?"
          description="The kitchen is told to stop. This is written to the audit log."
          closeLabel="Close"
          footer={
            <>
              <Button onClick={() => setDialog(false)}>Cancel</Button>
              <Button variant="danger" onClick={() => setDialog(false)}>
                Void items
              </Button>
            </>
          }
        />
        <Sheet open={sheet} onOpenChange={setSheet} title="Modifiers" description="Ribeye" closeLabel="Close">
          <p className="text-muted">Modifier groups render here.</p>
        </Sheet>
      </Card>

      <Card>
        <CardHeader title="PIN pad" description="Enter 1234 to succeed; anything else shakes." />
        <DensityProvider value="touch">
          <PinPad
            error={pinError}
            onSubmit={(pin) => setPinError(pin === "1234" ? null : "Wrong PIN. Try again.")}
            labels={{
              pad: "PIN pad",
              digit: (d) => `Digit ${d}`,
              clear: "Clear",
              backspace: "Delete last digit",
              entered: (c, l) => `${c} of ${l} digits entered`,
            }}
          />
        </DensityProvider>
      </Card>
      <Toaster closeLabel="Close" />
    </div>
  );
}
