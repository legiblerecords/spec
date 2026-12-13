// The spec's own schemas, read from this repository's schemas/ folder, as the
// Markdown of the Schemas page. The page and its Markdown copy are both built
// from this, and the same files are served at their $ids, so they always match.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const root = "../schemas";

// The page's order, each with the guide that explains it. Every schema in
// schemas/ must be here.
const types = [
  { type: "org.legiblerecords.common", guide: ["Types", "/types/"] },
  { type: "org.legiblerecords.bundle", guide: ["Bundles", "/bundles/"] },
  { type: "org.legiblerecords.keys", guide: ["Signing and keys", "/signing/#key-sets"] },
  { type: "org.legiblerecords.feed", guide: ["Feeds", "/feeds/#the-index"] },
  { type: "org.legiblerecords.feed-connection", guide: ["Feeds", "/feeds/#connection-files"] },
  { type: "org.legiblerecords.intent", guide: ["Intents", "/spec/intents/"] },
  { type: "org.legiblerecords.message", guide: ["Messages", "/spec/messages/"] },
  { type: "org.legiblerecords.software.release", guide: ["Software releases", "/spec/software-releases/"] },
  { type: "org.legiblerecords.filter", guide: ["Selections and checks", "/spec/selections-and-checks/#named-filters-and-selections"] },
  { type: "org.legiblerecords.selection", guide: ["Selections and checks", "/spec/selections-and-checks/#named-filters-and-selections"] },
  { type: "org.legiblerecords.check", guide: ["Selections and checks", "/spec/selections-and-checks/#checks"] },
];

function load({ type, guide }) {
  const dir = join(root, type);
  const versions = readdirSync(dir)
    .map((name) => /^v(\d+)\.json$/.exec(name)?.[1])
    .filter(Boolean)
    .map(Number)
    .sort((a, b) => a - b);
  if (!versions.length) throw new Error(`schemas/${type} has no v<n>.json`);
  const version = versions.at(-1);
  const schema = JSON.parse(readFileSync(join(dir, `v${version}.json`), "utf8"));
  // Only the fields and definitions, in the short form: the page shows the type,
  // title and description above the block, and the examples below it, as JSON.
  const text = readFileSync(join(dir, `v${version}.yaml`), "utf8");
  const yaml = (text.match(/^(?:fields|defs):\n(?:(?: .*)?\n)*/gm) || []).join("");
  return { type, guide, version, schema, yaml };
}

// JSON for people: each object or array on one line when that fits in 72 characters,
// spread over several otherwise.
function flat(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(flat).join(", ")}]`;
  return `{${Object.entries(value).map(([k, v]) => `${JSON.stringify(k)}: ${flat(v)}`).join(", ")}}`;
}

function pretty(value, indent = "") {
  const line = flat(value);
  if (value === null || typeof value !== "object" || indent.length + line.length <= 72) return line;
  const inner = indent + "  ";
  if (Array.isArray(value)) return `[\n${value.map((v) => inner + pretty(v, inner)).join(",\n")}\n${indent}]`;
  const entries = Object.entries(value).map(([k, v]) => `${inner}${JSON.stringify(k)}: ${pretty(v, inner)}`);
  return `{\n${entries.join(",\n")}\n${indent}}`;
}

const firstSentence = (text) => (text.match(/^.*?\.(?=\s|$)/) || [text])[0];

export default function () {
  if (!existsSync(root)) throw new Error(`${root} is missing; build the site from site/ in the spec repository`);
  const present = readdirSync(root, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name);
  for (const type of present) {
    if (!types.some((t) => t.type === type)) throw new Error(`schemas/${type} isn't listed in site/src/_data/specSchemas.js`);
  }
  for (const { type } of types) {
    if (!present.includes(type)) throw new Error(`specSchemas.js lists ${type}, but schemas/ doesn't have it`);
  }
  const loaded = types.map(load);

  const out = [];
  out.push(
    "Each schema is JSON Schema 2020-12, written in the [short form](/schema-language/) and served at its `$id`. They live in [`schemas/`](https://github.com/legiblerecords/spec/tree/main/schemas) in the spec repository, and this page is built from them. Their licence is [CC0](/schemas/LICENSE).",
    "",
    "| Schema | `$type` | What it is |",
    "|---|---|---|",
  );
  for (const t of loaded) {
    out.push(`| [${t.schema.title}](#${t.schema.title}) | \`${t.type}\` | ${firstSentence(t.schema.description)} |`);
  }
  out.push(
    "",
    "`common` isn't a record type: it holds the definitions other types use, such as `date`, `slug`, `refString` and `personMatch`. A schema names them as `common.<name>`, or by the name alone. The others are the files Legible Records itself defines: a bundle's manifest, a publisher's key set, a feed's index and a connection file.",
    "",
  );
  for (const t of loaded) {
    const { schema } = t;
    const [guideTitle, guideUrl] = t.guide;
    out.push(
      `## ${schema.title}`,
      "",
      `\`${t.type}\`, version ${t.version}, at [\`${schema.$id}\`](${schema.$id}). Guide: [${guideTitle}](${guideUrl}).`,
      "",
      schema.description,
      "",
      "```yaml",
      t.yaml.trimEnd(),
      "```",
      "",
    );
    for (const example of schema.examples || []) {
      out.push("Example:", "", "```json", pretty(example), "```", "");
    }
  }
  return { markdown: out.join("\n").trimEnd() + "\n" };
}
