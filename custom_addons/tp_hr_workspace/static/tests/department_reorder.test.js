import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, queryAllTexts } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    makeServerError,
    models,
    mountView,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { session } from "@web/session";
import "@tp_hr_workspace/table/table";

class Department extends models.Model {
    _name = "hr.department";
    name = fields.Char();
    tp_sequence = fields.Integer();
    _records = [
        { id: 1, name: "Phòng Ảo", tp_sequence: 10 },
        { id: 2, name: "Ban Giám đốc", tp_sequence: 20 },
        { id: 3, name: "Phòng Kỹ thuật", tp_sequence: 30 },
    ];
}

class Employee extends models.Model {
    _name = "hr.employee";
    name = fields.Char();
    sequence = fields.Integer();
    department_id = fields.Many2one({ relation: "hr.department" });
    _records = [
        { id: 1, name: "NV Ảo", sequence: 10, department_id: 1 },
        { id: 2, name: "Giám đốc", sequence: 10, department_id: 2 },
        { id: 3, name: "Kỹ sư", sequence: 10, department_id: 3 },
    ];
}

defineModels([Department, Employee]);
defineMailModels();

const arch =
    '<list js_class="tp_hr_table" expand="1" default_order="sequence,id">' +
    '<field name="sequence" column_invisible="True"/>' +
    '<field name="department_id"/>' +
    '<field name="name"/>' +
    "</list>";

describe("HR-DEPT-ORDER-001 mounted mock list", () => {
    test("authorized actors see department handles with accessible labels and meta", async () => {
        patchWithCleanup(session, {
            tp_hr_can_reorder: true,
            tp_hr_can_reorder_departments: true,
        });
        onRpc("tp_get_department_order_meta", () => ({
            can_reorder: true,
            company_id: 1,
            order_version: "v1",
            ordered_ids: [1, 2, 3],
            virtual_ids: [1],
            company_by_id: { "1": 1, "2": 1, "3": 1 },
        }));
        await mountView({ type: "list", resModel: "hr.employee", arch });
        await animationFrame();
        expect(".o_tp_hr_dept_drag_handle").toHaveCount(3);
        expect(".o_tp_hr_dept_drag_handle:first").toHaveAttribute(
            "aria-label",
            "Sắp xếp phòng Phòng Ảo"
        );
    });

    test("keyboard ArrowUp on handle reorders department and saves via backend RPC", async () => {
        patchWithCleanup(session, {
            tp_hr_can_reorder: true,
            tp_hr_can_reorder_departments: true,
        });
        onRpc("tp_get_department_order_meta", () => ({
            can_reorder: true,
            company_id: 1,
            order_version: "v1",
            ordered_ids: [1, 2, 3],
            virtual_ids: [1],
            company_by_id: { "1": 1, "2": 1, "3": 1 },
        }));
        onRpc("tp_reorder_department", ({ args }) => {
            expect(args[0]).toBe(2);
            expect(args[1]).toBe(1);
            expect(args[2]).toBe(null);
            expect.step("dept_reorder");
            return {
                ok: true,
                conflict: false,
                changed: true,
                ordered_ids: [2, 1, 3],
                order_version: "v2",
            };
        });
        await mountView({ type: "list", resModel: "hr.employee", arch });
        await animationFrame();
        await contains(".o_tp_hr_dept_drag_handle[data-dept-id='2']").focus();
        await contains(".o_tp_hr_dept_drag_handle[data-dept-id='2']").press("ArrowUp");
        await animationFrame();
        expect.verifySteps(["dept_reorder"]);
        expect(
            queryAllTexts("tbody.o_tp_hr_dept_tbody").map((t) => t.split("\n")[0])
        ).toEqual(["Ban Giám đốc 1 thành viên", "Phòng Ảo 1 thành viên", "Phòng Kỹ thuật 1 thành viên"]);
    });

    test("rejected department reorder rolls back cleanly and shows inline error + retry", async () => {
        patchWithCleanup(session, {
            tp_hr_can_reorder: true,
            tp_hr_can_reorder_departments: true,
        });
        onRpc("tp_get_department_order_meta", () => ({
            can_reorder: true,
            company_id: 1,
            order_version: "v1",
            ordered_ids: [1, 2, 3],
            virtual_ids: [1],
            company_by_id: { "1": 1, "2": 1, "3": 1 },
        }));
        onRpc("tp_reorder_department", () => {
            throw makeServerError({ type: "AccessError", description: "Không có quyền sắp xếp." });
        });
        await mountView({ type: "list", resModel: "hr.employee", arch });
        await animationFrame();
        await contains(".o_tp_hr_dept_drag_handle[data-dept-id='2']").focus();
        await contains(".o_tp_hr_dept_drag_handle[data-dept-id='2']").press("ArrowUp");
        await animationFrame();
        expect(".o_list_renderer .tp_validation_summary").toHaveCount(1);
        expect(".o_tp_hr_dept_retry_bar").toHaveCount(1);
        expect(
            queryAllTexts("tbody.o_tp_hr_dept_tbody").map((t) => t.split("\n")[0])
        ).toEqual(["Phòng Ảo 1 thành viên", "Ban Giám đốc 1 thành viên", "Phòng Kỹ thuật 1 thành viên"]);
    });

    test("viewer without department reorder permission sees zero handles", async () => {
        patchWithCleanup(session, {
            tp_hr_can_reorder: false,
            tp_hr_can_reorder_departments: false,
        });
        await mountView({ type: "list", resModel: "hr.employee", arch });
        await animationFrame();
        expect(".o_tp_hr_dept_drag_handle").toHaveCount(0);
    });

    test("single department hides meaningless handle and column sort shows dept lock guidance", async () => {
        patchWithCleanup(session, {
            tp_hr_can_reorder: false,
            tp_hr_can_reorder_departments: true,
        });
        onRpc("tp_get_department_order_meta", () => ({
            can_reorder: true,
            company_id: 1,
            order_version: "v1",
            ordered_ids: [1, 2, 3],
            virtual_ids: [1],
            company_by_id: { "1": 1, "2": 1, "3": 1 },
        }));
        await mountView({
            type: "list",
            resModel: "hr.employee",
            arch,
            domain: [["department_id", "=", 1]],
        });
        await animationFrame();
        expect(".o_tp_hr_dept_drag_handle").toHaveCount(0);
        await contains("th[data-name='name']").click();
        expect(".o_tp_hr_reorder_guidance").toHaveText("Về thứ tự tùy chỉnh để sắp xếp phòng ban");
    });
});
