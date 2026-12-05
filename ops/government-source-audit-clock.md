# Government source-audit clock

Supabase wakes the main-branch GitHub audit at minute 35 of each hour. The
five-minute dispatch window allows a separate asynchronous GitHub preflight.
The existing collection-completion trigger remains as a backup. Native GitHub
hourly cron is replaced to avoid duplicate wake-ups.

The clock checks the latest 100 runs. It skips an active government collection,
audit or publication, any audit created in the preceding 55 minutes (including a
failed one), and the 45 minutes before the 09:00 and 15:00 Europe/Amsterdam
collections. DST is applied by the database timezone conversion. A busy pipeline
gets a fresh preflight within the window, never a queued overlapping audit.
The existing GitHub `pages` concurrency group also serializes actual execution.

The credential remains in Vault as `monitor_github_actions_dispatch`; no secret
value is returned or written to the repository. Functions use invoker rights in
the private scheduler schema; access is revoked from public API roles and the
small bookkeeping table has RLS enabled. Each slot gets at most one dispatch.
An HTTP 204 means accepted, not completed; verify the GitHub checkpoint and
artifact before calling an audit successful. No unchanged model job is rerun.

Install the checked-in SQL through a reviewed migration. Verify the decision
function with `check-government-source-audit-clock.sql`, the active cron job,
its run history, HTTP outcomes and actual GitHub runs. Do not manually advance
an audit cursor. The GitHub workflow owns the audit state and findings.

A completed `skipped` audit does not start the 55-minute model-work cooldown. Active audits and completed attempted work, including failures and cancellations, still block another dispatch. The decision function is tested without invoking the dispatcher.

## Owner-requested historical comparisons

`config/government_source_audit_backfill.json` enables the fixed 6,306-record
historical cohort requested on 5 December. The first run verifies its ID digest
and pins the IDs in the private checkpoint. Later collected records do not expand
that cohort. The saved guidance digest prevents a prompt edit from silently
restarting the historical audit.

The existing hourly worker runs its normal priority batch first, then resumes
historical comparisons in chunks of at most 30. Each job starts at most 300
comparisons, stops starting work after 27 minutes, and reserves three minutes
for the final request and checkpoint. The existing concurrency, preflight and
collection exclusion windows still apply. No additional dispatcher, service or
automatic correction is introduced. Disable the profile to return to the normal
15-record routine limit.

Every started ID is checkpointed. An unchanged failed model input stays held,
including legacy failures without a stable input fingerprint; changing the
guidance alone does not retry it. A source-reviewed input correction is required
before another model attempt. Reports list actual attempts, remaining comparisons,
open findings, classification holds and missing IDs separately. Comparison
completion is not editorial approval: open findings and inaccessible sources
continue to prevent review completion. Signed human reviews are not modified.

The audit passes a deep working copy to collection readers. Fetched publication
metadata is source evidence; the saved record remains the model comparison and
checkpoint input. `config/government_audit_input_repairs.json` binds three
completed comparisons affected by the earlier Italy reader mutation to their
exact published and erroneous checkpoint fingerprints. Only those proven
corrected inputs bypass the normal 24-hour completed-work cooldown once. Failed
or interrupted evaluations remain held, and existing findings remain candidates
until a successful corrected comparison. No audit policy or cohort reset is used.
