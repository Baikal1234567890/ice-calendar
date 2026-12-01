from datetime import datetime
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from .models import Schedule, Sportsman, GroupWeeklySchedule
from django.contrib.auth.forms import PasswordResetForm
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

class InviteSportsmenForm(forms.ModelForm):
    sportsmen = forms.ModelMultipleChoiceField(
        queryset=Sportsman.objects.filter(is_active=True).select_related('user', 'training_group'),
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'sportsman-checkbox'}),
        label='Выберите спортсменов'
    )

    class Meta:
        model = Schedule
        fields = ['training_type', 'start_time', 'finish_time', 'description']
        widgets = {
            'start_time': forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'form-control'}),
            'finish_time': forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'form-control'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'form-control', 'placeholder': 'Заметки к тренировке'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if field_name == 'sportsmen':
                continue
            if not isinstance(field.widget, forms.CheckboxSelectMultiple):
                field.widget.attrs['class'] = 'form-control'

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get('start_time')
        finish_time = cleaned_data.get('finish_time')
        sportsmen = cleaned_data.get('sportsmen')

        if not (start_time and finish_time and sportsmen):
            return cleaned_data

        if start_time >= finish_time:
            raise ValidationError('Время окончания должно быть позже времени начала.')

        req_date = start_time.date()
        req_start_t = start_time.time()
        req_finish_t = finish_time.time()
        weekday = req_date.weekday()

        for sportsman in sportsmen:
            if sportsman.training_group:
                group_clashes = GroupWeeklySchedule.objects.filter(
                    group=sportsman.training_group,
                    weekday=weekday,
                    is_active=True,
                    start_time__lt=req_finish_t,
                    finish_time__gt=req_start_t
                ).select_related('training_type')

                if group_clashes.exists():
                    clash = group_clashes.first()
                    raise ValidationError(
                        f'Накладка! У спортсмена {sportsman} в этот день уже есть занятие '
                        f'по расписанию группы: {clash.training_type.name} '
                        f'({clash.start_time.strftime("%H:%M")} — {clash.finish_time.strftime("%H:%M")}).'
                    )

            schedule_clashes = Schedule.objects.filter(
                start_time__lt=finish_time,
                finish_time__gt=start_time,
                status='scheduled'
            ).filter(
                Q(sportsman=sportsman, responses__status__in=['accepted', 'waiting']) |
                Q(group=sportsman.training_group, type='group')
            ).distinct().select_related('training_type')

            if schedule_clashes.exists():
                clash = schedule_clashes.first()
                raise ValidationError(
                    f'Накладка! У спортсмена {sportsman} уже назначена тренировка: '
                    f'{clash.training_type.name} '
                    f'({clash.start_time.strftime("%H:%M")} — {clash.finish_time.strftime("%H:%M")}).'
                )

        return cleaned_data

class CustomPasswordResetForm(PasswordResetForm):
    def send_mail(self, subject_template_name, email_template_name,
                  context, from_email, to_email, html_email_template_name=None):

        subject = render_to_string(subject_template_name, context)
        subject = "".join(subject.splitlines())  # Убираем переносы строк в теме

        body = render_to_string(email_template_name, context)

        # Создаем мультиформатное письмо (текст + HTML)
        msg = EmailMultiAlternatives(subject, body, from_email, [to_email])

        if html_email_template_name:
            html_body = render_to_string(html_email_template_name, context)
            msg.attach_alternative(html_body, "text/html")

        msg.send()