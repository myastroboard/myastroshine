# Pinned dependencies

Holds that keep a dependency below its latest release, or that force a transitive version. Each
entry is rechecked at every dependency update (`maj-dependances` routine).

Every backend requirement is pinned with `==` on purpose: the pins track the latest release and
`scripts/check_deps_fresh.py` enforces it. Only the holds below are deliberate exceptions; the
freshness check skips them through `scripts/deps_fresh_ignore.txt`.

## typescript (npm, frontend/package.json)

- **Held at**: `~6.0.3` (also listed in `scripts/deps_fresh_ignore.txt`)
- **Latest release when held**: 7.0.2 (rechecked 2026-11-30)
- **Reason**: `typescript-eslint` 8.74.0 (latest) declares the peer dependency
  `typescript >=4.8.4 <6.1.0`. TypeScript 6.1+ or 7.x would break `npm run lint`.
- **Reference**: `npm view typescript-eslint@latest peerDependencies`
- **Lift when**: a `typescript-eslint` release whose `typescript` peer range includes 7.x is
  published on the `latest` dist-tag (the v8 line ships as `rc-v8` for now). Then bump both
  together.
- **How to recheck**: `npm view typescript-eslint@latest peerDependencies`, then
  `npm run lint && npm run typecheck && npm test && npm run build` in `frontend/`.
- **Held on**: before 2026-11-19 (date not recorded)
- **Last check**: 2026-12-29, still valid (8.79.0 is now `latest`, peer range unchanged at
  `<6.1.0`; TypeScript latest is 7.1.2, 6.0.3 is still the newest 6.0.x). Since 8.78.0, TypeScript
  7.1 is supported only as an extra, optional `@typescript/native` peer next to `typescript` 6.0:
  it does not lift this pin.

## minimatch (npm, frontend/package.json `overrides`)

- **Held at**: `"overrides": { "minimatch": "^11.0.10" }` (a floor, not a ceiling)
- **Latest release when checked**: 11.0.31
- **Reason**: security floor that forces every transitive copy to a release free of known
  advisories. Added in commit e5a1637 (2026-11-07) at `^11.0.5` without a stated reason (most
  likely GHSA-g3hv-75wg-m249, fixed in 11.0.1). Raised to `^11.0.10` on 2026-12-02 because
  `npm audit` flagged 11.0.5 (high): GHSA-cf2h-pxjq-68xw, GHSA-c859-jr93-m5j4 and
  GHSA-hqmv-qgp3-jx75 affect `<=11.0.7`. The consumers still accept vulnerable releases:
  `eslint` 10.16.0 and `@eslint/config-array` 0.23.7 declare `^11.0.5`,
  `@typescript-eslint/typescript-estree` 8.74.0 declares `^11.0.1`.
- **Reference**: https://github.com/advisories/GHSA-cf2h-pxjq-68xw,
  https://github.com/advisories/GHSA-g3hv-75wg-m249
- **Lift when**: every consumer in `npm ls minimatch` (`eslint`, `@eslint/config-array`,
  `@typescript-eslint/typescript-estree`) declares a range whose minimum is at least 11.0.8
  (the first release without the advisories above).
- **How to recheck**: `npm ls minimatch`, then `npm view <consumer>@<version> dependencies.minimatch`
  for each consumer, and `npm audit` without the override.
- **Held on**: 2026-11-07 (floor raised 2026-12-02)
- **Last check**: 2026-12-29, still valid: `eslint` 10.17.0 and `@eslint/config-array` 0.23.7
  still declare `^11.0.5`, `@typescript-eslint/typescript-estree` 8.79.0 still declares
  `^11.0.1`. minimatch latest is 11.0.31, every copy resolves to it.
