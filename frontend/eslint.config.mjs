import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import prettier from "eslint-config-prettier";

// Design System §6: components use semantic tokens only. The Tailwind theme no longer contains
// the default palette, and these rules catch raw palette classes, hex colours and arbitrary
// pixel values in class strings anyway.
const PALETTE =
  "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|navy|coral";
const UTILITIES =
  "bg|text|border|ring|fill|stroke|outline|from|via|to|divide|shadow|accent|caret|decoration|placeholder";
const RAW_PALETTE = `(^|[\\s:"'\`])(${UTILITIES})-(${PALETTE})-\\d{2,3}\\b`;
const HEX = "#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?([0-9a-fA-F]{2})?\\b";
const ARBITRARY_PX = "-\\[\\d+(\\.\\d+)?px\\]";

const tokenRules = [RAW_PALETTE, HEX, ARBITRARY_PX].flatMap((pattern) => {
  const message =
    pattern === RAW_PALETTE
      ? "Use semantic token classes (bg-surface, text-muted, bg-primary), not raw palette classes."
      : pattern === HEX
        ? "No inline hex colours; use design tokens."
        : "No arbitrary pixel values; use the spacing scale.";
  return [
    { selector: `Literal[value=/${pattern}/]`, message },
    { selector: `TemplateElement[value.raw=/${pattern}/]`, message },
  ];
});

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  prettier,
  {
    rules: {
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/no-unused-vars": ["warn", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
      "no-restricted-syntax": ["error", ...tokenRules],
    },
  },
  {
    // Generated types, and the test that feeds the token rules forbidden snippets on purpose.
    files: ["src/lib/api/schema.d.ts", "eslint-rules.test.ts"],
    rules: { "no-restricted-syntax": "off" },
  },
  globalIgnores([".next/**", "out/**", "build/**", "next-env.d.ts", "playwright-report/**", "test-results/**"]),
]);

export default eslintConfig;
