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
- **Last check**: 2026-12-14, still valid (8.75.0 is now `latest`, peer range unchanged at
  `<6.1.0`; TypeScript latest is 7.0.2, 6.0.3 is still the newest 6.0.x).

## minimatch (npm, frontend/package.json `overrides`)

- **Held at**: `"overrides": { "minimatch": "^11.0.10" }` (a floor, not a ceiling)
- **Latest release when checked**: 11.0.13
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
- **Last check**: 2026-12-14, still valid: `eslint` 10.17.0 and `@eslint/config-array` 0.23.7
  still declare `^11.0.5`, `@typescript-eslint/typescript-estree` 8.75.0 still declares
  `^11.0.1`. minimatch latest is 11.0.13, every copy resolves to it.

## jsdom (npm, frontend/package.json)

- **Held at**: `~31.0.1` (not yet in `scripts/deps_fresh_ignore.txt`, see below)
- **Latest release when held**: 31.3.0
- **Reason**: with jsdom 31.1.0 and later, `npm test` (vitest 5.1.2) passes all 836 tests but
  exits 1 on unhandled errors. From 31.1.0: `NotFoundError: No active pointer with the given
  id (7) is found.`, raised by `releasePointerCapture` during
  `src/test/ImagePreview.test.tsx` ("releases the pointer capture it took when the drag ends");
  jsdom now rejects releasing a pointer that is not active. From 31.3.0, also:
  `TypeError: Vitest cannot read the bytes of a jsdom Blob`, raised by
  `URL.createObjectURL` in `src/hooks/useLogs.ts` during `src/test/SettingsView.test.tsx`
  (vitest reports it as a vitest bug).
- **Reference**: CI run on PR #108 (`frontend` job), reproduced locally with 31.1.0, 31.2.0
  and 31.3.0; 31.0.1 is clean.
- **Lift when**: a vitest release reads jsdom Blobs again (the Blob error is gone with the
  latest jsdom), and the pointer-capture case is handled (either the component only releases
  a pointer it holds, `hasPointerCapture`, or the test drives an active pointer). Both need a
  change outside the dependency task's scope, for an interactive session.
- **How to recheck**: `npm install -D jsdom@latest && npm test` in `frontend/`, then check the
  "Errors" line of the vitest summary and the exit code.
- **Held on**: 2026-12-14
- **Last check**: 2026-12-14, still valid.
