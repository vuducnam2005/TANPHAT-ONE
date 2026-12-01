/** @odoo-module **/
import { Component, useProps } from "@odoo/owl";

/**
 * Safe client mirror of backend `evaluate_visible_condition`.
 * Never evals arbitrary code; supports `{field, op, value}` and `{all|any: [...]}`.
 */
export function evalVisibleCondition(condition, values) {
    if (!condition) {
        return true;
    }
    let cond = condition;
    if (typeof cond === "string") {
        try {
            cond = JSON.parse(cond);
        } catch {
            return true;
        }
    }
    if (!cond || typeof cond !== "object" || Array.isArray(cond)) {
        return true;
    }
    if (Array.isArray(cond.all)) {
        return cond.all.every((c) => evalVisibleCondition(c, values));
    }
    if (Array.isArray(cond.any)) {
        return cond.any.some((c) => evalVisibleCondition(c, values));
    }
    const fkey = String(cond.field || "").trim();
    if (!fkey) {
        return true;
    }
    const op = String(cond.op || "eq").trim().toLowerCase();
    const actual = (values || {})[fkey];
    const target = cond.value;

    if (op === "truthy") {
        return Boolean(actual) && (!Array.isArray(actual) || actual.length > 0);
    }
    if (op === "falsy") {
        return !actual || (Array.isArray(actual) && actual.length === 0);
    }
    if (op === "in") {
        const list = Array.isArray(target) ? target : [target];
        if (Array.isArray(actual)) {
            return actual.some((item) => list.includes(item));
        }
        return list.includes(actual);
    }
    if (op === "ne") {
        return actual !== target;
    }
    return actual === target;
}

export function defaultCustomValues(schema, existing = {}) {
    const out = { ...(existing && typeof existing === "object" ? existing : {}) };
    for (const f of schema || []) {
        if (!f || !f.code || f.code in out) {
            continue;
        }
        if (f.field_type === "boolean") {
            out[f.code] = f.default_value === "true" || f.default_value === "1";
        } else if (f.field_type === "selection_many") {
            out[f.code] = [];
        } else {
            out[f.code] = f.default_value || "";
        }
    }
    return out;
}

export function collectCustomFieldErrors(schema, values) {
    const errors = [];
    for (const f of schema || []) {
        if (!f || !f.code || f.active === false) {
            continue;
        }
        if (!evalVisibleCondition(f.visible_condition, values)) {
            continue;
        }
        const val = (values || {})[f.code];
        const fid = `cf_${f.code}`;
        const loc = f.section_name || "Thông tin bổ sung";
        if (f.required) {
            let missing = false;
            if (f.field_type === "boolean") {
                missing = !val;
            } else if (f.field_type === "selection_many") {
                missing = !Array.isArray(val) || val.length === 0;
            } else {
                missing = val === null || val === undefined || val === "" || val === false;
            }
            if (missing) {
                errors.push({
                    id: fid,
                    label: f.label || f.code,
                    location: loc,
                    message: `Vui lòng nhập / chọn ${f.label || f.code}.`,
                });
                continue;
            }
        }
        if (val !== null && val !== undefined && val !== "") {
            if (f.field_type === "integer" && !/^-?\d+$/.test(String(val).trim())) {
                errors.push({
                    id: fid,
                    label: f.label || f.code,
                    location: loc,
                    message: `${f.label || f.code} phải là số nguyên hợp lệ.`,
                });
            } else if (f.field_type === "float" && Number.isNaN(Number(val))) {
                errors.push({
                    id: fid,
                    label: f.label || f.code,
                    location: loc,
                    message: `${f.label || f.code} phải là giá trị số hợp lệ.`,
                });
            }
        }
    }
    return errors;
}

export class TpRequestCustomFields extends Component {
    static template = "tp_request.CustomFields";
    props = useProps();

    get sections() {
        const schema = this.props.schema || [];
        const values = this.props.values || {};
        const bySection = new Map();
        for (const f of schema) {
            if (!f || !f.code || f.active === false) {
                continue;
            }
            if (!evalVisibleCondition(f.visible_condition, values)) {
                continue;
            }
            const secName = f.section_name || "Thông tin bổ sung";
            if (!bySection.has(secName)) {
                bySection.set(secName, []);
            }
            bySection.get(secName).push(f);
        }
        return Array.from(bySection.entries()).map(([name, fields]) => ({ name, fields }));
    }

    hasErr(code) {
        return Boolean(this.props.errorIds?.has?.(`cf_${code}`));
    }

    fieldValue(f) {
        const val = (this.props.values || {})[f.code];
        if (f.field_type === "boolean") {
            return Boolean(val);
        }
        if (f.field_type === "selection_many") {
            return Array.isArray(val) ? val : [];
        }
        if (f.field_type === "datetime" && typeof val === "string") {
            return val.replace(" ", "T").slice(0, 16);
        }
        return val === null || val === undefined || val === false ? "" : String(val);
    }

    onInput(f, raw) {
        let nextVal = raw;
        if (f.field_type === "datetime" && typeof raw === "string") {
            nextVal = raw ? raw.replace("T", " ") : "";
        } else if (f.field_type === "relation") {
            nextVal = raw ? Number(raw) : false;
        }
        this.props.onChange?.(f.code, nextVal);
    }

    onToggleMulti(f, optKey) {
        const cur = Array.isArray((this.props.values || {})[f.code]) ? [...this.props.values[f.code]] : [];
        const idx = cur.indexOf(optKey);
        if (idx >= 0) {
            cur.splice(idx, 1);
        } else {
            cur.push(optKey);
        }
        this.props.onChange?.(f.code, cur);
    }

    relationItems(modelName) {
        const rel = this.props.relationOptions || {};
        if (modelName === "hr.department") return rel.departments || [];
        if (modelName === "tp_safe_colleagues") return rel.colleagues || [];
        if (modelName === "project.project") return rel.projects || [];
        if (modelName === "own_equipment") return rel.my_equipment || [];
        return [];
    }
}
