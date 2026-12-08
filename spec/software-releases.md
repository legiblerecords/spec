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

## Against The Update Framework's attacks

[The Update Framework](https://theupdateframework.io/) (TUF) is the established design for delivering software updates securely, and its specification lists the attacks an update system must resist. Releases published in a [feed](feeds.md) are checked against that list here, so that what this spec leaves open is written down rather than found later. TUF assumes, as this spec does, that whoever runs the server or a mirror may be an attacker, and that signing keys may be stolen.

| Attack | What it is | Here |
|---|---|---|
| Arbitrary installation | Serving software the publisher never released | Refused. A release is in a signed bundle, the feed index is signed, and the reader checks both against keys it has pinned, approved or holds ([feeds.md § Trust](feeds.md#trust)). |
| Rollback | Serving an older release, or an older index, as current | Refused: an older index is `stale_feed`, an older bundle in a stream `replay`, and a release whose `sequence` isn't higher than the one held is refused whoever signed it ([§ Reading releases](#reading-releases)). |
| Indefinite freeze | Serving the last index a reader accepted, for ever, so it never sees an update | Noticed, when the publisher sets the index's `expires_at`: the reader reports `expired_feed` until it gets a newer index ([feeds.md § Expiry](feeds.md#expiry)). A feed of releases should set it. |
| Fast-forward | A thief of a key dating an index or bundle far ahead, so the publisher's genuine ones look like rollbacks | Bounded for timestamps: a reader refuses one more than 24 hours after its clock, and once the thief's key is revoked the publisher's next index or bundle, dated after that, is accepted ([feeds.md § Trust](feeds.md#trust)). **Open for `sequence`**: a reader that took a thief's release with a huge `sequence` refuses every genuine release after it, and nothing in the spec lowers that floor when the thief's key is revoked. Until it does, the way out is a new product id. |
| Endless data, slow retrieval | Serving a file without end, or a byte at a time, to fill the reader's disk or stall its updates | **Open.** The index gives each bundle's SHA-256 but not its size, so a reader learns a download was wrong only at its end. A reader should cap a bundle's size, and a poll's time, itself. An optional `size` in the index, which a reader stops reading at, would close it and is a compatible change ([rules.md § Compatible changes](rules.md#compatible-changes)). |
| Mix-and-match | Combining parts of different indexes into one view that never existed | Refused within a feed: one signed index lists every stream with its hash, and a bundle names its feed and stream (`wrong_feed`, `wrong_stream`). Across feeds, a reader can hold one feed's newer state beside another's older; Legible Apps uses a feed per product, so a release never depends on another feed being current. |
| Wrong software | Serving a genuine release of another product, or for another feed | Refused: a bundle's `feed.id` and `feed.stream` must be where it was found, and a release names its `product`. |
| Malicious mirror | A server that withholds updates, while unable to forge them | Can deny service and nothing more: it can't make a reader accept anything it would refuse. With `expires_at`, the denial is noticed. |
| Extraneous dependencies | Telling a reader it must also install other software to install what it asked for | Doesn't arise: a release names no other release. Everything it ships is in its own bundle, by hash, and its SBOM says what that is. |
| Key compromise | A stolen key signing whatever it likes | Limited, not prevented. A publisher signs only for its own domain (`publisher_mismatch`), but within it **every key may sign everything**: indexes, bundles and the next key set's endorsement. A key can be revoked, and a revocation clears what it signed ([records.md § Key sets](records.md#key-sets)); a keyless attacker can't add a key, since a new key needs an endorsement or a person's approval. **Open**: TUF requires several keys to agree (a threshold) for its important roles, and keeps the root key offline; here one key signs a release that every reader trusting the publisher accepts. |

What TUF has that this spec doesn't, and what that costs:

- **Roles.** TUF gives each key one job. Its timestamp key can only say which index is current, so it can sit on a server and re-sign every day: stolen, it can't ship anything. Here, the key that renews `expires_at` can sign releases too, which is why [feeds.md § Expiry](feeds.md#expiry) suggests a window a person can keep up with from an offline key, two weeks re-signed weekly, rather than the day or so TUF's timestamps usually last. A key set entry that may sign only `feed.sig` would let a publisher renew by machine; it isn't designed.
- **Thresholds.** A release signed by two keys of the same publisher, both required, would mean a stolen laptop or a leaked CI secret can't ship a release alone. A bundle has one `manifest.sig` today.
- **Recovery from fast-forward.** TUF rotates its timestamp and snapshot keys to reset the version numbers a thief pushed ahead. The `sequence` floor above has no equivalent.

Neither design tells a reader whether it was shown the same release as everyone else. A thief of a release key can sign a release and serve it to one reader only; nobody else ever sees it. A transparency log of releases, as Sigstore's Rekor or Go's checksum database keeps, would make that visible. It is beyond what TUF covers, and not designed here.
