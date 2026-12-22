# Changelog

## 0.3.0

### Changed

- **Breaking:** `ts` is now the real UTC instant in `fetch_kbars`,
  `fetch_ticks` and `fetch_snapshots`. shioaji serves Taiwan wall-clock time
  written as an epoch. Earlier versions attached a UTC label to that value
  without converting it, so `ts` was eight hours later than the real instant.
  Files written by 0.2.x must be converted once before 0.3.0 output is
  appended to them; see "Upgrading from 0.2.x" in `docs/data-contract.md`.
  No other value changes.

### Fixed

- The documentation said the `fetch_kbars` `ts` was the bar start. It is the
  end of the minute, which is how shioaji labels a bar. The behaviour is
  unchanged; only the documentation was wrong.

### Added

- `docs/data-contract.md`: what shioaji returns, what the package changes,
  and the output contract of each function.

## 0.2.2

### Fixed

- Contract resolution works on shioaji 1.7 and later. From 1.7 the contract
  groups are typed views whose attribute access raises `KeyError` for an
  unknown name. The previous code probed groups with `hasattr`, which only
  swallows `AttributeError`, so resolving a contract could raise `KeyError`
  instead of finding the contract or raising `ValueError`.
- `list_contracts` no longer returns a single entry on shioaji 1.7 and later.
  A category typed view answers any attribute name, `code` included, with a
  lazy sub-view, so it was mistaken for one contract. A leaf is now a node
  whose `code` is a string.

### Changed

- **Behaviour change:** credentials are read from explicit arguments, then
  environment variables, then `~/.shioaji/.env`. A project-local `.env` is no
  longer read, and nothing is loaded when the package is imported.
- `login()` no longer copies the contents of a `.env` file into
  `os.environ`. It reads the two credentials it needs and nothing else.

### Added

- `FUT_SHORTCODE_MAP` is exported as public API. `_FUT_SHORTCODE_MAP` remains
  as an alias.

## 0.2.1

- Require shioaji 1.5.3 or later.

## 0.2.0

- `fetch_ticks` and a bundled usage skill.
