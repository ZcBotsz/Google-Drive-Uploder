# v30 — Reliability and protection diagnostics

- Concurrent first updates now create users atomically rather than SELECT then INSERT.
- Telegram edit flood waits place that chat on a cooldown and return immediately; transfer workers no longer sleep for the entire flood wait. Forced edits also honor an active cooldown. Progress edits are less frequent; Studio and job results remain authoritative if a Telegram message is rate-limited.
- The stall watchdog ignores finished file progress; completed transfer notifications no longer appear as active stalled transfers. Retry resets the job's cancellation event.
- Retry of a failed post-upload protection step retains its existing Drive file ID rather than making another upload.
- Pause/resume ignores Telegram's harmless "message is not modified" response.
- 409 detection is limited to Telegram getUpdates conflicts and no longer asserts the precise cause. A genuine competing poller cannot be fixed automatically by this code. Stop duplicate deployments and verify the actual server error.
- `/protectcheck FILE_LINK_OR_ID` privately reads the exact file's ownership, current API account, change-restriction capability and restriction status without modifying it. `/protect` still uses Google's itemDownloadRestriction API. A 403 is not bypassed; owner, organizer, policies and OAuth authorization remain enforced. No live user account was tested.

Existing external deployments and the standalone Telegram API image are not changed by this release. Check its private disk ownership and file-server log permissions separately. Never share API logs unredacted: this server logs bot tokens in file request URLs. Revoke exposed tokens in BotFather and update only the intended deployment. Existing Google OAuth secrets exposed previously must be rotated too.

Manual validation: deploy code without deleting the database; check /start and /system, send an upload, verify it in Drive, inspect each failure, and test `/protectcheck` on the exact failed file before re-running `/protect`. Telegram flood waits may delay bot messages and Drive access can still be affected by Google policies, quotas and networking. No claim of live reliability or guarantee against stalls.
