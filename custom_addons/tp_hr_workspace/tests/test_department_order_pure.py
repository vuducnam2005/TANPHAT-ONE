"""Pure source-level unit tests for department ordering (no Odoo registry or DB writes)."""
import ast
import hashlib
import unittest
from pathlib import Path
from types import SimpleNamespace

SOURCE = Path(__file__).resolve().parents[1] / 'models' / 'department_order.py'
tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
namespace = {
    'hashlib': hashlib,
    'AccessError': PermissionError,
    'ValidationError': ValueError,
    'SUPERUSER_ID': 1,
    'ADVISORY_LOCK_NS_DEPT_ORDER': 761102,
}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in {
        'parse_positive_id',
        'compute_department_order_version',
        'compute_reordered_department_list',
    }:
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), namespace)
    if isinstance(node, ast.ClassDef) and node.name == 'HrDepartmentOrder':
        for method in node.body:
            if isinstance(method, ast.FunctionDef) and method.name in {
                '_tp_can_reorder_departments',
                '_tp_lock_department_order',
            }:
                method.decorator_list = []
                exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), 'exec'), namespace)

reorder = namespace['compute_reordered_department_list']
compute_version = namespace['compute_department_order_version']
parse_id = namespace['parse_positive_id']


class DepartmentOrderPureTests(unittest.TestCase):
    def test_first_last_adjacent_and_hidden_department_preservation(self):
        # Move first to middle / last, last to first, swap adjacent
        self.assertEqual(reorder([10, 20, 30, 40], 10, after_id=20, before_id=30), [20, 10, 30, 40])
        self.assertEqual(reorder([10, 20, 30, 40], 10, after_id=40), [20, 30, 40, 10])
        self.assertEqual(reorder([10, 20, 30, 40], 40, before_id=10), [40, 10, 20, 30])
        self.assertEqual(reorder([10, 20, 30, 40], 20, before_id=10), [20, 10, 30, 40])

        # Empty or filtered-out departments (11, 13) sit between visible groups [10, 12, 14]
        full = [10, 11, 12, 13, 14]
        # Drag 14 between 10 and 12 (upward) -> right before 12, preserving 11 after 10
        self.assertEqual(reorder(full, 14, after_id=10, before_id=12), [10, 11, 14, 12, 13])
        # Drag 10 between 12 and 14 (downward) -> right after 12, preserving 13 before 14
        self.assertEqual(reorder(full, 10, after_id=12, before_id=14), [11, 12, 10, 13, 14])
        # No-op drop between visible neighbors preserves hidden departments untouched
        self.assertEqual(reorder(full, 12, after_id=10, before_id=14), full)

    def test_invalid_or_inverted_anchors_rejected(self):
        for args in (
            {},
            {'before_id': 99},
            {'after_id': 99},
            {'before_id': 20},
            {'after_id': 20},
            {'after_id': 30, 'before_id': 10},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                reorder([10, 20, 30, 40], 20, **args)
        with self.assertRaises(ValueError):
            reorder([10, 20], 99, before_id=10)

    def test_version_digest_sensitivity(self):
        v1 = compute_version([(10, 10), (20, 20)])
        v2 = compute_version([(10, 10), (20, 30)])
        v3 = compute_version([(20, 10), (10, 20)])
        self.assertEqual(len(v1), 16)
        self.assertNotEqual(v1, v2)
        self.assertNotEqual(v1, v3)

    def test_parse_positive_id_boundaries(self):
        for invalid in (True, False, -1, 0, '0', 1.2, '1.0', '01', [], {}, 'bad'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_id(invalid, 'Phòng ban')
        self.assertEqual(parse_id(' 12 ', 'Phòng ban'), 12)
        self.assertEqual(parse_id(42, 'Phòng ban'), 42)
        self.assertIsNone(parse_id(False, 'Phòng ban', allow_empty=True))
        self.assertIsNone(parse_id(None, 'Phòng ban', allow_empty=True))

    def test_lock_always_includes_shared_zero_and_sorted_companies(self):
        calls = []
        fake = SimpleNamespace(env=SimpleNamespace(cr=SimpleNamespace(execute=lambda *args: calls.append(args))))
        namespace['_tp_lock_department_order'](fake, [3, 1, 3, False])
        self.assertEqual(calls, [
            ('SELECT pg_advisory_xact_lock(%s, %s)', (761102, 0)),
            ('SELECT pg_advisory_xact_lock(%s, %s)', (761102, 1)),
            ('UPDATE res_company SET id = id WHERE id = %s', (1,)),
            ('SELECT pg_advisory_xact_lock(%s, %s)', (761102, 3)),
            ('UPDATE res_company SET id = id WHERE id = %s', (3,)),
        ])

    def test_capability_checks_admin_hr_and_write_acl(self):
        for groups, tp_sys, tp_admin, can_write, active, share, expected in [
            (set(), False, False, True, True, False, False),
            ({'hr.group_hr_user'}, False, False, False, True, False, False),
            ({'hr.group_hr_user'}, False, False, True, True, False, True),
            ({'tp_core.group_manager'}, False, False, True, True, False, True),
            ({'base.group_system'}, False, False, True, True, False, True),
            (set(), True, False, True, True, False, True),
            (set(), False, True, True, True, False, True),
            ({'hr.group_hr_user'}, False, False, True, False, False, False),
            ({'hr.group_hr_user'}, False, False, True, True, True, False),
        ]:
            user = SimpleNamespace(
                active=active,
                share=share,
                has_group=lambda group, g=groups: group in g,
                _tp_is_system_admin=lambda flag=tp_sys: flag,
                _tp_is_granted_admin=lambda flag=tp_admin: flag,
            )

            class Env:
                su = False
                uid = 99

                def __getitem__(self, model):
                    return SimpleNamespace(has_access=lambda mode, ok=can_write: ok)

            env = Env()
            env.user = user
            self.assertEqual(
                namespace['_tp_can_reorder_departments'](SimpleNamespace(env=env)),
                expected,
            )


if __name__ == '__main__':
    unittest.main()
