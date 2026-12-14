"""Replace old table names in raw SQL of runtime code, tests and ops scripts (DB-VN-RENAME-001).

Only the names listed per file are replaced, as whole words, after checking each file by hand:
module names (tp_request, tp_contract, tp_admin_delegation) are only replaced in SQL keyword context.
Historical migrations keep the old names (they only run below the rename baseline).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAP = json.loads((ROOT / "custom_addons/tp_core/migration_tools/db_vn_rename_map.json").read_text(encoding="utf-8"))
NEW = {t["old"]: t["new"] for t in MAP["tables"]}
SQL_ONLY = {"tp_request", "tp_contract", "tp_admin_delegation"}  # also module names
SQL_KW = r"(?i:FROM|JOIN|UPDATE|INTO|TABLE|ONLY|EXISTS)\s+"

FILES = {
    "custom_addons/tp_admin_delegation/models/delegation.py": ["tp_admin_delegation"],
    "custom_addons/tp_admin_delegation/models/guards.py": ["tp_admin_delegation"],
    "custom_addons/tp_admin_delegation/models/reporting_scope.py": [
        "tp_report_line", "tp_report_snapshot", "tp_report_document", "tp_report_document_dependency_rel", "tp_report_plan"],
    "custom_addons/tp_contract/models/tp_contract_workflow.py": ["tp_contract"],
    "custom_addons/tp_data_admin/models/service.py": ["tp_data_trash"],
    "custom_addons/tp_data_admin/models/trash.py": ["tp_data_admin_log"],
    "custom_addons/tp_digital_office/models/announcement.py": ["tp_announcement", "tp_announcement_recipient"],
    "custom_addons/tp_digital_office/models/announcement_grant.py": ["tp_announcement_grant"],
    "custom_addons/tp_digital_office/models/meeting_minute.py": ["tp_meeting_minute"],
    "custom_addons/tp_enterprise_governance/models/project_dossier_nas.py": ["tp_project_dossier"],
    "custom_addons/tp_enterprise_ops/models/ai_config.py": ["tp_ai_usage_counter"],
    "custom_addons/tp_equipment/models/import_batch.py": ["tp_equipment_import_batch"],
    "custom_addons/tp_equipment/models/proposal.py": ["tp_equipment_proposal", "tp_equipment_proposal_line"],
    "custom_addons/tp_equipment/models/receipt.py": ["tp_equipment_receipt"],
    "custom_addons/tp_hr_attendance/data/neutralize.sql": ["tp_hr_attendance_source"],
    "custom_addons/tp_hr_attendance/models/attendance_correction.py": ["tp_hr_attendance_correction"],
    "custom_addons/tp_hr_attendance/models/attendance_source.py": ["tp_hr_attendance_source", "tp_hr_attendance_enti_day"],
    "custom_addons/tp_hr_attendance/models/enti_sync.py": ["tp_hr_attendance_source"],
    "custom_addons/tp_hr_workspace/models/hr_role.py": [
        "tp_kd_department_role", "tp_project_assignment", "tp_project_grant", "tp_kd_grant"],
    "custom_addons/tp_hr_workspace/models/department_transfer.py": [
        "tp_kd_department_role", "tp_project_assignment", "tp_project_grant", "tp_kd_grant", "tp_contract_revision",
        "tp_contract_submission", "tp_allocation", "tp_production", "tp_acceptance", "tp_payment_request",
        "tp_periodic_plan", "tp_credential", "tp_obligation"],
    "custom_addons/tp_kd_workspace/models/head_operations.py": ["tp_kd_head_command", "tp_bid_package"],
    "custom_addons/tp_kd_workspace/models/project_restructure.py": ["tp_bid_package_amount"],
    "custom_addons/tp_kd_workspace/models/review_document.py": ["tp_kd_transition"],
    "custom_addons/tp_organization/models/hr_employee.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_organization/models/hr_import.py": ["tp_hr_import_batch"],
    "custom_addons/tp_personal_tools/models/personal_calendar.py": ["tp_meeting_room"],
    "custom_addons/tp_reporting/models/completion.py": ["tp_report_copy_plan"],
    "custom_addons/tp_reporting/models/navigation.py": ["tp_report_plan"],
    "custom_addons/tp_reporting/models/reporting.py": [
        "tp_report_value_snapshot_rel", "tp_report_value", "tp_report_document", "tp_report_obligation",
        "tp_report_metric", "tp_report_directive", "tp_report_assignment"],
    "custom_addons/tp_request/models/attendance_bridge.py": ["tp_hr_attendance_correction"],
    "scripts/backup_restore.py": ["tp_project_assignment", "tp_work_item"],
    # tests
    "custom_addons/tp_admin_delegation/tests/test_audit_cleanup.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_admin_delegation/tests/test_delegation.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_contract/tests/test_contract_native_ui.py": ["tp_contract_native_draft"],
    "custom_addons/tp_contract/tests/test_contract_workflow.py": ["tp_contract_submission"],
    "custom_addons/tp_digital_office/tests/common.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_hr_attendance/tests/test_enti_attendance_002.py": ["tp_hr_attendance_day", "tp_hr_attendance_correction"],
    "custom_addons/tp_hr_workspace/tests/test_department_order.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_kd_workspace/tests/test_crm_pipeline_scope.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_planning_api/tests/test_contract_workflow_api.py": ["tp_contract_submission"],
    "custom_addons/tp_request/tests/test_attendance_approved_notes_excel.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_request/tests/test_attendance_leave_late.py": ["tp_hr_employee_audit"],
    "custom_addons/tp_request/tests/test_attendance_request_hub.py": ["tp_hr_employee_audit"],
}


def main(check=False):
    total = 0
    for rel, names in FILES.items():
        path = ROOT / rel
        with open(path, encoding="utf-8", newline="") as fh:
            src = fh.read()
        new_src = src
        for name in sorted(names, key=len, reverse=True):
            if name in SQL_ONLY:
                pat = re.compile(rf"({SQL_KW})(?:\"?){name}(?![\w.])")
                new_src, n = pat.subn(lambda m: m.group(1) + NEW[name], new_src)
            else:
                pat = re.compile(rf"(?<![\w.]){name}(?![\w])")
                new_src, n = pat.subn(NEW[name], new_src)
            if n == 0 and not check:
                print(f"WARN no occurrence of {name} in {rel}")
            total += n
            print(f"{rel}: {name} x{n}")
        if new_src != src and not check:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(new_src)
    print("total", total)


if __name__ == "__main__":
    main(check="--check" in sys.argv)
