# Direct notification read synchronization (2026-11-29)

Opening /#/inbox/:id directly previously resolved and displayed the notification
without calling the read endpoint. List/header clicks already marked it read.
The detail route now marks an unread notification after the server has resolved
ownership, publishes the returned unread count through the existing shared state,
and then displays its target. An already-read notification does not write again.
If saving fails, the route displays an error and retry action; it does not falsely
clear the badge. If navigation changes during the request, it does not open a stale
modal. No backend permissions, schema, email or push delivery settings change.

Validation: the pre-fix module opened a direct target with zero read writes; the
fixed module made one. The 24 inbox integration tests pass (65 related server checks after fixture corrections). Browser regression
coverage adds professor/admin on desktop and 384x660 mobile, reload persistence,
and failed-read retry. Existing browser tests cover list/header clicks, read-all,
cross-tab invalidation, focus refresh and student exclusion. Browser tests run in
GitHub CI because this workspace's Chromium binary is missing and its download
endpoint is unavailable. CI/deployment outcomes are reported in the PR.

The user's original reproduction path/device was not supplied; this fixes a
confirmed missing path, not a claim that every possible badge report has this cause.
Unread badges remain when other notifications have not been read. Opening only
the inbox list does not automatically mark every notification read.

CI initially exposed seven existing failures tied to weekend execution: calendar
fixtures put events on Sunday outside the Monday-Friday grid, and deadline/lock
fixtures used Sunday as the booking clock. These tests now explicitly use a
weekday in their existing data. No policy assertions were removed or relaxed.
The failed-read browser test also now waits for the initial unread count before
opening its target. Full CI results are recorded in PR #84.
