const PRESETS = {
  "Every 6 Hours": "0 */6 * * *",
  "Every 12 Hours": "0 */12 * * *",
  "Twice Daily (1am and 1pm)": "0 1,13 * * *",
  "Daily at 1am": "0 1 * * *",
  "Weekly (Sunday 1am)": "0 1 * * 0",
};

frappe.ui.form.on("Backup Schedule", {
  refresh(frm) {
    frm.set_df_property("cron_format", "read_only", frm.doc.schedule_preset !== "Custom");
    frm.add_custom_button(__("Back Up Now"), () => {
      frappe.call("backup_scheduler.tasks.run_now").then(() => {
        frappe.show_alert({ message: __("Backup queued"), indicator: "green" });
        setTimeout(() => frm.reload_doc(), 1500);
      });
    });
  },
  schedule_preset(frm) {
    if (PRESETS[frm.doc.schedule_preset]) frm.set_value("cron_format", PRESETS[frm.doc.schedule_preset]);
    frm.set_df_property("cron_format", "read_only", frm.doc.schedule_preset !== "Custom");
  },
});
