# Backup Scheduler

Adds a **Backup Schedule** page (System Manager only) where the Google Drive backup
timing is set as a preset or a cron expression. The setting is stored per site and
survives `bench migrate`.

- A one-minute ticker checks whether a backup is due and queues it on the long queue.
- Every run takes its own fresh database dump and uploads exactly that dump.
- The site's files are archived only when **File Backup** is ticked in Google Drive settings,
  and only when the archive fits on the disk. The archives are removed from the server after the upload.
- When a run fails, **Last Error** starts with the reason in plain words, followed by the message
  of the tool that failed.
- The form says so at the top when the schedule cannot run on the site (scheduler off, ticker not
  registered or not running, Google Drive not enabled).
- The standard daily Google Drive job is stopped while this schedule is enabled,
  and is re-stopped after every migrate.
- Minimum interval: 1 hour.

## Updating a bench

    cd ~/frappe-bench/apps/backup_scheduler && git pull
    cd ~/frappe-bench && bench --site <site> migrate     # once for each site that has the app
    bench restart

The migrate registers the ticker under its new name, `tasks.backup_tick`.
