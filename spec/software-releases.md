# Software releases

Status: draft.

A **software release** is one release of a piece of software: which product, its version for people, its place among the product's releases, the file released, and what it was built from. It is a record of type [`org.legiblerecords.software.release`](../schemas/org.legiblerecords.software.release/v1.yaml). It travels in a bundle with the files it names as attachments, and the bundle's signature says who released it ([records.md § Signed bundles](records.md#signed-bundles)): the record says nothing about its publisher that the signature doesn't.

## A release

| Field | Meaning |
|---|---|
| `id` | The record's key. A producer chooses it; Legible Apps uses the product's id, so a release bundle holds one release of one product. |
| `product` | The software's id, the same in every release of it. |
| `release` | Its version for people, such as `1.4`. Readers never compare it. |
| `sequence` | Its place among the product's releases: each release's is higher than every earlier one's. |
| `platform` | What runs it, for software released to a platform: a `name`, such as `legible-app`, and the `contract` version it was written for. |
| `artifact` | The file released, as an attachment. |
| `sbom` | A software bill of materials for the artifact, as an attachment, such as CycloneDX JSON. |
| `fixtures` | Example data released with it, each an attachment with the `fixture` name the software knows it by. |
| `code` | The source it was built from: a `repository` and a `commit`, by hash. |
| `notes` | Release notes, in Markdown. |

`produced_by` and `source` mean what they mean on any record ([records.md](records.md)): the tool that made the record and where the record came from. Where the software's source is goes in `code`, not `source`: `source` is left out of a record's content hash, and what a release was built from is part of what it says.

## Reading releases

- A reader takes a release's files from the bundle by their attachments' `sha256`. A named file that isn't in the bundle makes the release unusable.
- A reader that holds a release of a product refuses another of the same product whose `sequence` isn't higher, whoever signed it: a `sequence` can't be reused, and an old release can't be passed off as a new one.
- A platform says what its `contract` versions mean and what a release must carry for it. Legible Apps' is in its app contract.
