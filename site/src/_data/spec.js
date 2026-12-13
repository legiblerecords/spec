// The specification's prose, read from this repository's spec/ folder, as one
// page each under /spec/. The text is the spec's own; only its links change, so
// they work on this site.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import nav from "./nav.js";

const root = "../spec";

// The pages, in reading order, each with the one-line summary llms.txt shows.
// Every file in spec/ must be here.
const pages = [
  { file: "records.md", lede: "What every record and bundle contains: references, content lines, record sets, signatures, key sets and encryption." },
  { file: "schema-language.md", lede: "The short form types are written in: its grammar, how it expands to JSON Schema, and how it is generated back." },
  { file: "restricted-yaml.md", lede: "The small subset of YAML the short form is written in, and the reasons a parser refuses a file." },
  { file: "rules.md", lede: "The published subset of JSON Schema, which changes are compatible, lenses, and conformance." },
  { file: "filters.md", lede: "Filters: saying which records of one type something covers, by conditions on their fields; what each condition means, which fields a filter may name, and checking a filter against its type." },
  { file: "intents.md", lede: "Intents: one action that changed records, who took it, its ops by content hash, how it is signed, and how a reader follows a producer's log of them." },
  { file: "messages.md", lede: "Messages: threads between organizations that travel as bundles by any channel, each message signed by the organization that recorded it, carrying Markdown text, files and records, and how a reader assembles a thread." },
  { file: "software-releases.md", lede: "Software releases: one release of a piece of software, its order among the product's releases, the artifact, and what it was built from." },
  { file: "evaluating-filters.md", lede: "Legible Records Filters, a companion spec: exactly which records a filter picks, in, out or unknown with the condition that decided it, at two levels." },
  { file: "selections-and-checks.md", lede: "Legible Records Filters, a companion spec: selections that keep what a filter picked as of a day, and checks that judge records against what is expected." },
  { file: "feeds.md", lede: "Feeds a reader polls for bundles: their layout, trust, the order of a reader's checks, reader state, access, connection files and outcome codes." },
];

export default function () {
  if (!existsSync(root)) throw new Error(`${root} is missing; build the site from site/ in the spec repository`);
  const files = readdirSync(root).filter((name) => name.endsWith(".md"));
  for (const name of files) {
    if (!pages.some((p) => p.file === name)) throw new Error(`spec/${name} isn't listed in site/src/_data/spec.js`);
  }
  const navUrls = new Set(nav.flatMap((group) => group.pages.map((p) => p.url)));
  return pages.map(({ file, lede }) => {
    const slug = file.replace(/\.md$/, "");
    if (!files.includes(file)) throw new Error(`spec.js lists ${file}, but spec/ doesn't have it`);
    // The sidebar is also what llms.txt and llms-full.txt list, so a page left out of it is hard to find.
    if (!navUrls.has(`/spec/${slug}/`)) throw new Error(`spec/${file} isn't in the sidebar: add /spec/${slug}/ to site/src/_data/nav.js`);
    const text = readFileSync(join(root, file), "utf8");
    const heading = text.match(/^# (.+)\n/);
    if (!heading) throw new Error(`spec/${file} doesn't start with a # heading`);
    const body = text
      .slice(heading[0].length)
      // Another spec file: its page here.
      .replace(/\]\(([a-z-]+)\.md(#[^)]*)?\)/g, (_, name, hash = "") => `](/spec/${name}/${hash})`)
      // The repository's schemas, vectors and fixtures: on GitHub.
      .replace(/\]\(\.\.\/((?:schemas|vectors|fixtures)\/?[^)]*)\)/g, (_, path) => {
        const kind = path.endsWith("/") || !/\.[a-z]+$/.test(path) ? "tree" : "blob";
        return `](https://github.com/legiblerecords/spec/${kind}/main/${path})`;
      });
    return {
      slug,
      url: `/spec/${slug}/`,
      title: heading[1],
      lede,
      markdown: `${body.trim()}\n`,
    };
  });
}
