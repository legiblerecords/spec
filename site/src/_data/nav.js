// The sidebar, in reading order. Previous and next links follow this order too.
export default [
  {
    heading: "Start",
    pages: [
      { title: "Introduction", url: "/" },
      { title: "Install", url: "/install/" },
    ],
  },
  {
    heading: "Guides",
    pages: [
      { title: "Types", url: "/types/" },
      { title: "Bundles", url: "/bundles/" },
      { title: "Signing and keys", url: "/signing/" },
      { title: "Feeds", url: "/feeds/" },
      { title: "Schema language", url: "/schema-language/" },
      { title: "Rules for types", url: "/rules/" },
    ],
  },
  {
    heading: "Specification",
    pages: [
      { title: "Records and bundles", url: "/spec/records/" },
      { title: "Schema language", url: "/spec/schema-language/" },
      { title: "Restricted YAML", url: "/spec/restricted-yaml/" },
      { title: "Rules for published types", url: "/spec/rules/" },
      { title: "Filters", url: "/spec/filters/" },
      { title: "Intents", url: "/spec/intents/" },
      { title: "Messages", url: "/spec/messages/" },
      { title: "Software releases", url: "/spec/software-releases/" },
      { title: "Feeds", url: "/spec/feeds/" },
    ],
  },
  {
    heading: "Legible Records Filters",
    pages: [
      { title: "Evaluating filters", url: "/spec/evaluating-filters/" },
      { title: "Selections and checks", url: "/spec/selections-and-checks/" },
    ],
  },
  {
    heading: "Who uses it",
    pages: [{ title: "Organizations", url: "/who-uses-it/" }],
  },
  {
    heading: "Reference",
    pages: [
      { title: "Schemas", url: "/schemas/" },
      { title: "CLI", url: "/cli/" },
      { title: "Outcome codes", url: "/outcomes/" },
    ],
  },
];
