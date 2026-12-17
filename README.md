# Backup Scheduler

Adds a **Backup Schedule** page (System Manager only) where the Google Drive backup
timing is set as a preset or a cron expression. The setting is stored per site and
survives `bench migrate`.

- A one-minute ticker checks whether a backup is due and queues it on the long queue.
- The standard daily Google Drive job is stopped while this schedule is enabled,
  and is re-stopped after every migrate.
- Minimum interval: 1 hour.
