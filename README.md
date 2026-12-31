# ReleaseParity

Explain why two npm tarballs have different SHA-256 digests. Compare the compressed bytes, the expanded tar stream and the regular files with their permission bits. Reports list paths and hashes without including file contents.

Local MIT alpha. Use Python 3.11 or newer. The tool is a single script with no package installs, network calls, extraction to disk or execution of archive members.

## Try a comparison

```sh
python3 releaseparity.py github.tgz registry.tgz --require tar
```

The first path is the reference. All changes are relative to it. To reproduce a real comparison, fetch the two public ClaimGuard 0.2.0 assets separately in a POSIX shell. The digests below are observations for those exact downloads.

```sh
dir=$(mktemp -d)
curl -fsSL 'https://github.com/CVamsi27/claimguard/releases/download/v0.2.0/veillelabs-claimguard-0.2.0.tgz' -o "$dir/github.tgz"
curl -fsSL 'https://registry.npmjs.org/@veillelabs/claimguard/-/claimguard-0.2.0.tgz' -o "$dir/registry.tgz"
python3 releaseparity.py "$dir/github.tgz" "$dir/registry.tgz" --require tar \
  --left-sha256 761fbfbdb14b909d2f423a3c6d6a7c4f0516c4b9679c62e3a51fee96307f372f \
  --right-sha256 e1643977d77d909efb1ac295ff4af135dde5538d9048969cd3df63bc63d8ce7e
```

The observed result is `gzip_only` with 16 files on each side. Change the policy to `--require archive` to require the same compressed bytes and receive exit 1 for that pair. For offline tests run `python3 -m unittest discover -s tests -v`. Tests construct small fixtures in temporary directories.

## Choose the policy before comparing

| Result | Meaning | Policies that pass |
| --- | --- | --- |
| `identical` | Same compressed archive | `archive`, `tar`, `files` |
| `gzip_only` | Same tar bytes after decompression | `tar`, `files` |
| `tar_metadata` | Same paths, file bytes and modes with a different tar stream | `files` |
| `files_differ` | File added, removed, modified or given different permissions | None |

With a trusted package-lock entry, run `python3 releaseparity.py release.tgz registry.tgz --right-integrity "$LOCKFILE_INTEGRITY"`. Pass the literal `sha512-…` value for the matching package version. Each side reports its computed `integrity`. Either side can be pinned with `--left-integrity` or `--right-integrity`. A mismatch exits 1 even for a gzip-only change. A malformed pin exits 2. All supplied SHA-256 and SHA-512 pins must match.

The default is `--require files`. For a mirror of a release asset use `archive`. For a registry that recompresses the same tar stream use `tar`. Each optional digest pin refers to **that side's compressed archive**. A pin mismatch always fails even when both sides are identical.

- Exit 0 means the selected comparison and any supplied pins passed.
- Exit 1 means comparison completed and a policy or pin failed. Inspect `digest_mismatches`, `added`, `removed`, `content_changed` and `mode_changed` in the JSON.
- Exit 2 means an input or option was invalid. Treat it as an incomplete comparison. Use a fresh trusted copy and investigate the error before continuing.

## Limits

Only small, conventional npm archives are supported. Each side is limited to 32 MiB compressed, 32 MiB expanded and 5,000 regular files rooted at `package/`. The manifest must contain a name and version. Paths are limited to 4,096 characters and 128 separators. Ambiguous paths, duplicates, directory entries, links, sparse files, conflicting paths and invalid tar endings are rejected. Names are compared literally. File policy ignores ownership, timestamps, header representation, member order and other metadata beyond permission bits.

Reports include package identity, basenames and changed member paths. Treat reports for private packages accordingly. Equality alone cannot establish authenticity. Verify release provenance independently and obtain any digest pins from a trusted source.

Use `python3 releaseparity.py --help` for flags and [ROADMAP.md](ROADMAP.md) for release criteria.
