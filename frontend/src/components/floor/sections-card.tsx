"use client";

import { FloppyDiskIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useArchiveSection, useSaveSection, type Section } from "@/lib/api/floor";
import { useSurface } from "@/lib/surface";

/** FOH-01 sections (server areas): add, rename, archive. */
export function SectionsCard({ sections, canEdit }: { sections: readonly Section[]; canEdit: boolean }) {
  const t = useTranslations("fohEditor");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const save = useSaveSection(location.id);
  const archive = useArchiveSection(location.id);
  const [names, setNames] = useState<Record<string, string>>({});
  const [newName, setNewName] = useState("");

  return (
    <Card className="p-4">
      <CardHeader title={t("sections")} description={t("sectionsHelp")} />
      <div className="flex flex-col gap-3">
        <FormError
          error={save.error ?? archive.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        {sections.length === 0 ? <p className="text-muted">{t("noSections")}</p> : null}
        <ul className="flex flex-col gap-2">
          {sections.map((section) => {
            const value = names[section.id] ?? section.name;
            const changed = value.trim() !== section.name && value.trim() !== "";
            return (
              <li key={section.id} className="flex items-end gap-2">
                <div className="flex-1">
                  <Input
                    label={t("sectionName")}
                    value={value}
                    disabled={!canEdit}
                    maxLength={80}
                    onChange={(e) => setNames((n) => ({ ...n, [section.id]: e.target.value }))}
                  />
                </div>
                {canEdit ? (
                  <>
                    <Button
                      aria-label={t("saveSection", { name: section.name })}
                      disabled={!changed}
                      loading={save.isPending && save.variables?.id === section.id}
                      icon={<FloppyDiskIcon aria-hidden className="size-4" />}
                      onClick={() =>
                        save.mutate(
                          { id: section.id, name: value.trim(), colorIndex: section.color_index },
                          {
                            onSuccess: () =>
                              setNames((n) => {
                                const { [section.id]: _drop, ...rest } = n;
                                return rest;
                              }),
                          },
                        )
                      }
                    />
                    <Button
                      variant="ghost"
                      aria-label={t("archiveSection", { name: section.name })}
                      loading={archive.isPending && archive.variables === section.id}
                      icon={<TrashIcon aria-hidden className="size-4" />}
                      onClick={() => archive.mutate(section.id)}
                    />
                  </>
                ) : null}
              </li>
            );
          })}
        </ul>
        {canEdit ? (
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!newName.trim()) return;
              save.mutate(
                { name: newName.trim(), colorIndex: sections.length % 12 },
                { onSuccess: () => setNewName("") },
              );
            }}
          >
            <div className="flex-1">
              <Input
                label={t("newSection")}
                value={newName}
                maxLength={80}
                onChange={(e) => setNewName(e.target.value)}
              />
            </div>
            <Button
              type="submit"
              icon={<PlusIcon aria-hidden className="size-4" />}
              disabled={!newName.trim()}
              loading={save.isPending && !save.variables?.id}
            >
              {t("addSection")}
            </Button>
          </form>
        ) : null}
      </div>
    </Card>
  );
}
