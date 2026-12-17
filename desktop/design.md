# SlurbOS desktop applications and resource management

The [kernel](../kernel/MVP.md) starts a text shell. The [desktop](README.md), [approved launches](permissions.md) and [offline application loader](installation.md) can be exercised from that shell. Sections marked **Proposed** cover choices that still need review or measurements. The [desktop roadmap](roadmap.md) lists dependencies and acceptance tests.

## Installing an application

An application can be a single executable or a directory containing its executable, private libraries, plug-ins and resources. Copy the directory to install, move it to relocate, replace the program files to update, and delete it to uninstall. Two versions can run from separate directories. A store or repository can assist with these actions. Launch must also work offline without a package manager, installation script or central registration.

```text
/Applications/DrawingApp/
    DrawingApp
    Libraries/
    Plugins/
    Resources/
/System/Libraries/
/Shared/Compute/12/
/Shared/Compute/13/
```

These are example locations. A user can launch an application anywhere execution is permitted, including a removable volume. Resolve private paths relative to the application. The desktop can rebuild its discovery index from known locations. Deleting the index must never break direct launch. A missing application must no longer appear as a usable handler or start automatically.

### Loading libraries

Ship ordinary dependencies with the application by default. Use explicit, versioned shared dependencies for exceptionally large packages. The OS provides its platform interfaces and drivers. A shared package upgrade must allow older versions to coexist.

**Library search order for the [first guest profile](installation.md#resolution-rules).** An installed application can run without a separate `App.toml`. The [source manifest](../language/docs/specification.md#package-and-compiler-tools) tells the compiler what to build. The executable carries the [import contracts](../language/docs/compiler.md#dynamic-libraries) the loader needs and can also specify where to find each library.

| Import | Resolution |
| --- | --- |
| Ordinary library with no origin hint | Look in the application's `Libraries/` first. Only if absent, look in the distribution's `/System/Libraries/`. |
| Explicit private import | Require the bundled provider. Report a missing file and stop loading if it is absent. |
| Platform interface or explicit system import | Resolve only from the OS provider set. |
| Explicit shared package | Select the declared package identity and compatible version under `/Shared/`. |

Never search the current working directory, user documents or writable application data for implicit imports. If a candidate exists but fails validation, report its path and the incompatible contract. Validate the actual providers and their transitive imports before initialization. Type compatibility and permission to execute code are separate checks.

### Local permissions and code protection

**Decision.** The kernel enforces local access grants and protects the code that exercises them against unauthorized changes. This includes the entry point, private libraries, plug-ins and scripts that run with the application's privileges. Keep writable state separate. An arbitrary executable placed in the directory cannot inherit its grants.

The [application permission model](permissions.md) ties grants to the local installation and the user. Users authorize manual updates. A grant may survive an approved replacement in place. Installing a second copy creates an independent installation. Application distribution, update policy and the layout of user data are outside the kernel's responsibilities.

### Configuration and personal files

Each release has separate settings, saved data and caches for each user. This applies to both side-by-side installations and in-place updates. Two releases can have identical binary interfaces and incompatible file formats. For example, a database migration could leave the previous release unable to read its own data.

Per-user state belongs under that user's home. Programs can ship read-only defaults in `Resources/`. Applications must work without writing to their installed code directories. The [current guest](lifecycle.md) packs the sections into one versioned record per user and release. The following expanded folder layout is a design target for larger files.

```text
/Applications/DrawingApp/Resources/Defaults.toml
/Users/<username>/AppData/<installation-id>/<release-id>/Settings/
/Users/<username>/AppData/<installation-id>/<release-id>/Data/
/Users/<username>/AppData/<installation-id>/<release-id>/Cache/
```

The desktop assigns local identifiers to each installation and release. A version string alone cannot select an existing data directory. After an approved update, the installation can keep its permissions while the new release starts with its own private state.

On first launch, start with defaults. A user may choose to import previous settings and saves. Give the new version a consistent copy of the selected data to validate and migrate in a temporary directory. Publish the result only on success. Never import the cache. A failed or interrupted import leaves both versions' existing state intact. Rolling back opens the previous version's own data, without changes made in the newer version. Documents the user opens explicitly are outside this isolation guarantee.

Expose **Open My Data** and **Make Portable** in the file manager. Keep ordinary directory operations literal. Copying the program copies the program files. Deleting it preserves personal files. The user can separately clear their own saved state. A directory name or version string alone cannot authorize access to existing data.

For a portable copy, export the selected user's settings and saves to `Data/<release-id>/` alongside the `Program/` directory. Replacing `Program/` selects the corresponding version's data and follows the same import rules. A copy of the portable directory includes the exported data, and deleting it removes that local copy. Exclude credentials, OS permissions and disposable caches from the export. Before exporting to shared media, warn the user that others may be able to read the data. The export must preserve write protection on program files.

### Conditional storage optimization

Evaluate block deduplication with copy-on-write after ordinary file recovery works. Start with idle-time scans of immutable application files within a single trust domain. Hashes identify candidates. Verify equal bytes against stable file ranges before sharing blocks. Writes allocate private blocks. Retain shared blocks until the last reference disappears. File identity, access rights, updates and deletion remain independent.

Keep the optimization optional until tests show useful net savings with negligible impact on installation, launch, updates, foreground latency and idle power. A full disk during a private write must leave the other copy intact. Private libraries remain the application's responsibility to update even when their blocks are shared.

## Memory policy

| Mechanism | Desktop decision |
| --- | --- |
| Virtual memory | Isolate address spaces. Start with 4 KiB pages on x86-64 and materialize pages on demand. |
| Commit accounting | Allow sparse virtual reservations. Charge committed private memory against usable RAM and secured swap capacity after system reserves. Account for private copies before promising writable pages. Never count expected compression gains or hypothetical swap growth. |
| Exhaustion | Reclaim disposable data and signal pressure early. Refuse unsatisfiable new commitments. Preserve an emergency reserve for the system. Terminating an unrelated process is a last resort. |
| Swap and compression | Grow or shrink encrypted swap within storage and outstanding commitment constraints. Compress cold pages when worthwhile. Back off when repeated faults or compression consume excessive time. |
| Caches | Reclaim clean file pages, preserve dirty data, and avoid evicting frequently used pages for one-off scans. Let applications offer discardable caches. Reclaim only entries with no live users. |
| Operation budgets | Allow a large operation to request capacity up front and handle refusal. Charge allocations against it exactly once, release unused capacity on drop, and keep surviving allocations charged. Physical residency and contiguous storage require separate guarantees. |
| Diagnostics | Show resident use, reclaimable cache, commitments, swap, compression savings and time stalled on memory. Avoid double-counting shared pages. |

An ordinary allocation failure triggers a [panic](../language/docs/language.md#nullable-values-and-results). The planned budget and discardable cache APIs let applications manage memory pressure without changing the language's allocation syntax.

**Proposed pressure response.** Track both capacity and time lost to reclaim. First discard unused clean pages and voluntary caches. Ask large consumers to shrink, schedule dirty writeback and limit new background work. Compress or evict cold pages if the measured cost is reasonable. If commitments cannot be covered, refuse new reservations that require backing and identify the requesting operation. Keep enough resources for the user to inspect the problem, save other work or stop a process. Exercise recovery when storage is full or swap cannot grow.

## Responsiveness

Classify work by latency sensitivity, interactivity and throughput. A minimized window can own a recording, build or transfer that must keep making progress. Prefer adaptive scheduling under contention. Preserve explicit limits and emergency containment.

**Proposed controls.** Account for a whole application and its helpers. Display CPU time, memory, storage activity and the reason a task is waiting. Offer ordinary actions such as pause, resume, limit background work and stop. Make limits on memory, handles, pending I/O and process counts available for containment. Default policies must allow normal workloads to complete without manual tuning. A process must not evade a limit by launching helpers.

**Proposed experiment.** On a user input event delivered by the system, give the work needed for the first visible response a small, capped CPU priority boost. End it on response, expiry or budget exhaustion, whichever happens first. Never reserve CPU while waiting for I/O. Repeated pointer events share a bounded budget. Do not raise every thread in the process or automatically pass priority to unrelated tasks started with `start`. Preserve audio deadlines and background progress.

## Acceptance experiments

| Earliest dependency | Checks |
| --- | --- |
| K05 and K08 | Reserve more address space than RAM, exhaust commit capacity, reject the next request and touch every committed page. Verify accounting after release, including a live allocation that outlasts its budget. |
| K07 and K08 | Under simulated pressure, combine a large sequential copy and an interactive application. Track refaults, swap traffic, stalls and data integrity. Verify that borrowed cache entries survive reclamation. |
| K07 with copy-on-write | Compare the same workloads with deduplication on and off. Modify one copy, interrupt the write, recover, remove either copy and verify the survivor. |
| K08 and the typed loader | Launch two versions offline with different private libraries. Move one, delete the other and rebuild the index. Exercise absent and incompatible providers separately. |
| Local permissions | Grant an application access to a data directory. Verify it can write there but cannot overwrite its protected code or libraries. An unrelated executable in the writable directory must receive none of the application's grants. |
| Desktop version isolation | Run two versions with identical binary interfaces and incompatible save formats. Test side-by-side installation, in-place replacement and portable updates. Interrupt an import, retry it, save in the newer version and roll back. Verify the older version's files remain byte-identical and readable. |
| Desktop file manager | Test two users sharing one installation. Inspect the contents after ordinary copy, portable export, update and removal. Verify that one user's operation never exports the other's state. |
| K06, K08 and graphical input | Compare boost on and off under compilation and sustained pointer input. Measure input-to-visible-response p50, p95 and p99, missed audio deadlines and build completion time. Reject a boost that starves background work. |
