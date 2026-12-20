app_name = "backup_scheduler"
app_title = "Backup Scheduler"
app_publisher = "Xlevel Retail Systems"
app_description = "Set the cloud backup schedule (cron) from the desk"
app_email = "olamide@xlevelretail.com"
app_license = "mit"

# The ticker has a name of its own. Frappe names a scheduled job by the last two words of its
# function, so a plain "tasks.tick" collides with any other app that uses the same two words.
scheduler_events = {
    "cron": {
        "* * * * *": ["backup_scheduler.tasks.backup_tick"],
    }
}

after_migrate = ["backup_scheduler.tasks.apply_default_job_state"]
