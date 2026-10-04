// @vitest-environment node
import { ESLint } from "eslint";
import { describe, expect, it } from "vitest";

/** Design System §6: raw palette classes, hex colours and arbitrary px are lint errors. */
async function lint(code: string) {
  const eslint = new ESLint({ cwd: import.meta.dirname });
  const [result] = await eslint.lintText(code, { filePath: "src/components/example.tsx" });
  return result.messages.filter((m) => m.ruleId === "no-restricted-syntax").map((m) => m.message);
}

describe("design token lint rules", () => {
  it.each([
    'export const a = <div className="p-4 bg-red-500" />;',
    "export const a = <div className={`text-slate-900 ${'x'}`} />;",
    'export const a = <div style={{ color: "#FF0000" }} />;',
    'export const a = <div className="w-[13px]" />;',
  ])("rejects %s", async (code) => {
    expect(await lint(code)).toHaveLength(1);
  });

  it("allows semantic token classes", async () => {
    expect(await lint('export const a = <div className="bg-surface text-muted p-4 hover:bg-primary" />;')).toEqual([]);
  });
});
