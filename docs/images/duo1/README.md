# README image provenance

These images are redacted device screenshots already present in the project's
public evidence set. They were resized and converted to WebP for README use;
no new private identifiers were added.

- `mobile-mode-dual.webp`: Mobile Mode home/status panel plus lower home/dock
  panel, captured 2026-11-26.
- `laptop-mode-dual.webp`: Laptop Mode desktop Launcher plus Input Deck,
  captured 2026-11-26/2026-11-29.
- `control-center.webp`: Laptop Mode Control Center detail surface,
  captured 2026-11-29. Network-identifying detail had already been redacted
  in the source evidence.

Fresh capture on 2026-11-30 was not used: the device was reachable over SSH,
but the compositor correctly refused screenshot/power control from a
non-administrator SSH user. That is expected security behavior, not a device
failure.
