# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
from datetime import datetime, timedelta

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

DAY = "2027-04-12"


@tagged("post_install", "-at_install", "tp_personal_tools", "tp_tpd_five")
class TestMeetingParticipantsAndEmail(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "TPD Meeting Co"})
        cls.other_company = cls.env["res.company"].create({"name": "Foreign Holding Co"})
        group_user = cls.env.ref("base.group_user")
        Users = cls.env["res.users"].with_context(no_reset_password=True)

        def mk_user(login, name, email=None, notif="email"):
            return Users.create({
                "name": name,
                "login": login,
                "email": email or login,
                "notification_type": notif,
                "company_id": cls.company.id,
                "company_ids": [Command.set([cls.company.id])],
                "group_ids": [Command.set([group_user.id])],
            })

        # Note notification_type="email" intentionally tested to prove ZERO email leakage for meetings
        cls.u_org = mk_user("m.org@tanphat.test", "Chủ Trì Họp")
        cls.u_d1 = mk_user("m.d1@tanphat.test", "Nguyễn Văn Trùng")
        cls.u_d2 = mk_user("m.d2@tanphat.test", "Nguyễn Văn Trùng")  # same display name, different code/dept
        cls.u_c1 = mk_user("m.c1@tanphat.test", "Trần Thị C")
        cls.u_other = Users.create({
            "name": "Nhân Viên Công Ty Khác",
            "login": "m.other@foreign.test",
            "email": "m.other@foreign.test",
            "company_id": cls.other_company.id,
            "company_ids": [Command.set([cls.other_company.id])],
            "group_ids": [Command.set([group_user.id])],
        })

        Dept = cls.env["hr.department"].sudo()
        cls.dept_design = Dept.create({"name": "Phòng Thiết Kế (Test)", "company_id": cls.company.id})
        cls.dept_sub = Dept.create({"name": "Tổ Kết Cấu (Con)", "parent_id": cls.dept_design.id, "company_id": cls.company.id})
        cls.dept_ops = Dept.create({"name": "Phòng Vận Hành (Test)", "company_id": cls.company.id})
        cls.dept_foreign = Dept.create({"name": "Phòng Ngoài Công Ty", "company_id": cls.other_company.id})

        Emp = cls.env["hr.employee"].sudo()
        cls.emp_org = Emp.create({"name": "Chủ Trì Họp", "tp_employee_code": "TP911", "company_id": cls.company.id, "department_id": cls.dept_ops.id, "user_id": cls.u_org.id, "work_contact_id": cls.u_org.partner_id.id})
        cls.emp_d1 = Emp.create({"name": "Nguyễn Văn Trùng", "tp_employee_code": "TP912", "company_id": cls.company.id, "department_id": cls.dept_design.id, "user_id": cls.u_d1.id, "work_contact_id": cls.u_d1.partner_id.id})
        cls.emp_d2 = Emp.create({"name": "Nguyễn Văn Trùng", "tp_employee_code": "TP913", "company_id": cls.company.id, "department_id": cls.dept_ops.id, "user_id": cls.u_d2.id, "work_contact_id": cls.u_d2.partner_id.id})
        cls.emp_no_acc = Emp.create({"name": "Nhân Viên Chưa TK", "tp_employee_code": "TP914", "company_id": cls.company.id, "department_id": cls.dept_design.id})
        cls.emp_sub = Emp.create({"name": "Kỹ Sư Phòng Con", "tp_employee_code": "TP915", "company_id": cls.company.id, "department_id": cls.dept_sub.id})
        cls.emp_c1 = Emp.create({"name": "Trần Thị C", "tp_employee_code": "TP916", "company_id": cls.company.id, "department_id": cls.dept_sub.id, "user_id": cls.u_c1.id, "work_contact_id": cls.u_c1.partner_id.id})
        cls.emp_resigned = Emp.create({"name": "Người Đã Nghỉ", "tp_employee_code": "TP917", "company_id": cls.company.id, "department_id": cls.dept_design.id, "active": False})
        cls.emp_foreign = Emp.create({"name": "Người Công Ty Khác", "tp_employee_code": "TP919", "company_id": cls.other_company.id, "department_id": cls.dept_foreign.id, "user_id": cls.u_other.id, "work_contact_id": cls.u_other.partner_id.id})
        cls.ext_contact = cls.env["res.partner"].sudo().create({"name": "Khách Hàng External", "email": "khach@example.invalid"})

        cls.room = cls.env["tp.meeting.room"].sudo().create({
            "code": "MTG-CAP3",
            "name": "Phòng Họp Nhỏ",
            "capacity": 3,
            "company_id": cls.company.id,
        })
        Alarm = cls.env["calendar.alarm"].sudo()
        cls.alarm_notif = Alarm.create({"name": "Nhắc trước 15 phút", "alarm_type": "notification", "duration": 15, "interval": "minutes"})
        cls.alarm_email = Alarm.create({"name": "Email test 30 phút", "alarm_type": "email", "duration": 30, "interval": "minutes"})

    def test_01_three_modes_dedup_no_account_and_security_guards(self):
        Ev = self.env["calendar.event"].with_user(self.u_org)

        # Options: only active company departments and internal employees (no resigned, no foreign, no external partners)
        depts = Ev.tp_meeting_participant_options(self.room.id, "departments")["departments"]
        dept_map = {d["id"]: d["employee_count"] for d in depts}
        self.assertEqual(dept_map[self.dept_design.id], 2)  # emp_d1 + emp_no_acc ONLY (no emp_sub child dept, no resigned!)
        self.assertNotIn(self.dept_foreign.id, dept_map)

        emp_opts = Ev.tp_meeting_participant_options(self.room.id, "employees", "Trung")["employees"]
        codes = {e["employee_code"]: e for e in emp_opts}
        self.assertIn("TP912", codes)
        self.assertIn("TP913", codes)
        self.assertEqual(codes["TP912"]["department_id"], self.dept_design.id)
        self.assertEqual(codes["TP913"]["department_id"], self.dept_ops.id)

        all_emps = Ev.tp_meeting_participant_options(self.room.id, "employees", "")["employees"]
        self.assertTrue(all(e["employee_id"] != self.emp_foreign.id for e in all_emps))
        self.assertTrue(all(e["employee_id"] != self.emp_resigned.id for e in all_emps))

        # Department + overlapping individual deduplicates cleanly and preserves accountless employee
        prev_mix = Ev.tp_preview_meeting_participants(
            self.room.id,
            {"mode": "mixed", "department_ids": [self.dept_design.id], "employee_ids": [self.emp_d1.id, self.emp_c1.id, self.emp_d2.id]},
            True,
        )
        # dept_design has {emp_d1, emp_no_acc}; + {emp_c1, emp_d2} => 4 unique people, exceeds capacity=3!
        self.assertEqual(prev_mix["total_count"], 4)
        self.assertEqual(prev_mix["with_account_count"], 3)
        self.assertEqual(prev_mix["without_account_count"], 1)
        self.assertTrue(prev_mix["over_capacity"])
        self.assertIn("4", prev_mix["capacity_warning"])
        self.assertIn("3", prev_mix["capacity_warning"])

        # Company mode covers all active employees in self.company only (6 active staff), ignoring sub lists
        comp_prev = Ev.tp_preview_meeting_participants(
            self.room.id,
            {"mode": "company", "department_ids": [self.dept_design.id], "employee_ids": [self.emp_d1.id]},
        )
        self.assertEqual(comp_prev["total_count"], 6)
        self.assertEqual(comp_prev["with_account_count"], 4)
        self.assertEqual(comp_prev["without_account_count"], 2)
        self.assertEqual(comp_prev["selection"]["department_ids"], [])
        self.assertEqual(comp_prev["selection"]["employee_ids"], [])

        # Security guards: forged foreign dept, foreign employee, or resigned employee must fail
        with self.assertRaises(ValidationError):
            Ev.tp_preview_meeting_participants(self.room.id, {"mode": "department", "department_ids": [self.dept_foreign.id]})
        with self.assertRaises(ValidationError):
            Ev.tp_preview_meeting_participants(self.room.id, {"mode": "individual", "employee_ids": [self.emp_foreign.id]})
        with self.assertRaises(ValidationError):
            Ev.tp_preview_meeting_participants(self.room.id, {"mode": "individual", "employee_ids": [self.emp_resigned.id]})

    def test_cancel_retry_does_not_notify_the_same_people_twice(self):
        Room = self.env["tp.meeting.room"].with_user(self.u_org)
        result = Room.tp_room_book({"room_id": self.room.id, "date": DAY, "start_time": "14:00",
                                   "duration_minutes": 60, "title": "Cancel retry",
                                   "partner_ids": [self.u_d1.partner_id.id]})
        self.assertTrue(result["ok"])
        Room.tp_room_cancel_booking(result["event"]["id"])
        count = self.env["mail.notification"].sudo().search_count([])
        Room.tp_room_cancel_booking(result["event"]["id"])
        self.assertEqual(self.env["mail.notification"].sudo().search_count([]), count)

    def test_02_single_event_sync_zero_emails_and_inbox_notifications(self):
        Mail = self.env["mail.mail"].sudo()
        Notif = self.env["mail.notification"].sudo()
        Ev = self.env["calendar.event"].with_user(self.u_org)

        # Preview dept_design ({emp_d1, emp_no_acc}) + c1
        sel = {"mode": "mixed", "department_ids": [self.dept_design.id], "employee_ids": [self.emp_c1.id]}
        prev = Ev.tp_preview_meeting_participants(self.room.id, sel)

        mails_before = Mail.search_count([])
        book_res = self.env["tp.meeting.room"].with_user(self.u_org).tp_room_book({
            "room_id": self.room.id,
            "date": DAY,
            "start_time": "09:00",
            "duration_minutes": 60,
            "title": "Họp Đồng Bộ Lịch",
            "participant_selection": prev["selection"],
            "participant_digest": prev["digest"],
            "alarm_ids": [self.alarm_notif.id, self.alarm_email.id],
        })
        self.assertTrue(book_res["ok"])
        ev_id = book_res["event"]["id"]
        ev = self.env["calendar.event"].sudo().browse(ev_id)

        # Single event shared across room booking and calendar; email alarm stripped automatically!
        self.assertEqual(self.env["calendar.event"].sudo().search_count([("name", "=", "Họp Đồng Bộ Lịch")]), 1)
        self.assertEqual(set(ev.tp_invited_employee_ids.ids), {self.emp_d1.id, self.emp_no_acc.id, self.emp_c1.id})
        self.assertEqual(set(ev.partner_ids.ids), {self.u_org.partner_id.id, self.u_d1.partner_id.id, self.u_c1.partner_id.id})
        self.assertEqual(ev.alarm_ids.ids, [self.alarm_notif.id])
        self.assertTrue(ev.tp_in_app_meeting)

        # ZERO mail.mail generated even though users have notification_type='email'!
        self.assertEqual(Mail.search_count([]), mails_before)
        # In-app inbox notifications DID reach invited users u_d1 and u_c1
        inbox_d1 = Notif.search([("res_partner_id", "=", self.u_d1.partner_id.id), ("notification_type", "=", "inbox")])
        self.assertTrue(inbox_d1)

        # Future new hire in dept does NOT alter snapshotted roster of existing meeting
        self.env["hr.employee"].sudo().create({
            "name": "Nhân Viên Mới Gia Nhập",
            "tp_employee_code": "TP918",
            "company_id": self.company.id,
            "department_id": self.dept_design.id,
        })
        form_data = self.env["tp.meeting.room"].with_user(self.u_org).tp_room_booking_form_data(ev_id)
        self.assertEqual(form_data["participant_summary"]["total_count"], 3)

        # Alarm manager cron check excludes room/in-app meetings for email alarms even if forced via SQL
        self.env.cr.execute(
            "INSERT INTO calendar_alarm_calendar_event_rel (calendar_event_id, calendar_alarm_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            [ev.id, self.alarm_email.id],
        )
        email_due = self.env["calendar.alarm_manager"].with_context(
            lastcall=datetime.strptime(DAY, "%Y-%m-%d") - timedelta(days=1),
        )._get_events_by_alarm_to_notify("email")
        self.assertNotIn(ev.id, email_due.get(self.alarm_email.id, []))

        # action_sendmail & action_open_composer do NOT send/open mail
        self.assertTrue(ev.with_user(self.u_org).action_sendmail())
        with self.assertRaises(UserError):
            ev.with_user(self.u_org).action_open_composer()
        self.assertEqual(Mail.search_count([]), mails_before)

        # Invitee RSVP via do_accept does NOT queue email to organizer (who has notification_type='email')
        att_c1 = ev.attendee_ids.filtered(lambda a: a.partner_id == self.u_c1.partner_id)
        att_c1.with_user(self.u_c1).do_accept()
        self.assertEqual(Mail.search_count([]), mails_before)

        # Update event: drop c1, keep d1, reschedule to 10:30
        sel2 = {"mode": "individual", "department_ids": [], "employee_ids": [self.emp_d1.id]}
        prev2 = Ev.tp_preview_meeting_participants(self.room.id, sel2)
        upd_res = self.env["tp.meeting.room"].with_user(self.u_org).tp_room_book({
            "event_id": ev.id,
            "room_id": self.room.id,
            "date": DAY,
            "start_time": "10:30",
            "duration_minutes": 60,
            "title": "Họp Đã Đổi Scope",
            "participant_selection": prev2["selection"],
            "participant_digest": prev2["digest"],
            "expected_write_date": form_data["write_date"],
        })
        self.assertTrue(upd_res["ok"])
        ev.invalidate_recordset()
        self.assertEqual(set(ev.partner_ids.ids), {self.u_org.partner_id.id, self.u_d1.partner_id.id})
        self.assertEqual(Mail.search_count([]), mails_before)

        # Cancel room booking releases room & generates ZERO emails while keeping inbox notice
        cancel_res = self.env["tp.meeting.room"].with_user(self.u_org).tp_room_cancel_booking(ev.id)
        self.assertTrue(cancel_res["ok"])
        ev.invalidate_recordset()
        self.assertFalse(ev.active)
        self.assertEqual(Mail.search_count([]), mails_before)
