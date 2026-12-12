# SlurbOS desktop roadmap

This proposed sequence turns the [desktop design](design.md) and [permission model](permissions.md) into testable work. The [kernel MVP](../kernel/roadmap.md) is a separate release. Start with scripted fixtures and add user-facing acceptance runs as the desktop becomes available. Each milestone must list which checks ran in the hosted model and which passed in an actual SlurbOS guest.

## D01 · Launch with explicit permissions

**Dependencies.** K07 object identity and K08 process isolation.

Launch an application with private state and a limited set of handles. Implement user-scoped grants on a protected file or installation directory. Support inspection, revocation and a manual replacement operation. Keep all authority checks functional without a package catalog or network connection.

**Acceptance.** Run the same application as two users. Allow one instance to edit a selected directory. Deny access from the other account, a copied application and an unrelated executable placed under that directory. Test an authorized rename, a delete and recreate, a cross-volume move, a stale grant and a foreign disk. Exercise links that leave the granted tree. Replace code during loading and verify that unapproved bytes never run with the old grants. Document the effect of revocation on a running instance.

## D02 · Install and load applications offline

**Dependencies.** D01 and a SlurbOS loader implementing the used-signature checks from [M05](../language/docs/roadmap.md). The Linux implementation supplies comparison cases. The SlurbOS loader needs its own target profile.

Run single executables and self-contained directories. Add private, distribution and explicit shared providers. Read required type contracts from artifacts. Support the default search order without a deployment manifest. Keep a rebuildable discovery index and present the actual provider path in diagnostics.

**Acceptance.** Install two applications with incompatible libraries of the same name. Run both from an arbitrary working directory without network access. Remove a private provider and verify the permitted fallback. Replace it with a present but incompatible provider and verify rejection before initialization. Repeat with a transitive dependency and an incompatible suspension effect. Move one application, remove the other and delete the index. Direct launch must still work. Confirm that protected system imports cannot be replaced by bundled files.

## D03 · Update, migrate and remove

**Dependencies.** D02 and a tested storage replacement primitive.

Add separate per-user and per-release settings, persistent data and caches. Offer explicit import, data inspection, portable export and removal. A user-approved replacement can keep the installation's grants while changing the active release. Keep previous release data available for rollback.

**Acceptance.** Use incompatible save formats with identical callable interfaces. Verify fresh defaults, successful import, an interrupted migration and rollback. Interrupt code replacement at every publication step. The loader must see a consistent release. Export one user's data and inspect the result for credentials, permission records, caches and another user's files. Deleting an installed app removes its code and launch entries. Deleting a portable copy also removes the data physically stored there.

## D04 · Make everyday desktop actions usable

**Dependencies.** D01–D03, graphics and input services, and a working interprocess channel.

Provide a desktop session, window compositor, launcher, file manager, trusted picker and permissions view. Show the application requesting access, the resource, the allowed operation and how long it lasts. Include a task view with resource use and a safe way to stop an unresponsive application. Keep advanced limits optional.

**Acceptance.** From a fresh account, launch an offline editor, open a chosen file, save a copy, drag a second document into the editor, revoke access and relaunch. Demonstrate that unrelated documents remain inaccessible. Inspect a stalled application, close it and keep the desktop responsive. Repeat with a denied request and verify that recovery needs no policy-file editing or repeated permission dialogs. Record the user actions, prompts and outcomes.

## D05 · Measure responsiveness, recovery and storage costs

**Dependencies.** D04, K05–K08, service diagnostics and the [architecture benchmarks](../kernel/architecture.md#evidence-for-architecture-changes).

Establish baselines before trying a scheduling boost, adaptive compression or deduplication. Run the [acceptance experiments](design.md#acceptance-experiments) with individual features enabled and disabled. Include low memory, full storage, a high-volume copy, a large build, continuous input and ongoing audio.

**Acceptance.** Publish a reproducible comparison with latency percentiles, missed deadlines, background completion times, memory stalls, idle cost, disk savings and recovery results. Reject any configuration that loses data, leaks rights or starves background work. Enable optional optimizations by default only after they meet predefined performance budgets. Shipping the measured baseline remains a valid outcome.
