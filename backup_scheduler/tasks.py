from datetime import datetime

import frappe
from croniter import croniter
from frappe.utils import get_datetime, now_datetime, add_to_date

DOCTYPE = "Backup Schedule"
STOCK_JOB = "frappe.integrations.doctype.google_drive.google_drive.daily_backup"
UPLOAD = "frappe.integrations.doctype.google_drive.google_drive.upload_system_backup_to_google_drive"


def _settings():
    return frappe.db.get_singles_dict(DOCTYPE, cast=True)


def tick():
    """Runs every minute. Queues a backup when the configured cron is due."""
    s = _settings()
    if not s.get("enabled") or not s.get("cron_format"):
        return

    now = now_datetime()
    next_run = get_datetime(s.next_run) if s.get("next_run") else None

    if not next_run:
        frappe.db.set_single_value(DOCTYPE, "next_run", croniter(s.cron_format, now).get_next(datetime))
        return
    if now < next_run:
        return

    # skip if a previous run is still going (guard against overlap)
    if s.get("last_status") in ("Queued", "Running") and s.get("last_run"):
        if get_datetime(s.last_run) > add_to_date(now, hours=-3):
            return

    frappe.db.set_single_value(
        DOCTYPE,
        {
            "next_run": croniter(s.cron_format, now).get_next(datetime),
            "last_run": now,
            "last_status": "Queued",
            "last_error": "",
        },
    )
    frappe.db.commit()
    frappe.enqueue("backup_scheduler.tasks.run_backup", queue="long", timeout=7200)


def run_backup():
    frappe.db.set_single_value(DOCTYPE, "last_status", "Running")
    frappe.db.commit()
    try:
        if not frappe.db.get_single_value("Google Drive", "enable"):
            frappe.throw("Google Drive is not enabled on this site.")
        frappe.get_attr(UPLOAD)()
        frappe.db.set_single_value(DOCTYPE, {"last_status": "Success", "last_error": ""})
    except Exception:
        frappe.db.rollback()
        frappe.db.set_single_value(
            DOCTYPE, {"last_status": "Failed", "last_error": frappe.get_traceback()[-2000:]}
        )
        frappe.log_error(title="Scheduled Google Drive backup failed")
    frappe.db.commit()


def apply_default_job_state():
    """Stop the standard daily Google Drive job while this schedule is in charge."""
    s = _settings()
    stop = 1 if (s.get("enabled") and s.get("stop_default_job")) else 0
    name = frappe.db.get_value("Scheduled Job Type", {"method": STOCK_JOB})
    if name:
        frappe.db.set_value("Scheduled Job Type", name, "stopped", stop)


@frappe.whitelist()
def run_now():
    frappe.only_for("System Manager")
    frappe.db.set_single_value(DOCTYPE, {"last_run": now_datetime(), "last_status": "Queued", "last_error": ""})
    frappe.enqueue("backup_scheduler.tasks.run_backup", queue="long", timeout=7200)
    return "queued"
