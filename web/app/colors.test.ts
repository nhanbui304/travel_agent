import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import postcss, { type Declaration, type Rule } from "postcss";
import { expect, it } from "vitest";

const rules: { where: string; background: string; color?: string }[] = [];
for (const file of readdirSync(__dirname).filter((name) => name.endsWith(".css"))) {
  postcss.parse(readFileSync(join(__dirname, file), "utf8")).walkRules((rule: Rule) => {
    const last = (...names: string[]) =>
      rule.nodes.filter((node): node is Declaration => node.type === "decl" && names.includes(node.prop)).at(-1)?.value;
    const background = last("background", "background-color");
    if (background) rules.push({ where: `${file} ${rule.selector}`, background, color: last("color") });
  });
}

it("never writes in a colour that turns light in the dark on a face that stays yellow or white", () => {
  const lost = rules.filter(
    ({ background, color }) => /^(#fff|var\(--paint\))$/i.test(background) && /--(ink|ink-2|soft|link|wrong|warn|good)\)/.test(color ?? ""),
  );
  expect(rules.length).toBeGreaterThan(100);
  expect(lost.map(({ where }) => where)).toEqual([]);
});

it("never writes in white on a face that turns light in the dark", () => {
  const lost = rules.filter(({ background, color }) => /^var\(--(ink|good|warn|wrong)\)$/.test(background) && color === "#fff");
  expect(lost.map(({ where }) => where)).toEqual([]);
});
