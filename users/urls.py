from django.urls import path
from django.contrib.auth import views as auth_views
from . import views
from users.views import join_trainer_by_invitation

app_name = 'users'

urlpatterns = [
    path('manifest.json', views.web_manifest, name='web_manifest'),

    path('profile/', views.profile, name='profile'),
    path('register/', views.register, name='register'),
    path('login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='users:login'), name='logout'),

    path('calendar/', views.calendar_view, name='calendar'),
    path("calendar/day/<str:day>/", views.calendar_day_view, name="calendar_day"),
    path('schedule-override/create/', views.create_schedule_override, name='create_schedule_override'),
    path('attendance/save/', views.save_lesson_attendance, name='save_lesson_attendance'),

    path('create-invitation/', views.create_invitation, name='create_invitation'),
    path('my-invitations/', views.my_invitations, name='my_invitations'),

    path('response/<int:response_id>/accept/', views.accept_schedule, name='accept_schedule'),
    path('response/<int:response_id>/decline/', views.decline_schedule, name='decline_schedule'),

    path('notifications/', views.notifications_list, name='notifications'),
    path('notifications/poll/', views.notifications_poll, name='notifications_poll'),
    path('push/subscribe/', views.push_subscribe, name='push_subscribe'),
    path('notifications/<int:notif_id>/read/', views.mark_notification_read, name='mark_notification_read'),
    path('notifications/read-all/', views.mark_all_read, name='mark_all_read'),

    path('api/sportsman-busy-slots/', views.get_sportsman_busy_slots, name='sportsman_busy_slots'),

    path('methodist/', views.methodist_dashboard, name='methodist_dashboard'),
    path('methodist/people/', views.methodist_people, name='methodist_people'),
    path('methodist/attendance/', views.methodist_attendance_report, name='methodist_attendance_report'),
    path('methodist/attendance/export/excel/', views.methodist_export_attendance_excel, name='methodist_export_attendance_excel'),
    path('methodist/schedule/add/', views.methodist_add_schedule_slot, name='methodist_add_schedule_slot'),
    path('methodist/schedule/delete/<int:slot_id>/', views.methodist_delete_schedule_slot, name='methodist_delete_schedule_slot'),

    path('methodist/invite/create/<int:group_id>/', views.create_group_invitation, name='create_group_invitation'),
    path('join/<uuid:token>/', views.join_by_invitation, name='join_by_invitation'),
    path('methodist/sportsman/remove/<int:sportsman_id>/', views.methodist_remove_sportsman, name='methodist_remove_sportsman'),

    path('methodist/schedule/clear/<int:group_id>/', views.methodist_clear_group_schedule, name='methodist_clear_group_schedule'),
    path('methodist/sportsman/transfer/<int:sportsman_id>/', views.methodist_transfer_sportsman, name='methodist_transfer_sportsman'),
    path('methodist/schedule/export/excel/', views.methodist_export_schedule_excel, name='methodist_export_schedule_excel'),

    path('join-trainer/<uuid:token>/', join_trainer_by_invitation, name='join_trainer_by_invitation'),
    path('methodist/trainer/remove/<int:trainer_id>/', views.methodist_remove_trainer, name='methodist_remove_trainer'),
]
