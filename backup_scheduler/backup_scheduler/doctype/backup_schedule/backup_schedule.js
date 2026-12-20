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
    // say so at the top of the form when this schedule cannot run on this site
    $(frm.wrapper).find(".bs-cannot-run").remove();
    frappe.call("backup_scheduler.tasks.health").then((r) => {
      const problems = (r && r.message) || [];
      $(frm.wrapper).find(".bs-cannot-run").remove();
      if (!problems.length) return;
      const note = $('<div class="bs-cannot-run"></div>').css({
        flex: "0 0 calc(100% - 30px)",
        width: "calc(100% - 30px)",
        "box-sizing": "border-box",
        margin: "14px 15px 10px",
        "white-space": "pre-line",
        padding: "10px 14px",
        "border-radius": "8px",
        background: "var(--red-50, #fdf0f0)",
        color: "var(--red-700, #9c2b2e)",
        "font-size": "var(--text-md, 13px)",
        "line-height": "1.5",
      });
      problems.forEach((p, i) => {
        note.append($("<div></div>").text(p).css("margin-top", i ? "8px" : "0"));
      });
      const first = frm.layout && frm.layout.sections && frm.layout.sections[0];
      if (first && first.wrapper) $(first.wrapper).prepend(note);
      else $(frm.layout.wrapper).prepend(note);
    });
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
