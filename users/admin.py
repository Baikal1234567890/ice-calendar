from django.contrib import admin

from users.models import (
    Trainer,
    TrainingType,
    Arena,
    TrainingGroup,
    Sportsman,
    Schedule,
    TrainingResponse,
    TrainerTrainingType,
    Notification,
    GroupWeeklySchedule,
    TrainingAttendance,
    ScheduleOverride,
    School,
    Methodist,
)


class GroupWeeklyScheduleInline(admin.TabularInline):
    model = GroupWeeklySchedule
    extra = 1
    fields = ('weekday', 'start_time', 'finish_time', 'training_type', 'arena', 'trainer', 'is_active')
    ordering = ('weekday', 'start_time')


@admin.register(Trainer)
class TrainerAdmin(admin.ModelAdmin):
    list_display = ('user', 'get_avatar_url')
    search_fields = ('user__username', 'user__first_name', 'user__last_name')


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'phone', 'logo', 'is_active', 'created_at')
    search_fields = ('name', 'city')
    list_filter = ('is_active',)
    fields = ('name', 'city', 'phone', 'logo', 'is_active')


@admin.register(Methodist)
class MethodistAdmin(admin.ModelAdmin):
    list_display = ('user', 'school', 'phone')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'school__name')
    list_filter = ('school',)


@admin.register(TrainingType)
class TrainingTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'school')
    search_fields = ('name',)
    ordering = ('name',)


@admin.register(Arena)
class ArenaAdmin(admin.ModelAdmin):
    list_display = ('name', 'school')
    list_filter = ('school',)
    search_fields = ('name',)
    ordering = ('name',)


@admin.register(TrainingGroup)
class TrainingGroupAdmin(admin.ModelAdmin):
    list_display = ("title", "is_active")
    search_fields = ("title",)
    list_filter = ("is_active",)
    ordering = ("title",)


@admin.register(GroupWeeklySchedule)
class GroupWeeklyScheduleAdmin(admin.ModelAdmin):
    list_display = ('group', 'weekday', 'start_time', 'finish_time', 'training_type', 'arena', 'trainer', 'valid_from', 'valid_until', 'is_active')
    list_filter = ('group', 'weekday', 'arena', 'trainer', 'training_type', 'is_active')
    search_fields = ('group__title', 'trainer__user__last_name', 'training_type__name', 'arena__name')
    ordering = ('group', 'weekday', 'start_time')


@admin.register(TrainingAttendance)
class TrainingAttendanceAdmin(admin.ModelAdmin):
    list_display = ('date', 'weekly_schedule', 'sportsman', 'status', 'marked_by', 'updated_at')
    list_filter = ('status', 'date', 'weekly_schedule__group')
    search_fields = ('sportsman__user__last_name', 'sportsman__user__first_name', 'weekly_schedule__group__title')
    ordering = ('-date',)


@admin.register(Sportsman)
class SportsmanAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "get_email",
        "main_trainer",
        "training_group",
        "is_active",
    )
    list_filter = ("is_active", "training_group", "main_trainer")
    search_fields = ("user__username", "user__first_name", "user__last_name", "user__email")
    ordering = ("user",)

    def get_email(self, obj):
        return obj.user.email if obj.user else "—"
    get_email.short_description = "Email"


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):
    list_display = ("training_type", "arena", "start_time", "finish_time", "status", "type")
    list_filter = ("status", "type", "training_type", "arena")
    ordering = ("-start_time",)
    date_hierarchy = "start_time"
    search_fields = ("training_type__name", "group__title", "sportsman__user__username")


@admin.register(TrainingResponse)
class TrainingResponseAdmin(admin.ModelAdmin):
    list_display = ("schedule", "sportsman", "status")
    list_filter = ("status",)
    search_fields = ("sportsman__user__username", "schedule__training_type__name")
    ordering = ("schedule",)


@admin.register(TrainerTrainingType)
class TrainerTrainingTypeAdmin(admin.ModelAdmin):
    list_display = ("trainer", "training_type")
    search_fields = ("trainer__user__username", "training_type__name")
    ordering = ("trainer",)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "message", "created_at", "is_read")
    list_filter = ("is_read",)
    search_fields = ("user__username", "message")
    ordering = ("-created_at",)


@admin.register(ScheduleOverride)
class ScheduleOverrideAdmin(admin.ModelAdmin):
    list_display = ('date', 'weekly_schedule', 'action', 'replacement_trainer')
    list_filter = ('action', 'date', 'weekly_schedule__group')
    search_fields = ('weekly_schedule__group__title', 'replacement_trainer__user__last_name')
    date_hierarchy = 'date'