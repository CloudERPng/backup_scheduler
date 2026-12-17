from datetime import datetime

import frappe
from croniter import croniter
from frappe.model.document import Document
from frappe.utils import now_datetime

PRESETS = {
    "Every 6 Hours": "0 */6 * * *",
    "Every 12 Hours": "0 */12 * * *",
    "Twice Daily (1am and 1pm)": "0 1,13 * * *",
    "Daily at 1am": "0 1 * * *",
    "Weekly (Sunday 1am)": "0 1 * * 0",
}


class BackupSchedule(Document):
    def validate(self):
        if self.schedule_preset in PRESETS:
            self.cron_format = PRESETS[self.schedule_preset]

        if not self.enabled:
            self.next_run = None
            return

        if not self.cron_format or not croniter.is_valid(self.cron_format.strip()):
            frappe.throw("Enter a valid cron expression, e.g. <b>0 */6 * * *</b>")
        self.cron_format = self.cron_format.strip()

        it = croniter(self.cron_format, now_datetime())
        first, second = it.get_next(datetime), it.get_next(datetime)
        if (second - first).total_seconds() < 3600:
            frappe.throw("Backups can run at most once an hour.")
        self.next_run = croniter(self.cron_format, now_datetime()).get_next(datetime)

        if not frappe.db.get_single_value("Google Drive", "enable"):
            frappe.msgprint("Google Drive is not enabled yet. Backups will fail until it is set up.", indicator="orange")

    def on_update(self):
        from backup_scheduler.tasks import apply_default_job_state
        apply_default_job_state()
