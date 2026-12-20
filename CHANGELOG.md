# Changelog

## 0.2.2 (unreleased)

### Fixed

- Contract resolution works on shioaji 1.7 and later. From 1.7 the contract
  groups are typed views whose attribute access raises `KeyError` for an
  unknown name. The previous code probed groups with `hasattr`, which only
  swallows `AttributeError`, so resolving a contract could raise `KeyError`
  instead of finding the contract or raising `ValueError`.

### Changed

- **Behaviour change:** credentials are read from explicit arguments, then
  environment variables, then `~/.shioaji/.env`. A project-local `.env` is no
  longer read, and nothing is loaded when the package is imported.
- `login()` no longer copies the contents of a `.env` file into
  `os.environ`. It reads the two credentials it needs and nothing else.

### Added

- `FUT_SHORTCODE_MAP` is exported as public API. `_FUT_SHORTCODE_MAP` remains
  as an alias.
- CI runs the non-live test suite on push and pull request.

## 0.2.1

- Require shioaji 1.5.3 or later.

## 0.2.0

- `fetch_ticks` and a bundled usage skill.
