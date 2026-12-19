set report_dir $::env(REPORTS_DIR)
file mkdir $report_dir

report_checks -path_delay max -sort_by_slack -group_path_count 1 -format json > [file join $report_dir setup_critical.json]
report_checks -path_delay min -sort_by_slack -group_path_count 1 -format json > [file join $report_dir hold_critical.json]
report_checks -path_delay max -slack_max 0 -group_path_count 10000 -format json > [file join $report_dir setup_violations.json]
report_checks -path_delay min -slack_max 0 -group_path_count 10000 -format json > [file join $report_dir hold_violations.json]
sta::redirect_file_begin [file join $report_dir congestion.rpt]
try {
    report_congestion
} finally {
    sta::redirect_file_end
}
report_design_area > [file join $report_dir design_area.rpt]
report_power > [file join $report_dir power.rpt]
