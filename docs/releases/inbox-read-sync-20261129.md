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
fixed module made one. The 24 inbox integration tests pass. Browser regression
coverage adds professor/admin on desktop and 384x660 mobile, reload persistence,
and failed-read retry. Existing browser tests cover list/header clicks, read-all,
cross-tab invalidation, focus refresh and student exclusion. Browser tests run in
GitHub CI because this workspace's Chromium binary is missing and its download
endpoint is unavailable. CI/deployment outcomes are reported in the PR.

The user's original reproduction path/device was not supplied; this fixes a
confirmed missing path, not a claim that every possible badge report has this cause.
Unread badges remain when other notifications have not been read. Opening only
the inbox list does not automatically mark every notification read.
