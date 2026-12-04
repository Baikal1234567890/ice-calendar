from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import uuid


def user_avatar_path(instance, filename):
    user_id = instance.user.id if instance.user and instance.user.id else 'unknown'
    timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    return f'avatars/user_{user_id}/{timestamp}_{filename}'


class School(models.Model):
    name = models.CharField(max_length=255, verbose_name="Название спортивной школы")
    short_name = models.CharField(max_length=100, blank=True, null=True, verbose_name="Краткое название")
    city = models.CharField(max_length=100, blank=True, null=True, verbose_name="Город")
    address = models.CharField(max_length=255, blank=True, null=True, verbose_name="Адрес")
    phone = models.CharField(max_length=30, blank=True, null=True, verbose_name="Контактный телефон")
    is_active = models.BooleanField(default=True, verbose_name="Активна")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата добавления")
    logo = models.ImageField(upload_to='school_logos/', blank=True, null=True, verbose_name="Логотип школы")

    class Meta:
        verbose_name = "Спортивная школа"
        verbose_name_plural = "Спортивные школы"

    def __str__(self):
        return self.name


class Methodist(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='methodist', verbose_name="Пользователь")
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='methodists', verbose_name="Спортивная школа")
    phone = models.CharField(max_length=30, blank=True, null=True, verbose_name="Телефон")

    class Meta:
        verbose_name = "Методист"
        verbose_name_plural = "Методисты"

    def __str__(self):
        full_name = self.user.get_full_name() or self.user.username
        return f"{full_name} (Методист - {self.school.name})"


class Trainer(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True, verbose_name="Пользователь")
    avatar = models.ImageField(upload_to=user_avatar_path, null=True, blank=True, verbose_name="Аватар")
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='trainers', verbose_name="Спортивная школа")
    groups = models.ManyToManyField('TrainingGroup', related_name='assigned_trainers', blank=True, verbose_name="Учебные группы")

    def __str__(self):
        return f"Тренер {self.user.get_full_name() if self.user else 'Без пользователя'}"

    def get_avatar_url(self):
        return self.avatar.url if self.avatar else "/static/images/default_avatar.png"

    class Meta:
        verbose_name = "тренер"
        verbose_name_plural = "тренеры"


class TrainingType(models.Model):
    name = models.CharField(max_length=128, verbose_name='Название')
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='training_types', verbose_name="Спортивная школа")

    class Meta:
        verbose_name = 'тип тренировки'
        verbose_name_plural = 'типы тренировок'

    def __str__(self):
        return self.name


class Arena(models.Model):
    name = models.CharField(max_length=128, verbose_name='Название арены / зала')
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='arenas', verbose_name="Спортивная школа")

    class Meta:
        verbose_name = 'арена'
        verbose_name_plural = 'арены'
        ordering = ['name']

    def __str__(self):
        return self.name


class TrainingGroup(models.Model):
    title = models.CharField(max_length=100, verbose_name="Название группы")
    is_active = models.BooleanField(default=True, verbose_name="Активна")
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='groups', verbose_name="Спортивная школа")

    class Meta:
        verbose_name = "тренировочная группа"
        verbose_name_plural = "тренировочные группы"
        ordering = ["title"]

    def __str__(self):
        return self.title


class Sportsman(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True, verbose_name="Пользователь")
    avatar = models.ImageField(upload_to=user_avatar_path, null=True, blank=True, verbose_name="Аватар")
    birth_date = models.DateField(verbose_name='Дата рождения')
    is_active = models.BooleanField(default=True, verbose_name='Активен')
    main_trainer = models.ForeignKey('Trainer', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Основной тренер', related_name='sportsmen')
    razryad = models.CharField(max_length=128, verbose_name='Разряд', blank=True, null=True)
    training_group = models.ForeignKey('TrainingGroup', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Тренировочная группа')
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='sportsmen', verbose_name="Спортивная школа")
    phone = models.CharField(max_length=30, blank=True, null=True, verbose_name="Телефон для связи")
    parent_name = models.CharField(max_length=150, blank=True, null=True, verbose_name="ФИО родителя")

    class Meta:
        verbose_name = 'спортсмен'
        verbose_name_plural = 'спортсмены'

    def __str__(self):
        return f"{self.user.get_full_name() if self.user else '— Без пользователя —'}"

    def get_avatar_url(self):
        return self.avatar.url if self.avatar else "/static/images/default_avatar.png"


class Schedule(models.Model):
    STATUS_CHOICES = [
        ('scheduled', 'Запланирована'),
        ('completed', 'Завершена'),
        ('cancelled', 'Отменена'),
    ]
    TYPE_CHOICES = [
        ('individual', 'Индивидуальная'),
        ('group', 'Групповая'),
    ]

    training_type = models.ForeignKey('TrainingType', on_delete=models.CASCADE, verbose_name='Тип тренировки')
    arena = models.ForeignKey('Arena', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Арена')
    custom_arena = models.CharField(max_length=255, blank=True, null=True, verbose_name='Разовая арена / адрес')
    start_time = models.DateTimeField(verbose_name='Время начала')
    finish_time = models.DateTimeField(verbose_name='Время окончания')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='scheduled', verbose_name='Статус')
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, verbose_name='Тип занятия')
    sportsman = models.ForeignKey('Sportsman', on_delete=models.CASCADE, null=True, blank=True, verbose_name='Спортсмен')
    group = models.ForeignKey('TrainingGroup', on_delete=models.CASCADE, null=True, blank=True, verbose_name='Группа')
    description = models.TextField(blank=True, verbose_name='Описание')
    trainer = models.ForeignKey('Trainer', on_delete=models.CASCADE, verbose_name="Тренер")

    class Meta:
        verbose_name = 'расписание'
        verbose_name_plural = 'расписания'

    def get_arena_display(self):
        if self.custom_arena and self.custom_arena.strip():
            return self.custom_arena.strip()
        return self.arena.name if self.arena else ''

    def __str__(self):
        return f"{self.training_type} — {self.start_time:%d.%m.%Y %H:%M}"

    def is_accepted_by_sportsman(self, sportsman):
        if self.type == 'group':
            return True
        elif self.type == 'individual' and self.sportsman == sportsman:
            response = self.responses.filter(sportsman=sportsman).first()
            return response and response.status == 'accepted'
        return False

    def is_declined_by_sportsman(self, sportsman):
        if self.type == 'group':
            return False
        elif self.type == 'individual' and self.sportsman == sportsman:
            response = self.responses.filter(sportsman=sportsman).first()
            return response and response.status == 'declined'
        return False

    def is_visible_for_sportsman(self, sportsman):
        if self.type == 'group':
            return self.group == sportsman.training_group
        elif self.type == 'individual':
            return (self.sportsman == sportsman and
                    self.is_accepted_by_sportsman(sportsman))
        return False


class TrainingResponse(models.Model):
    STATUS_CHOICES = [
        ('waiting', 'Ожидает ответа'),
        ('accepted', 'Принял'),
        ('declined', 'Отклонил'),
    ]
    schedule = models.ForeignKey('Schedule', on_delete=models.CASCADE, related_name='responses', verbose_name='Тренировка')
    sportsman = models.ForeignKey('Sportsman', on_delete=models.CASCADE, related_name='responses', verbose_name='Спортсмен')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='waiting', verbose_name='Статус')

    class Meta:
        verbose_name = 'ответ спортсмена'
        verbose_name_plural = 'ответы спортсменов'
        unique_together = ('schedule', 'sportsman')

    def __str__(self):
        return f"{self.sportsman} → {self.schedule} ({self.get_status_display()})"


class TrainerTrainingType(models.Model):
    trainer = models.ForeignKey('Trainer', on_delete=models.CASCADE, verbose_name='Тренер')
    training_type = models.ForeignKey('TrainingType', on_delete=models.CASCADE, verbose_name='Тип тренировки')

    class Meta:
        verbose_name = 'тип тренировки тренера'
        verbose_name_plural = 'типы тренировок тренеров'
        unique_together = ['trainer', 'training_type']

    def __str__(self):
        return f"{self.trainer} - {self.training_type}"


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    message = models.CharField(max_length=255, verbose_name="Сообщение")
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False, verbose_name='Прочитано')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'уведомление'
        verbose_name_plural = 'уведомления'

    def __str__(self):
        return f"Уведомление для {self.user.username}: {self.message[:40]}"


class GroupWeeklySchedule(models.Model):
    WEEKDAYS = [
        (0, 'Понедельник'),
        (1, 'Вторник'),
        (2, 'Среда'),
        (3, 'Четверг'),
        (4, 'Пятница'),
        (5, 'Суббота'),
        (6, 'Воскресенье'),
    ]

    valid_from = models.DateField(
        default=timezone.now,
        verbose_name="Действует с"
    )
    valid_until = models.DateField(
        null=True,
        blank=True,
        verbose_name="Действует по (необязательно)"
    )

    group = models.ForeignKey(
        'TrainingGroup',
        on_delete=models.CASCADE,
        related_name='weekly_schedules',
        verbose_name='Группа'
    )
    weekday = models.PositiveSmallIntegerField(
        choices=WEEKDAYS,
        verbose_name='День недели'
    )
    start_time = models.TimeField(verbose_name='Время начала')
    finish_time = models.TimeField(verbose_name='Время окончания')
    training_type = models.ForeignKey(
        'TrainingType',
        on_delete=models.CASCADE,
        verbose_name='Тип тренировки'
    )
    arena = models.ForeignKey(
        'Arena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='weekly_schedules',
        verbose_name='Арена'
    )
    custom_arena = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name='Разовая арена / адрес'
    )
    trainer = models.ForeignKey(
        'Trainer',
        on_delete=models.CASCADE,
        verbose_name='Основной тренер',
        related_name='weekly_schedules'
    )
    trainers = models.ManyToManyField(
        'Trainer',
        blank=True,
        related_name='co_weekly_schedules',
        verbose_name='Назначенные тренеры'
    )
    description = models.TextField(blank=True, verbose_name='Описание / Заметки')
    is_active = models.BooleanField(default=True, verbose_name='Активно')

    class Meta:
        verbose_name = 'регулярное занятие группы'
        verbose_name_plural = 'регулярные занятия групп (школьное расписание)'
        ordering = ['group', 'weekday', 'start_time']

    def get_arena_display(self):
        if self.custom_arena and self.custom_arena.strip():
            return self.custom_arena.strip()
        return self.arena.name if self.arena else ''

    def get_all_trainers(self):
        result = []
        if self.trainer_id:
            result.append(self.trainer)
        for tr in self.trainers.all():
            if tr.id not in [item.id for item in result]:
                result.append(tr)
        return result

    def __str__(self):
        return f"{self.group.title} | {self.get_weekday_display()} | {self.start_time.strftime('%H:%M')} - {self.finish_time.strftime('%H:%M')} ({self.training_type})"


class TrainingAttendance(models.Model):
    STATUS_CHOICES = [
        ('present', 'Был'),
        ('absent', 'Не был'),
        ('excused', 'Уважительная причина'),
    ]

    weekly_schedule = models.ForeignKey(
        'GroupWeeklySchedule',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attendances',
        verbose_name='Регулярное занятие'
    )
    schedule = models.ForeignKey(
        'Schedule',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attendances',
        verbose_name='Разовое занятие'
    )
    date = models.DateField(verbose_name='Дата урока')
    sportsman = models.ForeignKey(
        'Sportsman',
        on_delete=models.CASCADE,
        related_name='attendances',
        verbose_name='Спортсмен'
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='present',
        verbose_name='Статус посещения'
    )
    marked_by = models.ForeignKey(
        'Trainer',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='marked_attendances',
        verbose_name='Отметил тренер'
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлено')

    class Meta:
        verbose_name = 'посещаемость занятия'
        verbose_name_plural = 'посещаемость занятий'
        unique_together = ('weekly_schedule', 'date', 'sportsman')

    def __str__(self):
        return f"{self.sportsman} — {self.date} ({self.get_status_display()})"


class ScheduleOverride(models.Model):
    OVERRIDE_CHOICES = [
        ('cancelled', 'Отмена занятия'),
        ('replacement', 'Замена тренера'),
    ]

    weekly_schedule = models.ForeignKey(
        'GroupWeeklySchedule',
        on_delete=models.CASCADE,
        related_name='overrides',
        verbose_name='Регулярный урок'
    )
    date = models.DateField(verbose_name='Дата исключения')
    action = models.CharField(
        max_length=20,
        choices=OVERRIDE_CHOICES,
        default='cancelled',
        verbose_name='Тип изменения'
    )
    replacement_trainer = models.ForeignKey(
        'Trainer',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='replacement_schedules',
        verbose_name='Замещающий тренер'
    )

    class Meta:
        verbose_name = 'исключение из расписания (отмена/замена)'
        verbose_name_plural = 'исключения из расписания'
        unique_together = ('weekly_schedule', 'date')

    def __str__(self):
        if self.action == 'cancelled':
            return f"ОТМЕНА: {self.weekly_schedule.group.title} на {self.date}"
        return f"ЗАМЕНА: {self.weekly_schedule.group.title} на {self.date} -> {self.replacement_trainer}"

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        old_replacement = None
        if not is_new:
            orig = ScheduleOverride.objects.filter(pk=self.pk).first()
            if orig:
                old_replacement = orig.replacement_trainer

        super().save(*args, **kwargs)

        group = self.weekly_schedule.group
        sportsmen = Sportsman.objects.filter(
            training_group=group,
            is_active=True
        ).select_related('user')

        formatted_date = self.date.strftime("%d.%m.%Y")
        start_t = self.weekly_schedule.start_time.strftime("%H:%M")
        lesson_name = self.weekly_schedule.training_type.name
        orig_trainer_name = (
            self.weekly_schedule.trainer.user.get_full_name() or
            self.weekly_schedule.trainer.user.username
        )

        notifications = []

        if self.action == 'cancelled':
            for sp in sportsmen:
                notifications.append(Notification(
                    user=sp.user,
                    message=f'Внимание! Занятие "{lesson_name}" на {formatted_date} в {start_t} отменено.'
                ))
        elif self.action == 'replacement' and self.replacement_trainer:
            new_trainer_name = (
                self.replacement_trainer.user.get_full_name() or
                self.replacement_trainer.user.username
            )
            for sp in sportsmen:
                notifications.append(Notification(
                    user=sp.user,
                    message=f'Замена тренера! Занятие "{lesson_name}" {formatted_date} в {start_t} проведет {new_trainer_name}.'
                ))
            if is_new or (old_replacement != self.replacement_trainer):
                notifications.append(Notification(
                    user=self.replacement_trainer.user,
                    message=f'Вам назначена замена! {formatted_date} в {start_t} занятие группы "{group.title}" ({lesson_name}) вместо тренера {orig_trainer_name}.'
                ))

        if notifications:
            Notification.objects.bulk_create(notifications)
            from .push import send_push_for_notifications
            send_push_for_notifications(notifications)

    def delete(self, *args, **kwargs):
        group = self.weekly_schedule.group
        formatted_date = self.date.strftime("%d.%m.%Y")
        start_t = self.weekly_schedule.start_time.strftime("%H:%M")
        lesson_name = self.weekly_schedule.training_type.name
        original_trainer = self.weekly_schedule.trainer
        orig_trainer_name = (
            original_trainer.user.get_full_name() or
            original_trainer.user.username
        )

        notifications = [
            Notification(
                user=original_trainer.user,
                message=f'Замена снята: занятие группы "{group.title}" на {formatted_date} в {start_t} снова закреплено за вами.'
            )
        ]

        sportsmen = Sportsman.objects.filter(
            training_group=group,
            is_active=True
        ).select_related('user')
        for sp in sportsmen:
            notifications.append(Notification(
                user=sp.user,
                message=f'Замена снята: занятие "{lesson_name}" на {formatted_date} в {start_t} проведет постоянный тренер {orig_trainer_name}.'
            ))

        Notification.objects.bulk_create(notifications)
        from .push import send_push_for_notifications
        send_push_for_notifications(notifications)
        super().delete(*args, **kwargs)


class GroupInvitation(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Токен")
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='invitations', verbose_name="Школа")
    group = models.ForeignKey(TrainingGroup, on_delete=models.CASCADE, related_name='invitations', verbose_name="Группа")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name="Кто создал")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата создания")
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name="Действует до")
    is_active = models.BooleanField(default=True, verbose_name="Активна")

    class Meta:
        verbose_name = "Приглашение в группу"
        verbose_name_plural = "Приглашения в группы"

    def is_valid(self):
        if not self.is_active:
            return False
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        return True

    def __str__(self):
        return f"Инвайт в {self.group.title} ({self.school.name})"


class TrainerInvitation(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Токен")
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='trainer_invitations', verbose_name="Школа")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name="Кто создал")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата создания")
    is_active = models.BooleanField(default=True, verbose_name="Активна")

    class Meta:
        verbose_name = "Приглашение тренера"
        verbose_name_plural = "Приглашения тренеров"

    def __str__(self):
        return f"Инвайт тренера в {self.school.name}"

class PushSubscription(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='push_subscriptions',
        verbose_name='Пользователь'
    )
    endpoint = models.URLField(max_length=500, unique=True, verbose_name='Endpoint')
    p256dh = models.CharField(max_length=255, verbose_name='Ключ p256dh')
    auth = models.CharField(max_length=255, verbose_name='Ключ auth')
    user_agent = models.CharField(max_length=255, blank=True, verbose_name='Устройство / браузер')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлено')

    class Meta:
        verbose_name = 'push-подписка'
        verbose_name_plural = 'push-подписки'

    def __str__(self):
        return f"Push {self.user.username} ({self.endpoint[:40]}...)"

from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=Notification)
def _notification_post_save_push(sender, instance, created, **kwargs):
    if created:
        try:
            from .push import send_push_for_notification
            send_push_for_notification(instance)
        except Exception:
            pass

from django.db.models.signals import pre_save


@receiver(pre_save, sender=TrainingResponse)
def _training_response_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = TrainingResponse.objects.filter(pk=instance.pk).only('status').first()
        instance._old_status = old.status if old else None
    else:
        instance._old_status = None


@receiver(post_save, sender=TrainingResponse)
def _training_response_post_save(sender, instance, created, **kwargs):
    old_status = getattr(instance, '_old_status', None)
    if instance.status == old_status:
        return
    if instance.status not in ('accepted', 'declined'):
        return

    schedule = instance.schedule
    trainer = getattr(schedule, 'trainer', None)
    trainer_user = getattr(trainer, 'user', None)
    if not trainer_user:
        return

    sp_user = getattr(instance.sportsman, 'user', None)
    sp_name = (sp_user.get_full_name() or sp_user.username) if sp_user else 'Спортсмен'
    start_str = schedule.start_time.strftime('%d.%m.%Y в %H:%M')
    lesson_name = schedule.training_type.name

    if instance.status == 'accepted':
        msg = f'Спортсмен {sp_name} принял(а) индивидуальную тренировку «{lesson_name}» на {start_str}.'
    else:
        msg = f'Спортсмен {sp_name} отклонил(а) индивидуальную тренировку «{lesson_name}» на {start_str}.'

    Notification.objects.create(user=trainer_user, message=msg)
