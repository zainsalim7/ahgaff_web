import React, { useState } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  Modal,
  ScrollView,
  Platform,
  Dimensions,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { useAuthStore } from '../store/authStore';
import { useAuth, PERMISSIONS } from '../contexts/AuthContext';
import { getRoleLabel } from '../utils/roleLabels';
import { useAdvancedAccessContextStore } from '../store/advancedAccessContextStore';
import { useRealEnforcementStore } from '../store/realEnforcementStore';
import api, { correspondenceAPI } from '../services/api';

interface MenuItem {
  id: string;
  label: string;
  icon: string;
  path: string;
  permissions: string[]; // أي صلاحية من هذه تكفي لإظهار العنصر
  adminOnly?: boolean;
  forAll?: boolean;
  roles?: string[]; // يظهر لهذه الأدوار فقط (مثل مراجعي تبرير الغياب)
  advPermissionKeys?: string[]; // 🆕 للمستخدمين الجدد ذوي الإنفاذ الفعلي: مفاتيح صلاحيات مركز الصلاحيات المتقدم المقابلة (مطابقة دقيقة)
  advGroups?: string[]; // 🆕 بديل عام: يكفي أن يملك المستخدم أي مفتاح صلاحية متقدمة من إحدى هذه المجموعات (لعناصر مبنية على roles فقط بلا صلاحية قديمة مكافئة)
  corrMembershipOnly?: boolean; // 🆕 لا يظهر إلا لمن لديه عضوية/دور فعلي في نظام المراسلات (أو أدمن)
  category?: 'academic' | 'administrative'; // 🆕 تصنيف للعرض فقط (لا يؤثر إطلاقاً على منطق الصلاحيات أعلاه)
}

// قائمة العناصر مرتبطة بالصلاحيات
// 🔑 مبدأ ذهبي: كل عنصر مربوط فقط بصلاحياته الخاصة (الأم + الفرعية المباشرة)، بدون خلط مع صلاحيات لا تنتمي إليه
// 📋 مُصدَّرة أيضاً لتبويب "تدقيق الصلاحيات" بشاشة إدارة الأدوار (القائمة الأكمل والمرجعية لكل شاشات التطبيق)
export const MENU_ITEMS: MenuItem[] = [
  { id: 'home', label: 'الرئيسية', icon: 'home', path: '/(tabs)', permissions: [], forAll: true },
  
  { id: 'admin', label: 'الإعدادات الأساسية', icon: 'settings', path: '/(tabs)/admin', category: 'administrative', permissions: [
    PERMISSIONS.MANAGE_USERS, PERMISSIONS.MANAGE_DEPARTMENTS, PERMISSIONS.MANAGE_COURSES,
    PERMISSIONS.MANAGE_STUDENTS, PERMISSIONS.MANAGE_TEACHERS,
    PERMISSIONS.MANAGE_CURRICULUM, PERMISSIONS.MANAGE_SETTINGS, PERMISSIONS.MANAGE_ROLES,
    PERMISSIONS.SEND_NOTIFICATIONS, PERMISSIONS.MANAGE_NOTIFICATIONS,
    PERMISSIONS.MANAGE_ATTENDANCE, PERMISSIONS.MANAGE_SCHEDULE,
    PERMISSIONS.VIEW_REPORTS, PERMISSIONS.REPORT_COURSE, PERMISSIONS.REPORT_ABSENT_STUDENTS,
    PERMISSIONS.REPORT_DAILY, PERMISSIONS.REPORT_LESSON_COMPLETION
  ]},
  
  { id: 'my-lectures', label: 'محاضراتي', icon: 'calendar', path: '/(tabs)/my-lectures', category: 'academic', permissions: [], teacherOnly: true },

  // 📋 إدارة الحضور — صفحة مستقلة للموظف الإداري لتسجيل/تعديل حضور الطلاب في المحاضرات
  { id: 'manage-attendance', label: 'إدارة الحضور', icon: 'checkbox', path: '/manage-attendance', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_ATTENDANCE, 'record_attendance', 'take_attendance', 'edit_attendance', 'view_attendance'
  ]},
  
  // 📚 المقررات — صلاحيات المقررات فقط
  { id: 'courses', label: 'المقررات', icon: 'book', path: '/(tabs)/courses', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_COURSES, 'view_courses', 'add_course', 'edit_course', 'delete_course'
  ], advPermissionKeys: ['courses_ser_create_course', 'courses_ser_delete_course', 'courses_ser_get_courses', 'courses_courses_create_course', 'courses_courses_delete_course'] },

  // 🔄 ترحيل المقررات لفصل جديد — صلاحية مستقلة (الأدمن دائماً)
  { id: 'migrate-courses', label: 'ترحيل المقررات', icon: 'swap-horizontal', path: '/migrate-courses', category: 'academic', permissions: [
    'migrate_courses'
  ]},

  // 📖 الخطة الدراسية — صلاحية الخطة الدراسية (إدارة أو عرض)
  { id: 'curriculum', label: 'الخطة الدراسية', icon: 'library', path: '/curriculum', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_CURRICULUM,
    PERMISSIONS.VIEW_CURRICULUM
  ], advPermissionKeys: ['curriculum_curriculum_list_curriculum_courses', 'curriculum_curriculum_get_curriculum_by_department'] },

  // 📅 الجدول الدراسي اليومي — صلاحيات الجداول فقط (لا علاقة بالمقررات!)
  { id: 'schedule', label: 'الجدول الدراسي', icon: 'calendar-outline', path: '/schedule', category: 'academic', permissions: [
    'view_schedule', 'manage_schedule'
  ], advPermissionKeys: ['schedule_ser_get_all_schedule_lectures'] },

  // 📆 الجدول الأسبوعي — صلاحيات الجداول فقط
  { id: 'weekly-schedule', label: 'الجدول الأسبوعي', icon: 'calendar', path: '/weekly-schedule', category: 'academic', permissions: [
    'view_schedule', 'manage_schedule'
  ], advPermissionKeys: ['schedule_weekly_schedule_get_weekly_schedule'] },

  // 👨‍🎓 إدارة الطلاب
  { id: 'students', label: 'إدارة الطلاب', icon: 'people', path: '/students', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_STUDENTS, 'view_students', 'add_student', 'edit_student', 'delete_student'
  ], advPermissionKeys: ['students_ser_get_students', 'students_ser_create_student', 'students_students_get_students'] },

  // 🎓 الخريجون
  { id: 'alumni', label: 'الخريجون', icon: 'school', path: '/alumni', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_STUDENTS, 'view_students'
  ], advPermissionKeys: ['alumni_alumni_list_alumni']},

  // 📋 إدارة التسجيلات — صفحة مستقلة لتسجيل الطلاب في المقررات
  { id: 'enrollments', label: 'إدارة التسجيلات', icon: 'clipboard', path: '/manage-enrollments', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_ENROLLMENTS, 'view_enrollments', 'add_enrollment', 'delete_enrollment'
  ], advPermissionKeys: ['enrollments_ser_enroll_students', 'enrollments_ser_unenroll_student', 'enrollments_ser_get_course_enrollments'] },

  // 👨‍🏫 إدارة المعلمين
  { id: 'teachers', label: 'إدارة المعلمين', icon: 'school', path: '/manage-teachers', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_TEACHERS, 'view_teachers', 'add_teacher', 'edit_teacher', 'delete_teacher'
  ], advPermissionKeys: ['teachers_ser_get_teachers', 'teachers_teachers_get_teachers'] },

  // 📊 العبء التدريسي
  { id: 'teaching-load', label: 'جدول العبء التدريسي', icon: 'grid', path: '/teaching-load', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_TEACHING_LOAD, PERMISSIONS.VIEW_TEACHING_LOAD
  ]},
  { id: 'teaching-load-report', label: 'تقارير العبء', icon: 'analytics', path: '/teaching-load-report', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_TEACHING_LOAD, PERMISSIONS.VIEW_TEACHING_LOAD
  ]},
  { id: 'schedule-upload', label: 'رفع البرنامج الأسبوعي', icon: 'cloud-upload', path: '/schedule-upload', category: 'academic', permissions: [PERMISSIONS.MANAGE_SCHEDULE] },
  { id: 'academic-check', label: 'الفحص الأكاديمي', icon: 'medkit', path: '/academic-check', category: 'academic', permissions: [
    'view_schedule', 'manage_schedule', 'view_lectures', 'manage_lectures', 'view_teaching_load', 'manage_teaching_load', 'view_students', 'manage_students', 'view_courses', 'manage_courses'
  ]},
  { id: 'student-results', label: 'النتائج', icon: 'ribbon', path: '/student-results', category: 'academic', permissions: [
    'view_results', 'manage_results'
  ]},
  { id: 'results-center', label: 'مركز النتائج', icon: 'school', path: '/results-center', category: 'academic', permissions: [
    'rc_view', 'rc_enter_coursework', 'rc_enter_exams', 'rc_board_decisions', 'rc_approve', 'rc_manage_settings'
  ]},

  // 🏢 إدارة الأقسام
  { id: 'departments', label: 'إدارة الأقسام', icon: 'business', path: '/add-department', category: 'academic', permissions: [
    PERMISSIONS.MANAGE_DEPARTMENTS, 'view_departments', 'add_department', 'edit_department', 'delete_department'
  ], advPermissionKeys: ['academic_structure_ser_get_departments', 'academic_structure_departments_get_departments'] },

  // 👤 إدارة المستخدمين
  { id: 'users', label: 'إدارة المستخدمين', icon: 'person-add', path: '/manage-users', category: 'administrative', permissions: [
    PERMISSIONS.MANAGE_USERS, 'view_users', 'add_user', 'edit_user', 'delete_user'
  ]},
  
  { id: 'reports-divider', label: 'التقارير', icon: 'stats-chart', path: '', category: 'academic', permissions: [
    PERMISSIONS.VIEW_REPORTS, PERMISSIONS.EXPORT_REPORTS, PERMISSIONS.REPORT_STUDENT,
    PERMISSIONS.REPORT_ATTENDANCE_OVERVIEW, PERMISSIONS.REPORT_WARNINGS, PERMISSIONS.REPORT_COURSE,
    PERMISSIONS.REPORT_TEACHER_WORKLOAD
  ]},
  { id: 'absence-justifications', label: 'تبرير غياب الأساتذة 🩺', icon: 'medkit', path: '/absence-justifications', category: 'academic', permissions: [], roles: ['admin', 'dean', 'department_head'] },
  { id: 'lecture-swaps', label: 'تبادل / إنابة المحاضرات 🔁', icon: 'swap-horizontal', path: '/lecture-swaps', category: 'academic', permissions: [PERMISSIONS.MANAGE_LECTURE_SWAPS] },
  { id: 'video-production', label: 'الإنتاج المرئي 🎬', icon: 'videocam', path: '/video-production', category: 'academic', permissions: [PERMISSIONS.VP_VIEW, PERMISSIONS.VP_MANAGE_CONTRACTS, PERMISSIONS.VP_STUDIO, PERMISSIONS.VP_PAYMENTS, PERMISSIONS.VP_STUDIO_MANAGER] },
  { id: 'vp-plan', label: 'برنامج التصوير 🗓️', icon: 'calendar', path: '/vp-plan', category: 'academic', permissions: [PERMISSIONS.VP_MANAGE_PLAN] },
  { id: 'vp-studio-manager', label: 'مدير الأستوديو 🎬', icon: 'videocam', path: '/vp-studio-manager', category: 'academic', permissions: [PERMISSIONS.VP_STUDIO_MANAGER] },
  { id: 'vp-editing', label: 'المونتاج 🎞️', icon: 'film', path: '/vp-editing', category: 'academic', permissions: [PERMISSIONS.VP_EDITOR, PERMISSIONS.VP_STUDIO_MANAGER] },
  { id: 'student-requests', label: 'طلبات الطلاب', icon: 'file-tray-full', path: '/student-requests', category: 'academic', permissions: [PERMISSIONS.MANAGE_STUDENT_REQUESTS, PERMISSIONS.MANAGE_STUDENT_EXCUSES, PERMISSIONS.MANAGE_REQUEST_TYPES] },
  { id: 'attendance-locations', label: 'مواقع تحضير المحاضرات 📍', icon: 'location', path: '/attendance-locations', category: 'academic', permissions: [], roles: ['admin', 'dean', 'department_head'] },
  { id: 'reports', label: 'جميع التقارير', icon: 'document-text', path: '/reports', category: 'academic', permissions: [
    PERMISSIONS.VIEW_REPORTS, PERMISSIONS.EXPORT_REPORTS
  ]},
  { id: 'stats-center', label: 'مركز الإحصاء', icon: 'stats-chart', path: '/stats-center', category: 'academic', permissions: ['view_stats_center', 'manage_stats_center'] },
  { id: 'student-counts', label: 'إحصائية الطلبة', icon: 'people', path: '/student-counts', category: 'academic', permissions: [PERMISSIONS.VIEW_REPORTS, 'view_students', 'manage_students'] },
  { id: 'report-attendance', label: 'تقرير الحضور', icon: 'checkmark-circle', path: '/report-attendance-overview', category: 'academic', permissions: [
    PERMISSIONS.REPORT_ATTENDANCE_OVERVIEW
  ]},
  { id: 'report-student', label: 'تقرير الطالب', icon: 'person', path: '/report-student', category: 'academic', permissions: [
    PERMISSIONS.REPORT_STUDENT
  ]},
  { id: 'report-workload', label: 'نصاب التدريس', icon: 'briefcase', path: '/report-teacher-workload', category: 'academic', permissions: [
    PERMISSIONS.REPORT_TEACHER_WORKLOAD
  ], advPermissionKeys: ['reports_ser_get_teacher_workload_report'] },
  { id: 'overtime-letters', label: 'سجل خطابات الساعات الإضافية', icon: 'albums', path: '/overtime-letters', category: 'academic', permissions: [
    PERMISSIONS.REPORT_TEACHER_WORKLOAD
  ]},
  { id: 'report-warnings', label: 'الإنذارات', icon: 'warning', path: '/report-warnings', category: 'academic', permissions: [
    PERMISSIONS.REPORT_WARNINGS
  ]},
  { id: 'report-absence-summary', label: 'المحصلة النهائية للغياب', icon: 'grid', path: '/report-absence-summary', category: 'academic', permissions: [
    PERMISSIONS.REPORT_WARNINGS
  ]},
  { id: 'report-teacher-delays', label: 'تأخر المعلمين', icon: 'alarm', path: '/report-teacher-delays', category: 'academic', permissions: [
    PERMISSIONS.REPORT_TEACHER_DELAYS, PERMISSIONS.VIEW_REPORTS
  ]},
  
  { id: 'notifications', label: 'إدارة الإشعارات', icon: 'notifications', path: '/manage-notifications', category: 'administrative', permissions: [
    PERMISSIONS.SEND_NOTIFICATIONS, 'manage_notifications'
  ]},
  // 🏢 شؤون الموظفين
  { id: 'hr-divider', label: 'شؤون الموظفين', icon: 'people-circle', path: '', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_EMPLOYEES, PERMISSIONS.HR_MANAGE_ORG] },
  { id: 'hr-employees', label: 'سجل الموظفين', icon: 'id-card', path: '/hr-employees', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_EMPLOYEES], advPermissionKeys: ['hr_core_hr_list_employees'] },
  { id: 'hr-org-units', label: 'الهيكل التنظيمي', icon: 'git-network', path: '/hr-org-units', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_ORG], advPermissionKeys: ['hr_core_hr_list_org_units'] },
  { id: 'hr-leaves', label: 'إدارة الإجازات', icon: 'airplane', path: '/hr-leaves', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_LEAVES], advPermissionKeys: ['hr_leaves_hr_leaves_list_leaves'] },
  { id: 'management-dashboard', label: 'لوحة التقارير الإدارية', icon: 'bar-chart', path: '/management-dashboard', category: 'administrative', permissions: [], advPermissionKeys: ['dashboard_management_dashboard_management_dashboard_hr'] },
  { id: 'hr-attendance', label: 'الحضور الإداري', icon: 'finger-print', path: '/hr-attendance', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_ATTENDANCE], advPermissionKeys: ['hr_attendance_hr_attendance_daily_sheet'] },
  { id: 'hr-work-settings', label: 'إعدادات الدوام والفترات', icon: 'time', path: '/hr-work-settings', category: 'administrative', permissions: [PERMISSIONS.HR_MANAGE_WORK_SETTINGS], advPermissionKeys: ['hr_attendance_hr_shifts_read'] },
  { id: 'hr-leave-settings', label: 'إعدادات الإجازات', icon: 'options', path: '/hr-leave-settings', category: 'administrative', permissions: [PERMISSIONS.HR_MANAGE_LEAVE_SETTINGS], advPermissionKeys: ['hr_leaves_hr_leave_types_list_types'] },
  { id: 'hr-locations', label: 'مواقع العمل (Geofencing)', icon: 'location', path: '/hr-locations', category: 'administrative', permissions: [PERMISSIONS.HR_MANAGE_ATTENDANCE], advPermissionKeys: ['hr_attendance_hr_locations_list_locations'] },
  { id: 'hr-presence-checks', label: 'تأكيد التواجد العشوائي', icon: 'notifications', path: '/hr-presence-checks', category: 'administrative', permissions: [PERMISSIONS.HR_MANAGE_ATTENDANCE], advPermissionKeys: ['hr_attendance_hr_presence_read_settings'] },
  { id: 'hr-annual-report', label: 'التقرير السنوي HR', icon: 'stats-chart', path: '/hr-annual-report', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_EMPLOYEES], advPermissionKeys: ['hr_core_hr_reports_annual'] },
  { id: 'hr-letters', label: 'الخطابات الرسمية', icon: 'document-text', path: '/hr-letters', category: 'administrative', permissions: [], forAll: true },
  { id: 'hr-profile-requests', label: 'طلبات تعديل البيانات', icon: 'create', path: '/hr-profile-requests', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_EMPLOYEES] },
  { id: 'hr-photo-approvals', label: 'اعتماد صور البطاقات', icon: 'images', path: '/hr-photo-approvals', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_EMPLOYEES, 'hr_approve_photos'], advPermissionKeys: ['cards_hr_cards_pending_photos'] },
  { id: 'hr-card-print', label: 'طباعة بطاقات الموظفين', icon: 'print', path: '/hr-card-print', category: 'administrative', permissions: [PERMISSIONS.HR_VIEW_EMPLOYEES, PERMISSIONS.HR_MANAGE_EMPLOYEES, 'hr_print_cards'], advPermissionKeys: ['cards_hr_card_print_get_print_settings'] },
  { id: 'hr-contracts', label: 'عقود الموظفين', icon: 'document-attach', path: '/hr-contracts', category: 'administrative', permissions: [PERMISSIONS.HR_MANAGE_CONTRACTS] },
  { id: 'hr-tasks', label: 'المهام', icon: 'checkbox', path: '/hr-tasks', category: 'administrative', permissions: [], forAll: true },
  { id: 'hr-appraisals', label: 'التقييم السنوي', icon: 'star', path: '/hr-appraisals', category: 'administrative', permissions: [], forAll: true },
  { id: 'hr-my-profile', label: 'ملفي الإداري', icon: 'person-circle', path: '/hr-my-profile', category: 'administrative', permissions: [], forAll: true },
  { id: 'hr-my-contracts', label: 'عقودي ومستحقاتي', icon: 'wallet', path: '/hr-my-contracts', category: 'administrative', permissions: [], forAll: true },
  { id: 'hr-my-leaves', label: 'إجازاتي', icon: 'calendar', path: '/hr-my-leaves', category: 'administrative', permissions: [], forAll: true },

  // 📜 المراسلات الرسمية (المرحلة 1) — الصلاحيات تُقيَّم في الخادم حسب العضويات التنظيمية
  { id: 'letter-new', label: 'رسالة جديدة ⚡', icon: 'flash', path: '/letter-new', category: 'administrative', permissions: ['issue_letters', 'hr_manage_correspondence', 'hr_manage_employees'], advPermissionKeys: ['letters_letters_issue_letter'] },
  { id: 'letters', label: 'الخطابات الرسمية ✉️', icon: 'mail-open', path: '/letters', category: 'administrative', permissions: ['issue_letters', 'hr_manage_correspondence', 'hr_manage_employees'], advPermissionKeys: ['letters_letters_list_letters', 'letters_hr_letters_list_letters'] },
  { id: 'corr-divider', label: 'المراسلات الرسمية', icon: 'mail', path: '', category: 'administrative', permissions: [], forAll: true },
  { id: 'corr-quick', label: 'خطاب سريع ⚡', icon: 'flash', path: '/corr-quick', category: 'administrative', permissions: [], forAll: true },
  { id: 'corr-dashboard', label: 'لوحة المراسلات', icon: 'speedometer', path: '/corr-dashboard', category: 'administrative', permissions: [], corrMembershipOnly: true },
  { id: 'corr-list', label: 'سجل المراسلات', icon: 'documents', path: '/corr-list', category: 'administrative', permissions: [], corrMembershipOnly: true },
  { id: 'corr-templates', label: 'قوالب وترويسات الخطابات', icon: 'copy', path: '/corr-templates', category: 'administrative', permissions: [], corrMembershipOnly: true },
  { id: 'corr-positions', label: 'المناصب والأسماء', icon: 'people-circle', path: '/corr-positions', category: 'administrative', permissions: [], corrMembershipOnly: true },
  { id: 'corr-admin', label: 'إعدادات المراسلات', icon: 'construct', path: '/corr-roles', category: 'administrative', permissions: [], corrMembershipOnly: true },

  { id: 'settings-divider', label: 'الإعدادات', icon: 'settings', path: '', category: 'administrative', permissions: [PERMISSIONS.MANAGE_SETTINGS] },
  { id: 'university-calendar', label: 'التقويم الجامعي والعطل', icon: 'calendar', path: '/university-calendar', category: 'academic', permissions: ['manage_calendar'] },
  { id: 'prep-leave-periods', label: 'إجازة التحضير', icon: 'book', path: '/prep-leave-periods', category: 'academic', permissions: ['manage_prep_leave'] },
  { id: 'faculty-board', label: 'مجلس الكلية', icon: 'shield-checkmark', path: '/faculty-board', category: 'academic', permissions: ['manage_faculty_board'] },
  { id: 'result-blocks', label: 'حجب النتائج', icon: 'ban', path: '/result-blocks', category: 'academic', permissions: ['manage_result_blocks'] },
  { id: 'meetings', label: 'اجتماعات ومجالس الجامعة', icon: 'people-circle', path: '/meetings', category: 'administrative', permissions: [], councilAccessOnly: true } as any,
  { id: 'assistant-settings', label: 'مرشد الأحقاف (الذكاء الاصطناعي) 🤖', icon: 'sparkles', path: '/assistant-settings', category: 'administrative', permissions: [], roles: ['admin'] },
  { id: 'general-settings', label: 'الإعدادات العامة', icon: 'options', path: '/general-settings', category: 'administrative', permissions: ['manage_settings', 'manage_semesters', 'manage_academic_years', 'manage_institution'] },
  { id: 'app-versions', label: 'إعدادات تحديث التطبيقات', icon: 'phone-portrait', path: '/app-versions', category: 'administrative', permissions: [], adminOnly: true },
  { id: 'default-credentials', label: 'بيانات الدخول الافتراضية 🔑', icon: 'key', path: '/default-credentials', category: 'administrative', permissions: [], adminOnly: true },
  { id: 'roles', label: 'الأدوار والصلاحيات', icon: 'key', path: '/manage-roles', category: 'administrative', permissions: [PERMISSIONS.MANAGE_ROLES] },
  { id: 'activity-logs', label: 'سجلات النشاط', icon: 'list', path: '/activity-logs', category: 'administrative', permissions: ['view_activity_logs'] },
  // الأرشيف الدراسي
  { id: 'archives-divider', label: 'الأرشيف الدراسي', icon: 'archive', path: '', category: 'academic', permissions: [PERMISSIONS.VIEW_ARCHIVE] },
  { id: 'archives', label: 'الفصول المؤرشفة', icon: 'archive', path: '/archives', category: 'academic', permissions: [PERMISSIONS.VIEW_ARCHIVE] },
  { id: 'archive-search', label: 'البحث في الأرشيف', icon: 'search', path: '/archive-search', category: 'academic', permissions: [PERMISSIONS.SEARCH_ARCHIVE] },
  { id: 'trash', label: 'سلة المحذوفات', icon: 'trash', path: '/trash', category: 'administrative', permissions: ['manage_trash', 'purge_trash'] },
  { id: 'advanced-access-control', label: 'مركز الصلاحيات المتقدم 🧪', icon: 'shield-half', path: '/advanced-access-control', category: 'administrative', permissions: [], advancedAccessOnly: true } as any,
];

interface SideMenuProps {
  visible: boolean;
  onClose: () => void;
}

export const SideMenu: React.FC<SideMenuProps> = ({ visible, onClose }) => {
  const user = useAuthStore((state) => state.user);
  const userRole = user?.role || 'student';
  const { hasAnyPermission } = useAuth();
  const isAdmin = userRole === 'admin';
  const { hasAccess: hasAdvAccess, checked: advChecked, checkAccess: checkAdvAccess } = useAdvancedAccessContextStore();
  const isRealEnforced = !!user?.advanced_access_real_enforcement;
  const { permissionKeys: realEnforcedKeys, checked: realEnforcedChecked, checkAccess: checkRealEnforcedAccess } = useRealEnforcementStore();
  const [hasCorrAccess, setHasCorrAccess] = useState<boolean | null>(null);
  const [hasCouncil, setHasCouncil] = useState(false);
  React.useEffect(() => { if (user?.id) api.get('/meetings/access').then((r) => setHasCouncil(!!(r.data?.can_manage || r.data?.member))).catch(() => setHasCouncil(false)); }, [user?.id]);

  React.useEffect(() => {
    if (user?.id && hasCorrAccess === null) {
      correspondenceAPI.myAccess()
        .then(res => setHasCorrAccess(res.data?.is_super || (res.data?.grants || []).length > 0))
        .catch(() => setHasCorrAccess(false));
    }
  }, [user?.id, hasCorrAccess]);

  React.useEffect(() => {
    if (user?.id && !advChecked) checkAdvAccess();
  }, [user?.id, advChecked, checkAdvAccess]);

  React.useEffect(() => {
    if (user?.id && isRealEnforced && !realEnforcedChecked) checkRealEnforcedAccess();
  }, [user?.id, isRealEnforced, realEnforcedChecked, checkRealEnforcedAccess]);

  // فلترة العناصر حسب صلاحيات المستخدم الفردية
  const filteredItems = MENU_ITEMS.filter(item => {
    if ((item as any).advancedAccessOnly) return hasAdvAccess;
    if ((item as any).corrMembershipOnly) return isAdmin || !!hasCorrAccess;
    if ((item as any).councilAccessOnly) return hasCouncil;
    if (item.forAll) return true;
    // العناصر الخاصة بالمعلم فقط (يجب أن تُفحص قبل isAdmin لإخفائها عن الأدمن أيضاً، كالسابق)
    if ((item as any).teacherOnly && userRole !== 'teacher') return false;
    if (isAdmin) return true;

    // 🆕 مستخدم إنفاذ فعلي جديد
    if (isRealEnforced) {
      // إن كان للعنصر مفاتيح/مجموعات دقيقة مُحدَّدة يدوياً، يُعتمَد عليها حصرياً (بلا رجوع للجسر العام
      // الأوسع) — لتفادي ظهور عناصر لا يملك المستخدم صلاحياتها الحقيقية (مثل المقررات/المعلمين/الخريجين)
      if (item.advPermissionKeys || item.advGroups) {
        return !!(
          item.advPermissionKeys?.some(k => realEnforcedKeys.includes(k)) ||
          item.advGroups?.some(g => realEnforcedKeys.some(k => k.startsWith(g + '_')))
        );
      }
      // وإلا: الجسر العام عبر hasAnyPermission (الآن يفحص مجموعة واحدة دقيقة مكافئة لكل صلاحية قديمة)
      if (item.permissions.length > 0) return hasAnyPermission(item.permissions);
      return false;
    }

    if (item.roles) return item.roles.includes(userRole);
    if (item.adminOnly) return isAdmin;
    if (item.permissions.length === 0) return false;
    return hasAnyPermission(item.permissions);
  });

  const handleNavigate = (path: string) => {
    if (path) {
      onClose();
      router.push(path);
    }
  };

  const handleGoBack = () => {
    onClose();
    if (Platform.OS === 'web') {
      if (window.history.length > 1) {
        window.history.back();
      } else {
        router.replace('/');
      }
    } else {
      if (router.canGoBack()) {
        router.back();
      } else {
        router.replace('/');
      }
    }
  };

  const handleGoHome = () => {
    onClose();
    router.replace('/');
  };

  const handleLogout = () => {
    onClose();
    router.replace('/login');
  };

  return (
    <Modal
      visible={visible}
      animationType="slide"
      transparent={true}
      onRequestClose={onClose}
    >
      <View style={styles.overlay}>
        <TouchableOpacity style={styles.overlayTouch} onPress={onClose} />
        
        <View style={styles.menuContainer}>
          {/* Header */}
          <View style={styles.menuHeader}>
            <View style={styles.userInfo}>
              <View style={styles.avatar}>
                <Ionicons name="person" size={24} color="#fff" />
              </View>
              <View>
                <Text style={styles.userName}>{user?.full_name || 'مستخدم'}</Text>
                <Text style={styles.userRole}>
                  {getRoleLabel(userRole)}
                </Text>
              </View>
            </View>
            <TouchableOpacity onPress={onClose} style={styles.closeBtn}>
              <Ionicons name="close" size={24} color="#666" />
            </TouchableOpacity>
          </View>

          {/* Quick Actions */}
          <View style={styles.quickActions}>
            <TouchableOpacity style={styles.quickBtn} onPress={handleGoBack}>
              <Ionicons name="arrow-forward" size={20} color="#1565c0" />
              <Text style={styles.quickBtnText}>رجوع</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.quickBtn} onPress={handleGoHome}>
              <Ionicons name="home" size={20} color="#1565c0" />
              <Text style={styles.quickBtnText}>الرئيسية</Text>
            </TouchableOpacity>
          </View>

          {/* Menu Items */}
          <ScrollView style={styles.menuList}>
            {filteredItems.map((item) => {
              if (item.id.includes('divider')) {
                return (
                  <View key={item.id} style={styles.divider}>
                    <Text style={styles.dividerText}>{item.label}</Text>
                  </View>
                );
              }

              return (
                <TouchableOpacity
                  key={item.id}
                  style={styles.menuItem}
                  onPress={() => handleNavigate(item.path)}
                >
                  <Ionicons name={item.icon as any} size={22} color="#333" />
                  <Text style={styles.menuItemText}>{item.label}</Text>
                  <Ionicons name="chevron-back" size={18} color="#999" />
                </TouchableOpacity>
              );
            })}
          </ScrollView>

          {/* Footer */}
          <View style={styles.menuFooter}>
            {/* 📘 رابط الدليل قبل تسجيل الخروج */}
            <TouchableOpacity
              style={styles.helpBtn}
              onPress={() => handleNavigate('/help')}
              testID="side-menu-help-btn"
            >
              <Ionicons name="help-circle" size={20} color="#2962ff" />
              <Text style={styles.helpText}>دليل استخدام المنصة</Text>
              <Ionicons name="chevron-back" size={16} color="#2962ff" />
            </TouchableOpacity>
            <TouchableOpacity style={styles.logoutBtn} onPress={handleLogout}>
              <Ionicons name="log-out" size={20} color="#f44336" />
              <Text style={styles.logoutText}>تسجيل الخروج</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
};

// زر فتح القائمة
interface MenuButtonProps {
  style?: any;
}

export const MenuButton: React.FC<MenuButtonProps> = ({ style }) => {
  const [menuVisible, setMenuVisible] = useState(false);

  return (
    <>
      <TouchableOpacity 
        style={[styles.menuButton, style]} 
        onPress={() => setMenuVisible(true)}
      >
        <Ionicons name="menu" size={28} color="#fff" />
      </TouchableOpacity>
      
      <SideMenu 
        visible={menuVisible} 
        onClose={() => setMenuVisible(false)} 
      />
    </>
  );
};

// شريط التنقل السفلي
export const BottomNavBar: React.FC = () => {
  const user = useAuthStore((state) => state.user);
  const [menuVisible, setMenuVisible] = useState(false);
  const { hasAnyPermission } = useAuth();
  const canSchedule = user?.role === 'teacher' || hasAnyPermission(['view_schedule', 'manage_schedule']);

  const handleGoBack = () => {
    if (Platform.OS === 'web') {
      if (window.history.length > 1) {
        window.history.back();
      } else {
        router.replace('/');
      }
    } else {
      if (router.canGoBack()) {
        router.back();
      } else {
        router.replace('/');
      }
    }
  };

  return (
    <>
      <View style={styles.bottomNav}>
        <TouchableOpacity style={styles.navItem} onPress={handleGoBack}>
          <Ionicons name="arrow-forward" size={24} color="#666" />
          <Text style={styles.navItemText}>رجوع</Text>
        </TouchableOpacity>
        
        <TouchableOpacity style={styles.navItem} onPress={() => router.push('/')}>
          <Ionicons name="home" size={24} color="#1565c0" />
          <Text style={[styles.navItemText, { color: '#1565c0' }]}>الرئيسية</Text>
        </TouchableOpacity>
        
        {canSchedule && (
        <TouchableOpacity style={styles.navItem} onPress={() => router.push('/schedule')} testID="bottom-nav-schedule">
          <Ionicons name="calendar" size={24} color="#666" />
          <Text style={styles.navItemText}>الجدول</Text>
        </TouchableOpacity>
        )}
        
        <TouchableOpacity style={styles.navItem} onPress={() => setMenuVisible(true)}>
          <Ionicons name="menu" size={24} color="#666" />
          <Text style={styles.navItemText}>القائمة</Text>
        </TouchableOpacity>
      </View>
      
      <SideMenu 
        visible={menuVisible} 
        onClose={() => setMenuVisible(false)} 
      />
    </>
  );
};

const { width } = Dimensions.get('window');

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    flexDirection: 'row',
    backgroundColor: 'rgba(0,0,0,0.5)',
  },
  overlayTouch: {
    flex: 1,
  },
  menuContainer: {
    width: Math.min(300, width * 0.85),
    backgroundColor: '#fff',
    height: '100%',
  },
  menuHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: 20,
    paddingTop: Platform.OS === 'ios' ? 50 : 20,
    backgroundColor: '#1565c0',
  },
  userInfo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: 'rgba(255,255,255,0.2)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  userName: {
    color: '#fff',
    fontSize: 16,
    fontWeight: 'bold',
  },
  userRole: {
    color: 'rgba(255,255,255,0.8)',
    fontSize: 13,
  },
  closeBtn: {
    padding: 8,
    backgroundColor: '#fff',
    borderRadius: 20,
  },
  quickActions: {
    flexDirection: 'row',
    padding: 12,
    gap: 10,
    borderBottomWidth: 1,
    borderBottomColor: '#eee',
  },
  quickBtn: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingVertical: 10,
    backgroundColor: '#e3f2fd',
    borderRadius: 8,
  },
  quickBtnText: {
    color: '#1565c0',
    fontSize: 14,
    fontWeight: '600',
  },
  menuList: {
    flex: 1,
  },
  menuItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 14,
    paddingHorizontal: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#f0f0f0',
    gap: 12,
  },
  menuItemText: {
    flex: 1,
    fontSize: 15,
    color: '#333',
  },
  divider: {
    paddingVertical: 10,
    paddingHorizontal: 20,
    backgroundColor: '#f5f5f5',
  },
  dividerText: {
    fontSize: 13,
    fontWeight: 'bold',
    color: '#666',
  },
  menuFooter: {
    padding: 16,
    borderTopWidth: 1,
    borderTopColor: '#eee',
  },
  logoutBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    paddingVertical: 12,
    backgroundColor: '#ffebee',
    borderRadius: 8,
  },
  helpBtn: {
    flexDirection: 'row-reverse',
    alignItems: 'center',
    gap: 8,
    paddingVertical: 11,
    paddingHorizontal: 12,
    backgroundColor: '#e3f2fd',
    borderRadius: 8,
    marginBottom: 8,
  },
  helpText: {
    flex: 1,
    color: '#1565c0',
    fontSize: 14,
    fontWeight: '700',
    textAlign: 'right',
  },
  logoutText: {
    color: '#f44336',
    fontSize: 15,
    fontWeight: '600',
  },
  menuButton: {
    padding: 8,
  },
  bottomNav: {
    flexDirection: 'row',
    backgroundColor: '#fff',
    borderTopWidth: 1,
    borderTopColor: '#eee',
    paddingVertical: 8,
    paddingBottom: Platform.OS === 'ios' ? 24 : 8,
  },
  navItem: {
    flex: 1,
    alignItems: 'center',
    gap: 4,
  },
  navItemText: {
    fontSize: 11,
    color: '#666',
  },
});

export default SideMenu;
