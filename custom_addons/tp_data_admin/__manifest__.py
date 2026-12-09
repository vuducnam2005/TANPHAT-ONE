{
    'name': 'TPD Holding — Quản trị dữ liệu & Thùng rác',
    'summary': 'Thùng rác, khôi phục và xóa vĩnh viễn có kiểm soát cho Admin hệ thống (DATA-ADMIN-001)',
    'version': '20.0.1.1.0',
    'license': 'LGPL-3',
    'author': 'Tan Phat JSC',
    'depends': [
        'tp_admin_delegation',
        'tp_hr_attendance',
        'tp_request',
        'tp_personal_tools',
    ],
    'data': [
        'security/ir.access.csv',
        'views/trash_views.xml',
        'views/wizard_views.xml',
        'views/model_views.xml',
        'views/bindings.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'tp_data_admin/static/src/attendance_requests/admin_delete.js',
            'tp_data_admin/static/src/attendance_requests/admin_delete.xml',
        ],
    },
    'installable': True,
}
