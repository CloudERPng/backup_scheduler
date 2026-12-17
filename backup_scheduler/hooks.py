app_name = "backup_scheduler"
app_title = "Backup Scheduler"
app_publisher = "Xlevel Retail Systems"
app_description = "Set the cloud backup schedule (cron) from the desk"
app_email = "olamide@xlevelretail.com"
app_license = "mit"

scheduler_events = {
    "cron": {
        "* * * * *": ["backup_scheduler.tasks.tick"],
    }
}

after_migrate = ["backup_scheduler.tasks.apply_default_job_state"]
