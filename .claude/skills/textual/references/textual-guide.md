# Textual Guide Notes

Condensed rules for this app:

## Reactive state

- Use `reactive` for state that should redraw automatically.
- Use `watch_<name>` to mirror reactive changes into widgets.
- Use `set_reactive` during `__init__` or before mount when watchers would be too early.
- Keep `compute_<name>` cheap; avoid doing work there.
- Use `mutate_reactive` when changing mutable collections in place.

## Workers

- Put network, filesystem, database, and scan work in workers.
- Prefer `thread=True` when the work is still heavy enough to starve the UI loop.
- Keep UI updates on the main thread via `call_from_thread`.
- Use exclusive workers for one-at-a-time flows like startup refreshes or scans.

## Layout and UX

- Build with `Vertical`, `Horizontal`, and `Grid`/table layouts.
- Prefer `1fr` for flexible panes and fixed widths only where needed.
- Use semantic theme tokens like `$background`, `$surface`, `$primary`.

## Testing

- Drive apps with `run_test()`.
- Always `await pilot.pause()` after keypresses/clicks before asserting.
- Verify both focus and rendered state when testing interactions.
