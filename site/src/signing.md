---
title: Signing and keys
lede: A publisher signs a bundle's manifest with an ML-DSA-65 key. Readers check the signature against keys they trust.
---

## Signed bundles

`manifest.sig` is a JSON object with exactly four members:

```json
{
  "alg": "ml-dsa-65",
  "publisher": "acme.example",
  "key": "2026-11",
  "signature": "<base64url, no padding>"
}
```

The signature covers a context line, then the exact bytes of `manifest.json` as stored:

```text
legible-records/v1 manifest\n
```

Every kind of signature has its own context (`manifest`, `feed`, `keys`, `intent`, `record`), so a signature of one kind can't be passed off as another. The manifest lists every file's hash, so the signature covers every record and attachment.

A record can also carry a signature of its own, in its `sig` field, so that it can be checked after it leaves its bundle: a message passed on by another party, or a record kept in an archive. It covers the record's content line, so new provenance doesn't change it. The spec's [§ Record signatures](/spec/records/#record-signatures) has the detail.

A `publisher` is a lowercase domain the signer controls, with no scheme, port or path. An IP address is not a publisher.

`alg` is `ml-dsa-65` (ML-DSA, FIPS 204, post-quantum) for anything signed now. `ed25519` signatures made before still verify, but an `ed25519` key can no longer endorse a key set: see [Moving from Ed25519](#moving-from-ed25519).

## Key sets

A publisher that controls a domain serves its keys over HTTPS:

```text
https://<publisher>/.well-known/legible-records/keys.json
https://<publisher>/.well-known/legible-records/keys.sig   (optional endorsement)
```

Or somewhere else, named by a DNS record that also fingerprints the keys allowed to endorse the set ([records.md § Key sets in DNS](/spec/records/#key-sets-in-dns)):

```text
_legible-records.<publisher>  TXT  "v=lr1; fp=sha256:<base64url>; keys=https://records.<publisher>/.well-known/legible-records/keys.json"
```

A key set can also list `recipients`, the post-quantum age keys others encrypt to for the publisher ([records.md § Recipient keys](/spec/records/#recipient-keys)).

```json
{
  "$type": "org.legiblerecords.keys",
  "version": 1,
  "publisher": "acme.example",
  "updated_at": "2026-11-24T00:00:00Z",
  "keys": [
    { "id": "2026-11", "alg": "ml-dsa-65", "public_key": "<base64url>", "created_at": "2026-11-24T00:00:00Z" },
    { "id": "2025-06", "alg": "ml-dsa-65", "public_key": "<base64url>", "created_at": "2025-06-01T00:00:00Z", "retired_at": "2026-11-24T00:00:00Z" }
  ]
}
```

Whoever controls the domain controls its key set.

- **Retired** keys were rotated out. What they signed still verifies.
- **Revoked** keys are compromised. Nothing they signed verifies, at any date, because whoever holds the key can write any date into a manifest.
- A key set endorsed by an `ml-dsa-65` key the reader already trusts is accepted, new keys included. An `ed25519` key's endorsement counts for nothing.
- A key set that adds a key with no valid endorsement is `needs_approval`: a person decides.
- A key set older than the one the reader holds, or one that drops a key or clears a revocation, is `key_set_rollback`.

A publisher without a key set, such as a script in CI, still names a domain it controls. Readers pin its public key in their configuration.

## Moving from Ed25519

Elliptic curves of 256 bits, Curve25519 included, may already be weaker than was thought, and a quantum computer would break them. Whoever could forge an Ed25519 signature could endorse a key of their own, so the first ML-DSA key a publisher adds has to reach its readers another way, once:

1. Make an `ml-dsa-65` key and add it to `keys.json`, beside the Ed25519 keys. Readers that hold the set see it as `needs_approval`.
2. Send readers the new key by a channel they already trust: a new connection file that pins it, or its public key for a person to approve.
3. Sign with the new key from then on, and re-sign and republish what should stay.
4. Revoke the Ed25519 keys, rather than retiring them: whoever can forge a retired key can still sign something that verifies.

After that, rotations are endorsed by the ML-DSA key, as before. The spec's [§ Moving to ML-DSA](/spec/records/#moving-to-ml-dsa) has the detail.

## Commands

```sh
# The secret key goes to a new file, readable by you alone. The entry for keys.json is printed.
legible keys new --publisher acme.example --id 2026-11 -o acme-2026-11.key.json

legible bundle sign evidence.zip -k acme-2026-11.key.json -o evidence.signed.zip
legible bundle verify evidence.signed.zip --pin acme.example/2026-11=<public_key>
legible bundle verify evidence.signed.zip --key-set keys.json

# Endorse a new key set with a key readers already hold.
legible keys sign keys.json -k acme-2026-11.key.json -o keys.sig
```

`verify` prints one line about the signature: `signature: verified (<publisher> <key>)`, `signature: unverified`, or an [outcome code](/outcomes/).

> Exit 0 from `verify` doesn't mean a signature was checked. Only `signature: verified` means that, and it needs `--pin` or `--key-set`.

## Implementing it

This page covers using signatures with the `legible` tool. To check signatures or key sets in your own code, follow the spec: the order of a reader's checks in [§ Reading a signed bundle](/spec/records/#reading-a-signed-bundle), and the five steps for deciding on a key set in [§ Key sets](/spec/records/#key-sets). Run the spec's signature, key-set and bundle test vectors against it. A summary leaves out exactly the cases an implementation gets wrong.
