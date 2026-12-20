"""Runs the Google Drive backup on the schedule set on the Backup Schedule page.

Each run takes its own fresh database dump and uploads exactly that dump.
The site's files are archived only when File Backup is ticked in Google Drive settings.
"""

import ast
import contextlib
import io
import os
import shutil
import subprocess
import textwrap
from datetime import datetime

import frappe
from croniter import croniter
from frappe.utils import add_to_date, get_datetime, now_datetime

DOCTYPE = "Backup Schedule"
STOCK_JOB = "frappe.integrations.doctype.google_drive.google_drive.daily_backup"
TICKER = "backup_scheduler.tasks.backup_tick"
OLD_TICKER = "backup_scheduler.tasks.tick"
ERROR_TITLE = "Scheduled Google Drive backup failed"


def _settings():
    return frappe.db.get_singles_dict(DOCTYPE, cast=True)


def backup_tick():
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


def tick():
    """The ticker's name up to version 1.0.0. Kept so a site keeps working between the code update and its migrate."""
    backup_tick()


def run_backup():
    frappe.db.set_single_value(DOCTYPE, "last_status", "Running")
    frappe.db.commit()
    printed = io.StringIO()
    try:
        # the dump and archive tools print their own message when they fail; keep it for the form
        with contextlib.redirect_stdout(printed):
            _backup_and_upload()
        frappe.db.set_single_value(DOCTYPE, {"last_status": "Success", "last_error": ""})
    except Exception as e:
        # work out the reason first: Google's own words sit in a log entry that the rollback would discard
        text = _explain(e, printed.getvalue(), frappe.get_traceback())
        frappe.db.rollback()
        frappe.db.set_single_value(DOCTYPE, {"last_status": "Failed", "last_error": text})
        frappe.log_error(ERROR_TITLE, text)
    frappe.db.commit()


def _backup_and_upload():
    from frappe.integrations.doctype.google_drive.google_drive import (
        check_for_folder_in_google_drive,
        get_google_drive_object,
    )
    from frappe.integrations.offsite_backup_utils import send_email
    from frappe.utils.backups import new_backup

    if not frappe.db.get_single_value("Google Drive", "enable"):
        frappe.throw("Google Drive is not enabled on this site.")

    # Google first: if Drive access is broken there is no point writing a dump
    _drive, account = get_google_drive_object()
    check_for_folder_in_google_drive()
    account.load_from_db()

    with_files = bool(account.file_backup)
    if with_files:
        _check_room_for_files()

    backup = None
    try:
        # force: a fresh dump on every run, never a copy of an earlier one
        backup = new_backup(ignore_files=not with_files, force=True)

        paths = [backup.backup_path_db, backup.backup_path_conf]
        if with_files:
            paths += [backup.backup_path_files, backup.backup_path_private_files]

        for path in paths:
            if not path:
                continue
            try:
                _upload(path, account.backup_folder_id)
            except Exception as e:
                if e.__class__.__name__ == "HttpError":
                    # the same notice the standard backup sends when Google rejects an upload
                    with contextlib.suppress(Exception):
                        send_email(False, "Google Drive", "Google Drive", "email", error_status=e)
                raise
    finally:
        # the archives of the site's files are large: never leave them on the server's disk
        if backup and with_files:
            _remove(getattr(backup, "backup_path_files", None))
            _remove(getattr(backup, "backup_path_private_files", None))

    frappe.db.set_single_value("Google Drive", "last_backup_on", now_datetime())
    send_email(True, "Google Drive", "Google Drive", "email")


def _upload(path, folder_id):
    from apiclient.http import MediaFileUpload
    from frappe.integrations.doctype.google_drive.google_drive import get_absolute_path, get_google_drive_object

    # a new connection for each file, so a long dump or a long upload does not outlive Google's one-hour access
    google_drive, _account = get_google_drive_object()
    full_path = get_absolute_path(filename=path)
    if not os.path.exists(full_path):
        frappe.throw(f"The backup file is missing on the server: {os.path.basename(path)}")

    media = MediaFileUpload(full_path, mimetype="application/gzip", resumable=True)
    body = {"name": os.path.basename(path), "parents": [folder_id]}
    google_drive.files().create(body=body, media_body=media, fields="id").execute()


def _remove(path):
    from frappe.integrations.doctype.google_drive.google_drive import get_absolute_path

    if not path:
        return
    try:
        full_path = get_absolute_path(filename=path)
        if os.path.exists(full_path):
            os.remove(full_path)
    except Exception:
        pass


def _files_size_kb():
    """Size of the site's public and private files, in KB."""
    total = 0
    for folder in ("public", "private"):
        path = frappe.get_site_path(folder, "files")
        if not os.path.exists(path):
            continue
        out = subprocess.run(["du", "-sk", path], capture_output=True, text=True, check=False).stdout
        try:
            total += int(out.split()[0])
        except (IndexError, ValueError):
            pass
    return total


def _free_kb():
    from frappe.utils import get_backups_path

    path = get_backups_path()
    if not os.path.exists(path):
        path = frappe.get_site_path()
    return shutil.disk_usage(path).free // 1024


def _check_room_for_files():
    """Refuse to archive the site's files when the archive cannot fit on the disk."""
    need = _files_size_kb()
    free = _free_kb()
    # the archive is about as large as the files themselves; keep 2 GB and 5% spare
    if free < need * 1.05 + 2 * 1024 * 1024:
        frappe.throw(
            "Not enough free disk space to archive this site's files: they take {0} GB and {1} GB is free. "
            "Nothing was written. Untick File Backup in Google Drive settings to back up the database only.".format(
                round(need / 1048576, 1), round(free / 1048576, 1)
            )
        )


def _tool_output(e, printed):
    """What the dump or archive tool said, as plain text."""
    parts = []
    for value in (getattr(e, "err", None), getattr(e, "out", None)):
        if value and isinstance(value, str):
            parts.append(value.strip())
    if not parts:
        for line in (printed or "").splitlines():
            line = line.strip()
            if not line:
                continue
            if line[:2] in ("b'", 'b"'):
                try:
                    line = ast.literal_eval(line).decode(errors="replace").strip()
                except Exception:
                    pass
            parts.append(line)
    return "\n".join(p for p in parts if p)


def _google_reason():
    """Google's own words for a refused sign-in, which Frappe files in Error Log."""
    try:
        rows = frappe.get_all(
            "Error Log",
            filters={"method": ["like", "Google Oauth%"], "creation": [">", add_to_date(now_datetime(), minutes=-3)]},
            fields=["error"],
            order_by="creation desc",
            limit=1,
        )
        return (rows[0].error or "").strip()[:300] if rows else ""
    except Exception:
        return ""


def _explain(e, printed, traceback):
    """A plain first line, then the failing tool's own message, then the technical trace."""
    tool = _tool_output(e, printed)
    message = frappe.utils.strip_html(str(e)).strip() or e.__class__.__name__
    kind = e.__class__.__name__
    haystack = f"{kind} {message} {tool}".lower()

    if "not enough free disk space" in haystack or "not enabled on this site" in haystack or "is missing on the server" in haystack:
        plain = message
    elif "googleauthenticationerror" in haystack or "token refresh error" in haystack or "generate refresh token" in haystack:
        plain = (
            "Google refused this site's access to Drive. Open Google Drive settings on this site, "
            "click Authorize Google Drive Access, then click Back Up Now here."
        )
        reason = _google_reason()
        if reason:
            tool = (tool + "\n" if tool else "") + f"Google said: {reason}"
    elif "no space left on device" in haystack:
        plain = "The server ran out of disk space while writing the backup."
    elif "marked as crashed" in haystack or "is corrupt" in haystack:
        plain = "A database table is damaged, so the dump stopped at it. The table is named below. It must be repaired before backups can work."
    elif kind == "HttpError" or "googleapiclient" in haystack:
        plain = "Google Drive rejected the upload. Google's reason is below."
        if not tool:
            tool = message
    elif "command failed" in haystack:
        plain = "The backup tool stopped with an error. Its message is below."
    else:
        plain = f"The backup failed: {message}"

    # short lines: the box on the form does not wrap
    text = textwrap.fill(plain, 92)
    if tool and tool not in plain:
        text += "\n\n" + "\n".join(textwrap.fill(line, 100) for line in tool.splitlines())
    text += "\n\n" + (traceback or "")[-1500:]

    # never keep the database password in a log
    password = frappe.conf.get("db_password")
    if password:
        text = text.replace(password, "***")
    return text[:6000]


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


@frappe.whitelist()
def health():
    """Reasons this schedule cannot run on this site, for the note at the top of the form."""
    frappe.only_for("System Manager")
    s = _settings()
    if not s.get("enabled"):
        return []

    problems = []

    from frappe.utils import scheduler

    try:
        inactive = scheduler.is_scheduler_inactive(verbose=False)
    except TypeError:
        inactive = scheduler.is_scheduler_inactive()
    if inactive:
        problems.append(
            "The scheduler is switched off or paused for this site, so this schedule cannot run.\n"
            "Ask your server administrator to run:\nbench --site {0} enable-scheduler".format(frappe.local.site)
        )

    job = frappe.db.get_value(
        "Scheduled Job Type", {"method": ["in", [TICKER, OLD_TICKER]]}, ["name", "stopped", "last_execution"], as_dict=True
    )
    if not job:
        problems.append(
            "The minute-by-minute check behind this schedule is not registered on this site, so it cannot run.\n"
            "Ask your server administrator to run:\nbench --site {0} migrate".format(frappe.local.site)
        )
    elif job.stopped:
        problems.append("The minute-by-minute check behind this schedule has been stopped (Scheduled Job Type {0}).".format(job.name))
    elif not inactive:
        last = get_datetime(job.last_execution) if job.last_execution else None
        if not last or last < add_to_date(now_datetime(), minutes=-30):
            when = frappe.utils.format_datetime(last) if last else "never"
            problems.append(
                "The minute-by-minute check behind this schedule last ran: {0}, so backups are not being started on time. "
                "The background workers on this server may be down.".format(when)
            )

    if not frappe.db.get_single_value("Google Drive", "enable"):
        problems.append("Google Drive is not enabled on this site, so backups will fail until it is set up.")

    return problems
