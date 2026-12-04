import calendar
from django.urls import reverse
from django.utils.formats import date_format
from datetime import date, datetime, timedelta, time
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.forms import UserCreationForm
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import login, authenticate
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Q
from django.utils.timezone import now, make_aware
from django.http import Http404, JsonResponse
from django.contrib.auth.models import User
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from django.http import HttpResponse

from .models import (
    Schedule, TrainingResponse, Notification, Sportsman, Trainer,
    GroupWeeklySchedule, TrainingAttendance, ScheduleOverride, Methodist, School,
    TrainingGroup, TrainingType, Arena, GroupInvitation, TrainerInvitation,
)
from .forms import InviteSportsmenForm


def web_manifest(request):
    school = None
    if request.user.is_authenticated:
        if hasattr(request.user, 'methodist') and request.user.methodist.school:
            school = request.user.methodist.school
        elif hasattr(request.user, 'trainer') and request.user.trainer.school:
            school = request.user.trainer.school
        elif hasattr(request.user, 'sportsman') and request.user.sportsman.school:
            school = request.user.sportsman.school

    if not school:
        school = School.objects.filter(is_active=True).order_by('id').first()

    app_name = "NAVKA"
    short_name = "NAVKA"
    icon_url = school.logo.url if (school and school.logo) else "/static/images/app_icon_dark.png"

    data = {
        "name": "NAVKA",
        "short_name": "NAVKA",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#0F1115",
        "theme_color": "#1A1D26",
        "icons": [
            {
                "src": icon_url,
                "sizes": "192x192",
                "type": "image/png"
            },
            {
                "src": icon_url,
                "sizes": "512x512",
                "type": "image/png"
            }
        ]
    }
    return JsonResponse(data, content_type="application/manifest+json")


def is_trainer(user):
    return hasattr(user, 'trainer')


def is_methodist(user):
    return user.is_authenticated and hasattr(user, 'methodist')


def _format_trainer_name(trainer_obj):
    if not trainer_obj or not trainer_obj.user:
        return ''
    return trainer_obj.user.get_full_name() or trainer_obj.user.username


def _get_arena_name(obj):
    if not obj:
        return ''
    custom = getattr(obj, 'custom_arena', None)
    if custom and custom.strip():
        return custom.strip()
    arena = getattr(obj, 'arena', None)
    return arena.name if arena else ''


def _is_custom_arena(obj):
    if not obj:
        return False
    custom = getattr(obj, 'custom_arena', None)
    return bool(custom and custom.strip())


def _get_rule_trainers(rule):
    trainers_list = []
    if rule.trainer_id and rule.trainer:
        trainers_list.append(rule.trainer)
    if hasattr(rule, 'trainers'):
        for tr in rule.trainers.all():
            if tr.id not in [t.id for t in trainers_list]:
                trainers_list.append(tr)
    return trainers_list


def _times_overlap(start_a, end_a, start_b, end_b):
    return start_a < end_b and end_a > start_b


def _dates_overlap(start_a, end_a, start_b, end_b):
    eff_end_a = end_a or date.max
    eff_end_b = end_b or date.max
    return start_a <= eff_end_b and eff_end_a >= start_b


def _find_trainer_schedule_conflict(trainer, weekday, start_time, finish_time, valid_from, valid_until):
    weekly_rules = GroupWeeklySchedule.objects.filter(
        Q(trainer=trainer) | Q(trainers=trainer),
        weekday=weekday,
        is_active=True
    ).distinct().select_related('group', 'training_type')

    for rule in weekly_rules:
        if not _dates_overlap(valid_from, valid_until, rule.valid_from, rule.valid_until):
            continue
        if _times_overlap(start_time, finish_time, rule.start_time, rule.finish_time):
            t_name = _format_trainer_name(trainer)
            slot_time = f"{rule.start_time.strftime('%H:%M')}—{rule.finish_time.strftime('%H:%M')}"
            return (
                f"Тренер {t_name} уже занят в это время ({slot_time}): "
                f"группа «{rule.group.title}», {rule.training_type.name}."
            )

    one_off_schedules = Schedule.objects.filter(
        trainer=trainer,
        status='scheduled'
    ).select_related('training_type', 'group', 'sportsman__user')

    for sched in one_off_schedules:
        local_start = timezone.localtime(sched.start_time)
        local_finish = timezone.localtime(sched.finish_time)
        sched_date = local_start.date()
        if sched_date.weekday() != weekday:
            continue
        if valid_from <= sched_date <= (valid_until or date.max):
            if _times_overlap(start_time, finish_time, local_start.time(), local_finish.time()):
                t_name = _format_trainer_name(trainer)
                slot_time = f"{local_start.strftime('%H:%M')}—{local_finish.strftime('%H:%M')}"
                target_label = (
                    f"группа «{sched.group.title}»"
                    if sched.type == 'group' and sched.group
                    else (sched.sportsman.user.get_full_name() or sched.sportsman.user.username if sched.sportsman and sched.sportsman.user else "индивидуальное занятие")
                )
                return (
                    f"Тренер {t_name} уже занят {sched_date.strftime('%d.%m.%Y')} в {slot_time}: "
                    f"{sched.training_type.name} ({target_label})."
                )

    return None


def _week_bounds(target_date):
    start_of_week = target_date - timedelta(days=target_date.weekday())
    end_of_week = start_of_week + timedelta(days=6)
    return start_of_week, end_of_week


def _get_or_create_permanent_group_invitation(school, group, user):
    invitation = GroupInvitation.objects.filter(
        school=school,
        group=group,
        is_active=True
    ).order_by('-created_at').first()

    if invitation and invitation.expires_at is not None:
        invitation.expires_at = None
        invitation.save(update_fields=['expires_at'])

    if not invitation:
        invitation = GroupInvitation.objects.create(
            school=school,
            group=group,
            created_by=user,
            expires_at=None,
            is_active=True,
        )

    return invitation


def _ensure_all_groups_permanent_invitations(school, groups, user):
    invitations_by_group = {}
    for g in groups:
        invitations_by_group[g.id] = _get_or_create_permanent_group_invitation(school, g, user)
    return invitations_by_group


def register(request):
    ctx = {}
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        email = (request.POST.get('email') or '').strip()
        birth_date_raw = (request.POST.get('birth_date') or '').strip()
        phone = (request.POST.get('phone') or '').strip()
        parent_name = (request.POST.get('parent_name') or '').strip()
        razryad = (request.POST.get('razryad') or '').strip()
        avatar_file = request.FILES.get('avatar')

        ctx = {
            'first_name': first_name,
            'last_name': last_name,
            'email': email,
            'birth_date': birth_date_raw,
            'phone': phone,
            'parent_name': parent_name,
            'razryad': razryad,
        }

        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)
                user.first_name = first_name
                user.last_name = last_name
                user.email = email
                user.save()

                parsed_birth_date = date(2010, 1, 1)
                if birth_date_raw:
                    try:
                        parsed_birth_date = datetime.strptime(birth_date_raw, '%Y-%m-%d').date()
                    except ValueError:
                        parsed_birth_date = date(2010, 1, 1)

                default_school = School.objects.filter(is_active=True).order_by('id').first()
                Sportsman.objects.create(
                    user=user,
                    school=default_school,
                    birth_date=parsed_birth_date,
                    phone=phone or None,
                    parent_name=parent_name or None,
                    razryad=razryad or None,
                    avatar=avatar_file,
                    is_active=True,
                )

            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password1')
            auth_user = authenticate(username=username, password=password)
            if auth_user:
                login(request, auth_user)
            messages.success(request, f'Аккаунт {username} создан! Добро пожаловать!')
            return redirect('users:profile')
    else:
        form = UserCreationForm()

    for field in form.fields.values():
        field.widget.attrs['class'] = 'form-control'

    ctx['form'] = form
    return render(request, 'registration/register.html', ctx)


@login_required
def notifications_poll(request):
    unread_qs = Notification.objects.filter(user=request.user, is_read=False).order_by('-created_at')
    unread_count = unread_qs.count()
    items = [
        {
            'id': n.id,
            'message': n.message,
            'created_at': timezone.localtime(n.created_at).strftime('%d.%m.%Y в %H:%M'),
        }
        for n in unread_qs[:10]
    ]
    return JsonResponse({
        'unread_count': unread_count,
        'notifications': items,
    })


@login_required
def profile(request):
    sportsman = None
    trainer = None
    methodist = None
    user_type = None
    school_stats = {}
    today_trainings = []
    upcoming_trainings = []

    try:
        methodist = request.user.methodist
        user_type = 'methodist'
        school = methodist.school
        school_stats = {
            'trainers_count': Trainer.objects.filter(school=school).count(),
            'groups_count': TrainingGroup.objects.filter(school=school).count(),
            'sportsmen_count': Sportsman.objects.filter(school=school).count(),
        }
    except Methodist.DoesNotExist:
        pass

    try:
        sportsman = request.user.sportsman
        user_type = 'sportsman'
        today_date = timezone.localdate()

        weekly_data = get_weekly_schedules_for_user(request.user, today_date, today_date + timedelta(days=1))
        if today_date in weekly_data:
            today_trainings.extend(weekly_data[today_date])

        day_start = make_aware(datetime.combine(today_date, datetime.min.time()))
        day_end = make_aware(datetime.combine(today_date, datetime.max.time()))

        individual_schedules = Schedule.objects.filter(
            start_time__range=(day_start, day_end),
            status='scheduled'
        ).filter(
            Q(group=sportsman.training_group, type='group') |
            Q(sportsman=sportsman, type='individual', responses__status__in=['accepted', 'waiting'])
        ).distinct().select_related('training_type', 'arena', 'trainer__user', 'group')

        for s in individual_schedules:
            today_trainings.append({
                'weekly_schedule_id': None,
                'is_regular_group': s.type == 'group',
                'start_time': s.start_time,
                'finish_time': s.finish_time,
                'training_type': s.training_type,
                'arena': s.arena,
                'arena_name': _get_arena_name(s),
                'is_custom_arena': _is_custom_arena(s),
                'group': s.group,
                'group_title': s.group.title if s.group else '',
                'trainer': s.trainer,
                'trainers_list': [s.trainer] if s.trainer else [],
                'description': s.description,
                'type': s.type,
                'is_cancelled': s.status == 'cancelled',
            })

        today_trainings.sort(key=lambda x: x['start_time'] if isinstance(x, dict) else x.start_time)
    except Sportsman.DoesNotExist:
        pass

    try:
        trainer = request.user.trainer
        user_type = 'trainer'
        upcoming_trainings = list(
            Schedule.objects.filter(
                trainer=trainer,
                start_time__gte=timezone.now(),
                status__in=['scheduled', 'cancelled']
            ).select_related('training_type', 'arena', 'sportsman__user', 'group').order_by('start_time')[:5]
        )
    except Trainer.DoesNotExist:
        pass

    context = {
        'user_type': user_type,
        'sportsman': sportsman,
        'trainer': trainer,
        'methodist': methodist,
        'school_stats': school_stats,
        'upcoming_trainings': upcoming_trainings,
        'today_trainings': today_trainings,
    }
    return render(request, 'users/profile.html', context)


def get_weekly_schedules_for_user(user, start_date, end_date, selected_group=None):
    schedules_by_date = {}

    is_sportsman = hasattr(user, 'sportsman') and user.sportsman.training_group
    is_trainer_user = hasattr(user, 'trainer')
    is_methodist_user = hasattr(user, 'methodist')

    if is_sportsman:
        weekly_rules = list(
            GroupWeeklySchedule.objects.filter(
                group=user.sportsman.training_group,
                is_active=True
            ).select_related('training_type', 'arena', 'trainer', 'group', 'trainer__user').prefetch_related('trainers__user')
        )
    elif is_methodist_user and selected_group:
        weekly_rules = list(
            GroupWeeklySchedule.objects.filter(
                group=selected_group,
                valid_from__lte=end_date,
                is_active=True
            ).filter(
                Q(valid_until__isnull=True) | Q(valid_until__gte=start_date)
            ).select_related('group', 'training_type', 'arena', 'trainer__user').prefetch_related('trainers__user')
        )
    elif is_trainer_user:
        weekly_rules = list(
            GroupWeeklySchedule.objects.filter(
                Q(trainer=user.trainer) | Q(trainers=user.trainer),
                valid_from__lte=end_date,
                is_active=True
            ).filter(
                Q(valid_until__isnull=True) | Q(valid_until__gte=start_date)
            ).distinct().select_related('group', 'training_type', 'arena', 'trainer__user').prefetch_related('trainers__user')
        )
    else:
        return {}

    overrides_map = {}
    overrides_qs = ScheduleOverride.objects.filter(
        date__range=(start_date, end_date)
    ).select_related('replacement_trainer__user')
    for ov in overrides_qs:
        overrides_map[(ov.weekly_schedule_id, ov.date)] = ov

    rules_by_weekday = {}
    for rule in weekly_rules:
        rules_by_weekday.setdefault(rule.weekday, []).append(rule)

    cur = start_date
    while cur < end_date:
        weekday = cur.weekday()
        if weekday in rules_by_weekday:
            schedules_by_date[cur] = []
            for rule in rules_by_weekday[weekday]:
                override = overrides_map.get((rule.id, cur))
                if cur < rule.valid_from or (rule.valid_until and cur > rule.valid_until):
                    continue

                assigned_trainers = _get_rule_trainers(rule)
                trainer_obj = rule.trainer
                original_trainer = rule.trainer
                is_cancelled = False
                is_replacement = False

                if override:
                    if override.action == 'cancelled':
                        is_cancelled = True
                    elif override.action == 'replacement' and override.replacement_trainer:
                        is_replacement = True
                        trainer_obj = override.replacement_trainer

                if is_trainer_user and not is_methodist_user:
                    if is_replacement:
                        if trainer_obj != user.trainer:
                            continue
                    elif user.trainer not in assigned_trainers:
                        continue

                start_dt = make_aware(datetime.combine(cur, rule.start_time))
                finish_dt = make_aware(datetime.combine(cur, rule.finish_time))

                display_trainers = [override.replacement_trainer] if (is_replacement and override.replacement_trainer) else assigned_trainers

                schedules_by_date[cur].append({
                    'weekly_schedule_id': rule.id,
                    'is_regular_group': True,
                    'start_time': start_dt,
                    'finish_time': finish_dt,
                    'training_type': rule.training_type,
                    'arena': rule.arena,
                    'custom_arena': rule.custom_arena,
                    'arena_name': _get_arena_name(rule),
                    'is_custom_arena': _is_custom_arena(rule),
                    'group': rule.group,
                    'group_title': rule.group.title,
                    'trainer': trainer_obj,
                    'trainers_list': display_trainers,
                    'trainers_names': [_format_trainer_name(t) for t in display_trainers if _format_trainer_name(t)],
                    'original_trainer': original_trainer,
                    'description': rule.description or f"Регулярное занятие группы {rule.group.title}",
                    'type': 'group',
                    'is_cancelled': is_cancelled,
                    'is_replacement': is_replacement,
                    'get_status_display': lambda: 'Отменено' if is_cancelled else ('Замена' if is_replacement else 'Регулярная'),
                })
        cur += timedelta(days=1)

    return schedules_by_date


def build_month(year, month, trainings_qs, group_schedules=None):
    cal = calendar.Calendar(firstweekday=0)
    weeks = []

    for week in cal.monthdatescalendar(year, month):
        week_days = []
        for day in week:
            if day.month != month:
                week_days.append(None)
            else:
                if isinstance(trainings_qs, list):
                    day_trainings = [t for t in trainings_qs if t.start_time.date() == day]
                else:
                    day_trainings = list(trainings_qs.filter(start_time__date=day))

                for s_item in day_trainings:
                    if hasattr(s_item, 'arena_name') is False:
                        s_item.arena_name = _get_arena_name(s_item)
                        s_item.is_custom_arena = _is_custom_arena(s_item)

                if group_schedules and day in group_schedules:
                    for group_training in group_schedules[day]:
                        group_obj = group_training.get('group')
                        virtual_training = {
                            'weekly_schedule_id': group_training.get('weekly_schedule_id'),
                            'is_regular_group': True,
                            'start_time': group_training['start_time'],
                            'finish_time': group_training['finish_time'],
                            'training_type': group_training.get('training_type'),
                            'arena': group_training.get('arena'),
                            'custom_arena': group_training.get('custom_arena'),
                            'arena_name': group_training.get('arena_name', ''),
                            'is_custom_arena': group_training.get('is_custom_arena', False),
                            'group': group_obj,
                            'group_title': group_obj.title if group_obj else '',
                            'trainer': group_training.get('trainer'),
                            'trainers_list': group_training.get('trainers_list', []),
                            'trainers_names': group_training.get('trainers_names', []),
                            'original_trainer': group_training.get('original_trainer'),
                            'description': group_training.get('description', ''),
                            'is_cancelled': group_training.get('is_cancelled', False),
                            'is_replacement': group_training.get('is_replacement', False),
                        }
                        day_trainings.append(virtual_training)

                day_trainings.sort(
                    key=lambda x: x.start_time if hasattr(x, 'start_time') else x['start_time']
                )

                week_days.append({
                    "date": day,
                    "trainings": day_trainings
                })
        weeks.append(week_days)

    month_title = date_format(date(year, month, 1), "F Y").capitalize()

    return {
        "title": month_title,
        "weeks": weeks,
        "trainings": trainings_qs,
    }


def month_range(year, month):
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    return start, end


@login_required
def calendar_view(request):
    user = request.user
    today = timezone.localdate()

    week_param = request.GET.get('week')
    if week_param:
        try:
            target_date = datetime.strptime(week_param, "%Y-%m-%d").date()
        except ValueError:
            target_date = today
    else:
        target_date = today

    start_of_week, end_of_week = _week_bounds(target_date)

    prev_week_date = start_of_week - timedelta(days=7)
    next_week_date = start_of_week + timedelta(days=7)

    base_qs = Schedule.objects.none()
    user_responses = {}
    selected_group = None
    methodist_groups = None
    user_role = 'none'

    if hasattr(user, 'methodist'):
        user_role = 'methodist'
        methodist_groups = TrainingGroup.objects.filter(school=user.methodist.school)
        group_id = request.GET.get('group_id')
        if group_id:
            selected_group = get_object_or_404(TrainingGroup, id=group_id, school=user.methodist.school)
        elif methodist_groups.exists():
            selected_group = methodist_groups.first()

        if selected_group:
            base_qs = Schedule.objects.filter(group=selected_group, type='group')

    elif hasattr(user, 'trainer'):
        user_role = 'trainer'
        base_qs = Schedule.objects.filter(trainer=user.trainer)
        waiting_schedule_ids = set(
            TrainingResponse.objects.filter(
                schedule__trainer=user.trainer,
                status='waiting'
            ).values_list('schedule_id', flat=True)
        )
        for s_id in waiting_schedule_ids:
            user_responses[s_id] = 'waiting'

    elif hasattr(user, 'sportsman'):
        user_role = 'sportsman'
        sportsman = user.sportsman
        base_qs = Schedule.objects.filter(
            Q(group=sportsman.training_group, type='group') |
            Q(sportsman=sportsman, type='individual', responses__status__in=['accepted', 'waiting'])
        ).distinct()

        for resp in TrainingResponse.objects.filter(sportsman=sportsman):
            user_responses[resp.schedule_id] = resp.status

    base_qs = base_qs.select_related('training_type', 'arena', 'trainer', 'sportsman', 'group')

    all_schedules = list(base_qs)
    for s in all_schedules:
        s.response_status = user_responses.get(s.id, 'accepted')
        s.arena_name = _get_arena_name(s)
        s.is_custom_arena = _is_custom_arena(s)
        s.is_cancelled = (s.status == 'cancelled')

    group_schedules_by_date = get_weekly_schedules_for_user(
        user, start_of_week, end_of_week + timedelta(days=1), selected_group=selected_group
    )

    mobile_week_days = []
    for i in range(7):
        day_date = start_of_week + timedelta(days=i)
        day_trainings = [s for s in all_schedules if s.start_time.date() == day_date]

        if group_schedules_by_date and day_date in group_schedules_by_date:
            for gt in group_schedules_by_date[day_date]:
                group_obj = gt.get('group')
                day_trainings.append({
                    'weekly_schedule_id': gt.get('weekly_schedule_id'),
                    'is_regular_group': True,
                    'start_time': gt['start_time'],
                    'finish_time': gt['finish_time'],
                    'training_type': gt.get('training_type'),
                    'arena': gt.get('arena'),
                    'custom_arena': gt.get('custom_arena'),
                    'arena_name': gt.get('arena_name', ''),
                    'is_custom_arena': gt.get('is_custom_arena', False),
                    'group': group_obj,
                    'group_title': group_obj.title if group_obj else '',
                    'trainer': gt.get('trainer'),
                    'trainers_list': gt.get('trainers_list', []),
                    'trainers_names': gt.get('trainers_names', []),
                    'original_trainer': gt.get('original_trainer'),
                    'description': gt.get('description', ''),
                    'is_cancelled': gt.get('is_cancelled', False),
                    'is_replacement': gt.get('is_replacement', False),
                })

        day_trainings.sort(key=lambda x: x.start_time if hasattr(x, 'start_time') else x['start_time'])
        mobile_week_days.append({
            'date': day_date,
            'trainings': day_trainings
        })

    cur_start, cur_end = month_range(target_date.year, target_date.month)
    next_month_date = (target_date.replace(day=28) + timedelta(days=4)).replace(day=1)
    next_start, next_end = month_range(next_month_date.year, next_month_date.month)
    group_schedules_month = get_weekly_schedules_for_user(user, cur_start, next_end, selected_group=selected_group)

    trainings_current = [s for s in all_schedules if cur_start <= s.start_time.date() < cur_end]
    trainings_next = [s for s in all_schedules if next_start <= s.start_time.date() < next_end]

    months = [
        build_month(target_date.year, target_date.month, trainings_current, group_schedules_month),
        build_month(next_month_date.year, next_month_date.month, trainings_next, group_schedules_month),
    ]

    return render(request, 'users/calendar.html', {
        'months': months,
        'today': today,
        'start_of_week': start_of_week,
        'end_of_week': end_of_week,
        'prev_week_date': prev_week_date.strftime('%Y-%m-%d'),
        'next_week_date': next_week_date.strftime('%Y-%m-%d'),
        'mobile_week_days': mobile_week_days,
        'user_role': user_role,
        'methodist_groups': methodist_groups,
        'selected_group': selected_group,
    })


@login_required
def calendar_day_view(request, day):
    try:
        selected_date = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        raise Http404("Неверный формат даты")

    trainings = []
    selected_group = None

    if hasattr(request.user, 'methodist'):
        group_id = request.GET.get('group_id')
        if group_id:
            selected_group = get_object_or_404(
                TrainingGroup, id=group_id, school=request.user.methodist.school
            )

    weekly_data = get_weekly_schedules_for_user(
        request.user,
        selected_date,
        selected_date + timedelta(days=1),
        selected_group=selected_group
    )
    if selected_date in weekly_data:
        trainings.extend(weekly_data[selected_date])

    day_start = make_aware(datetime.combine(selected_date, datetime.min.time()))
    day_end = make_aware(datetime.combine(selected_date, datetime.max.time()))

    if hasattr(request.user, 'methodist') and selected_group:
        group_schedules = Schedule.objects.filter(
            group=selected_group,
            start_time__range=(day_start, day_end),
            status__in=['scheduled', 'cancelled']
        ).select_related('training_type', 'arena', 'group', 'sportsman__user', 'trainer__user')
        for s in group_schedules:
            s.arena_name = _get_arena_name(s)
            s.is_custom_arena = _is_custom_arena(s)
            s.is_cancelled = (s.status == 'cancelled')
            trainings.append(s)

    elif hasattr(request.user, 'trainer'):
        trainer_schedules = Schedule.objects.filter(
            trainer=request.user.trainer,
            start_time__range=(day_start, day_end),
            status__in=['scheduled', 'cancelled']
        ).select_related('training_type', 'arena', 'group', 'sportsman__user', 'trainer__user')
        for s in trainer_schedules:
            s.arena_name = _get_arena_name(s)
            s.is_custom_arena = _is_custom_arena(s)
            s.is_cancelled = (s.status == 'cancelled')
            trainings.append(s)

    elif hasattr(request.user, 'sportsman'):
        sportsman = request.user.sportsman
        sportsman_responses = TrainingResponse.objects.filter(
            sportsman=sportsman,
            schedule__start_time__range=(day_start, day_end),
            schedule__status__in=['scheduled', 'cancelled']
        ).select_related('schedule', 'schedule__training_type', 'schedule__arena', 'schedule__trainer__user', 'schedule__group')

        for r in sportsman_responses:
            item = r.schedule
            item.response_status = r.status
            item.response_id = r.id
            item.arena_name = _get_arena_name(item)
            item.is_custom_arena = _is_custom_arena(item)
            item.is_cancelled = (item.status == 'cancelled')
            trainings.append(item)

    trainings.sort(key=lambda x: x.start_time if hasattr(x, 'start_time') else x['start_time'])

    weekly_ids = [
        t['weekly_schedule_id'] for t in trainings
        if isinstance(t, dict) and t.get('weekly_schedule_id')
    ]
    group_ids = [
        t['group'].id for t in trainings
        if isinstance(t, dict) and t.get('group')
    ]

    sportsmen_by_group = {}
    if group_ids:
        for sp in Sportsman.objects.filter(training_group_id__in=group_ids, is_active=True).select_related('user').order_by('user__last_name', 'user__first_name', 'user__username'):
            sportsmen_by_group.setdefault(sp.training_group_id, []).append(sp)

    attendance_map = {}
    if weekly_ids:
        for att in TrainingAttendance.objects.filter(weekly_schedule_id__in=weekly_ids, date=selected_date):
            attendance_map[(att.weekly_schedule_id, att.sportsman_id)] = att.status

    for t in trainings:
        if isinstance(t, dict) and t.get('weekly_schedule_id') and t.get('group'):
            w_id = t['weekly_schedule_id']
            g_id = t['group'].id
            roster = []
            for sp in sportsmen_by_group.get(g_id, []):
                roster.append({
                    'sportsman': sp,
                    'status': attendance_map.get((w_id, sp.id), 'present'),
                })
            t['attendance_roster'] = roster

    all_trainers = []
    if hasattr(request.user, 'trainer'):
        all_trainers = Trainer.objects.exclude(id=request.user.trainer.id).select_related('user')

    context = {
        'selected_date': selected_date,
        'trainings': trainings,
        'all_trainers': all_trainers,
        'selected_group': selected_group,
    }
    return render(request, 'users/calendar_day.html', context)


@login_required
@user_passes_test(is_trainer, login_url='users:profile')
@require_POST
def save_lesson_attendance(request):
    weekly_id = request.POST.get('weekly_schedule_id')
    date_str = request.POST.get('date')

    weekly_schedule = get_object_or_404(GroupWeeklySchedule, id=weekly_id)

    try:
        lesson_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        messages.error(request, 'Некорректная дата урока.')
        return redirect('users:calendar')

    assigned_trainers = _get_rule_trainers(weekly_schedule)
    override = ScheduleOverride.objects.filter(weekly_schedule=weekly_schedule, date=lesson_date).first()
    is_replacement_trainer = bool(override and override.action == 'replacement' and override.replacement_trainer == request.user.trainer)

    if not (request.user.trainer in assigned_trainers or is_replacement_trainer or request.user.is_superuser):
        messages.error(request, 'Нет прав для отметки посещаемости на этом занятии.')
        return redirect('users:calendar_day', day=date_str)

    valid_statuses = {choice[0] for choice in TrainingAttendance.STATUS_CHOICES}
    sportsmen = Sportsman.objects.filter(training_group=weekly_schedule.group, is_active=True)

    with transaction.atomic():
        for sp in sportsmen:
            status_val = request.POST.get(f'status_{sp.id}', 'present')
            if status_val not in valid_statuses:
                status_val = 'present'
            TrainingAttendance.objects.update_or_create(
                weekly_schedule=weekly_schedule,
                date=lesson_date,
                sportsman=sp,
                defaults={
                    'status': status_val,
                    'marked_by': request.user.trainer,
                }
            )

    messages.success(request, f'Посещаемость за {lesson_date.strftime("%d.%m.%Y")} сохранена.')
    return redirect('users:calendar_day', day=date_str)


@login_required
@user_passes_test(is_trainer, login_url='users:profile')
def create_invitation(request):
    trainer = request.user.trainer
    if request.method == 'POST':
        form = InviteSportsmenForm(request.POST)
        if form.is_valid():
            schedule = form.save(commit=False)
            schedule.status = 'scheduled'
            sportsmen = form.cleaned_data['sportsmen']

            if sportsmen.count() > 1:
                schedule.type = 'group'
                schedule.group = sportsmen.first().training_group
                schedule.trainer = trainer
            else:
                schedule.type = 'individual'
                schedule.sportsman = sportsmen.first()
                schedule.trainer = trainer

            schedule.save()

            for sportsman in sportsmen:
                response, created = TrainingResponse.objects.get_or_create(
                    schedule=schedule,
                    sportsman=sportsman,
                    defaults={'status': 'waiting'}
                )
                if created:
                    message = (
                        f'Вы приглашены на тренировку "{schedule.training_type.name}" '
                        f'{schedule.start_time.strftime("%d.%m.%Y в %H:%M")}. '
                        f'Тренер: {_format_trainer_name(trainer)}'
                    )
                else:
                    message = (
                        f'Напоминание о тренировке "{schedule.training_type.name}" '
                        f'{schedule.start_time.strftime("%d.%m.%Y в %H:%M")}'
                    )

                Notification.objects.create(user=sportsman.user, message=message)

            messages.success(request, f'Приглашение отправлено {sportsmen.count()} спортсмену(ам)')
            return redirect('users:calendar')
    else:
        form = InviteSportsmenForm()

    return render(request, 'users/create_invitation.html', {'form': form, 'trainer': trainer})


@login_required
def my_invitations(request):
    if not hasattr(request.user, 'sportsman'):
        messages.error(request, 'Только спортсмены могут видеть приглашения')
        return redirect('users:profile')

    responses = TrainingResponse.objects.filter(
        sportsman=request.user.sportsman
    ).select_related('schedule__training_type').order_by('-schedule__start_time')

    return render(request, 'users/my_invitations.html', {
        'responses': responses,
        'sportsman': request.user.sportsman
    })


@login_required
@require_POST
def accept_schedule(request, response_id):
    if not hasattr(request.user, 'sportsman'):
        messages.error(request, 'Только спортсмены могут принимать приглашения')
        return redirect('users:my_invitations')

    with transaction.atomic():
        resp = get_object_or_404(TrainingResponse, id=response_id)
        if resp.sportsman.user != request.user:
            messages.error(request, 'Нет прав для изменения этого ответа')
            return redirect('users:my_invitations')

        resp.status = 'accepted'
        resp.save()

        Notification.objects.filter(
            user=request.user,
            message__contains=resp.schedule.training_type.name
        ).update(is_read=True)

        messages.success(request, 'Приглашение принято!')

    return redirect('users:my_invitations')


@login_required
@require_POST
def decline_schedule(request, response_id):
    if not hasattr(request.user, 'sportsman'):
        messages.error(request, 'Только спортсмены могут отклонять приглашения')
        return redirect('users:my_invitations')

    with transaction.atomic():
        resp = get_object_or_404(TrainingResponse, id=response_id)
        if resp.sportsman.user != request.user:
            messages.error(request, 'Нет прав для изменения этого ответа')
            return redirect('users:my_invitations')

        resp.status = 'declined'
        resp.save()

        Notification.objects.filter(
            user=request.user,
            message__contains=resp.schedule.training_type.name
        ).update(is_read=True)

        messages.success(request, 'Приглашение отклонено')

    return redirect('users:my_invitations')


@login_required
def notifications_list(request):
    notifications = Notification.objects.filter(user=request.user).order_by('-created_at')
    unread_count = notifications.filter(is_read=False).count()
    return render(request, 'users/notifications.html', {
        'notifications': notifications,
        'unread_count': unread_count,
    })


@login_required
@require_POST
def mark_notification_read(request, notif_id):
    notif = get_object_or_404(Notification, id=notif_id, user=request.user)
    notif.is_read = True
    notif.save()
    return redirect('users:notifications')


@login_required
@require_POST
def mark_all_read(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    messages.success(request, 'Все уведомления отмечены как прочитанные')
    return redirect('users:notifications')


def home(request):
    context = {'user': request.user}

    if request.user.is_authenticated:
        if hasattr(request.user, 'sportsman'):
            sportsman = request.user.sportsman
            upcoming = Schedule.objects.filter(
                start_time__gte=timezone.now(),
                status='scheduled'
            ).filter(
                Q(group=sportsman.training_group, type='group') |
                Q(sportsman=sportsman, type='individual', responses__status='accepted')
            ).distinct().order_by('start_time')[:5]

            context.update({
                'upcoming_trainings': upcoming,
                'unread_notifications': request.user.notifications.filter(is_read=False).count(),
            })

        elif hasattr(request.user, 'trainer'):
            upcoming = Schedule.objects.filter(
                trainer=request.user.trainer,
                start_time__gte=timezone.now(),
                status='scheduled'
            ).order_by('start_time')[:5]
            context.update({
                'upcoming_trainings': upcoming,
                'unread_notifications': request.user.notifications.filter(is_read=False).count(),
            })

    return render(request, 'users/home.html', context)


@login_required
@user_passes_test(is_trainer, login_url='users:profile')
def get_sportsman_busy_slots(request):
    sportsman_ids = request.GET.getlist('sportsman_ids[]') or request.GET.getlist('sportsman_ids')
    date_str = request.GET.get('date')

    if not (sportsman_ids and date_str):
        return JsonResponse({'sportsmen_data': []})

    try:
        selected_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({'error': 'Неверный формат даты'}, status=400)

    weekday = selected_date.weekday()
    sportsmen = Sportsman.objects.filter(id__in=sportsman_ids).select_related('user', 'training_group')
    sportsmen_data = []

    for sportsman in sportsmen:
        busy_slots = []

        if sportsman.training_group:
            regular_lessons = GroupWeeklySchedule.objects.filter(
                group=sportsman.training_group,
                weekday=weekday,
                is_active=True
            ).select_related('training_type')

            for lesson in regular_lessons:
                busy_slots.append({
                    'start': lesson.start_time.strftime('%H:%M'),
                    'finish': lesson.finish_time.strftime('%H:%M'),
                    'title': f'Группа: {lesson.training_type.name}',
                    'type': 'regular_group'
                })

        individual_lessons = Schedule.objects.filter(
            start_time__date=selected_date,
            status='scheduled'
        ).filter(
            Q(sportsman=sportsman, responses__status__in=['accepted', 'waiting']) |
            Q(group=sportsman.training_group, type='group')
        ).distinct().select_related('training_type')

        for s in individual_lessons:
            local_start = timezone.localtime(s.start_time)
            local_finish = timezone.localtime(s.finish_time)
            busy_slots.append({
                'start': local_start.strftime('%H:%M'),
                'finish': local_finish.strftime('%H:%M'),
                'title': s.training_type.name,
                'type': 'individual'
            })

        busy_slots.sort(key=lambda x: x['start'])

        sportsmen_data.append({
            'id': sportsman.id,
            'name': str(sportsman),
            'busy_slots': busy_slots
        })

    return JsonResponse({
        'date': date_str,
        'sportsmen_data': sportsmen_data
    })


@login_required
@user_passes_test(is_trainer, login_url='users:profile')
def create_schedule_override(request):
    if request.method != 'POST':
        return redirect('users:calendar')

    weekly_id = request.POST.get('weekly_schedule_id')
    schedule_id = request.POST.get('schedule_id')
    date_str = request.POST.get('date')
    action = request.POST.get('action')
    replacement_trainer_id = request.POST.get('replacement_trainer')

    if schedule_id and not weekly_id:
        sched = get_object_or_404(
            Schedule.objects.select_related('sportsman__user', 'group__school', 'training_type', 'trainer__user'),
            id=schedule_id
        )
        local_start = timezone.localtime(sched.start_time)
        fallback_date = date_str or local_start.strftime('%Y-%m-%d')

        if not (sched.trainer == request.user.trainer or request.user.is_superuser):
            messages.error(request, 'У вас нет доступа к управлению этим занятием.')
            return redirect('users:calendar_day', day=fallback_date)

        formatted_date = local_start.strftime('%d.%m.%Y')
        start_t = local_start.strftime('%H:%M')
        lesson_name = sched.training_type.name if sched.training_type else 'Тренировка'
        target_label = (
            f"группы «{sched.group.title}»"
            if sched.type == 'group' and sched.group
            else f"спортсмена {sched.sportsman.user.get_full_name() or sched.sportsman.user.username}"
            if sched.sportsman and sched.sportsman.user
            else "индивидуального занятия"
        )

        if action == 'reset':
            sched.status = 'scheduled'
            sched.save(update_fields=['status'])
            messages.success(request, f'Занятие на {formatted_date} возвращено в штатный график.')
            if sched.sportsman and sched.sportsman.user:
                Notification.objects.create(
                    user=sched.sportsman.user,
                    message=f'Занятие "{lesson_name}" на {formatted_date} в {start_t} снова запланировано.'
                )
            return redirect('users:calendar_day', day=fallback_date)

        if action == 'cancelled':
            sched.status = 'cancelled'
            sched.save(update_fields=['status'])
            messages.success(request, f'Тренировка на {formatted_date} отменена.')
            if sched.sportsman and sched.sportsman.user:
                Notification.objects.create(
                    user=sched.sportsman.user,
                    message=f'Внимание! Занятие "{lesson_name}" на {formatted_date} в {start_t} отменено.'
                )
            school_obj = sched.group.school if (sched.group and sched.group.school) else (sched.sportsman.school if sched.sportsman else None)
            if school_obj:
                notify_school_methodists(
                    school=school_obj,
                    title="Отмена тренировки",
                    message=f'Тренер {request.user.get_full_name() or request.user.username} отменил занятие "{lesson_name}" ({target_label}) на {formatted_date} в {start_t}.'
                )
            return redirect('users:calendar_day', day=fallback_date)

        if action == 'replacement':
            if not replacement_trainer_id:
                messages.error(request, 'Необходимо выбрать тренера для замены.')
                return redirect('users:calendar_day', day=fallback_date)
            replacement_trainer = get_object_or_404(Trainer.objects.select_related('user'), id=replacement_trainer_id)
            old_trainer_name = _format_trainer_name(sched.trainer)
            new_trainer_name = _format_trainer_name(replacement_trainer)

            sched.trainer = replacement_trainer
            sched.status = 'scheduled'
            sched.save(update_fields=['trainer', 'status'])

            notifs = []
            if sched.sportsman and sched.sportsman.user:
                notifs.append(Notification(
                    user=sched.sportsman.user,
                    message=f'Замена тренера! Занятие "{lesson_name}" {formatted_date} в {start_t} проведет {new_trainer_name}.'
                ))
            if replacement_trainer.user:
                notifs.append(Notification(
                    user=replacement_trainer.user,
                    message=f'Вам назначена замена! {formatted_date} в {start_t} занятие "{lesson_name}" ({target_label}) вместо тренера {old_trainer_name}.'
                ))
            if notifs:
                Notification.objects.bulk_create(notifs)

            messages.success(request, f'Назначена замена: {replacement_trainer}.')
            school_obj = sched.group.school if (sched.group and sched.group.school) else (sched.sportsman.school if sched.sportsman else None)
            if school_obj:
                notify_school_methodists(
                    school=school_obj,
                    title="Замена тренера",
                    message=f'Тренер {old_trainer_name} назначил замену ({new_trainer_name}) на занятие "{lesson_name}" ({target_label}) {formatted_date} в {start_t}.'
                )
            return redirect('users:calendar_day', day=fallback_date)

        messages.error(request, 'Неизвестное действие.')
        return redirect('users:calendar_day', day=fallback_date)

    weekly_schedule = get_object_or_404(GroupWeeklySchedule, id=weekly_id)

    try:
        target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        messages.error(request, 'Некорректная дата.')
        return redirect('users:calendar')

    current_override = ScheduleOverride.objects.filter(
        weekly_schedule=weekly_schedule,
        date=target_date
    ).first()

    assigned_trainers = _get_rule_trainers(weekly_schedule)
    is_owner = (weekly_schedule.trainer == request.user.trainer) or (request.user.trainer in assigned_trainers)
    is_current_replacement = (
        current_override and
        current_override.action == 'replacement' and
        current_override.replacement_trainer == request.user.trainer
    )

    if not (is_owner or is_current_replacement or request.user.is_superuser):
        messages.error(request, 'У вас нет доступа к управлению этим занятием.')
        return redirect('users:calendar_day', day=date_str)

    if is_current_replacement and not is_owner and not request.user.is_superuser:
        if action != 'reset':
            messages.error(request, 'Вы можете только отказаться от замены.')
            return redirect('users:calendar_day', day=date_str)

    if action == 'reset':
        if current_override:
            current_override.delete()
            if is_current_replacement and not is_owner:
                messages.success(request, f'Вы отказались от замены. Занятие на {target_date.strftime("%d.%m.%Y")} возвращено основному тренеру.')
            else:
                messages.success(request, f'Замена снята. Занятие на {target_date.strftime("%d.%m.%Y")} возвращено в штатный график.')
        return redirect('users:calendar_day', day=date_str)

    replacement_trainer = None
    if action == 'replacement':
        if not replacement_trainer_id:
            messages.error(request, 'Необходимо выбрать тренера для замены.')
            return redirect('users:calendar_day', day=date_str)
        replacement_trainer = get_object_or_404(Trainer, id=replacement_trainer_id)

    ScheduleOverride.objects.update_or_create(
        weekly_schedule=weekly_schedule,
        date=target_date,
        defaults={
            'action': action,
            'replacement_trainer': replacement_trainer,
        }
    )

    if action == 'cancelled':
        messages.success(request, f'Занятие на {target_date.strftime("%d.%m.%Y")} успешно отменено.')
    else:
        messages.success(request, f'Назначена замена: {replacement_trainer}.')

    notify_school_methodists(
        school=weekly_schedule.group.school,
        title="Изменение в расписании",
        message=f'Тренер {request.user.get_full_name() or request.user.username} изменил занятие группы "{weekly_schedule.group.title}" на {target_date.strftime("%d.%m.%Y")} (Действие: {action}).'
    )

    return redirect('users:calendar_day', day=date_str)


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_export_schedule_excel(request):
    school = request.user.methodist.school
    group_id = request.GET.get('group_id')
    week_param = request.GET.get('week')

    if week_param:
        try:
            ref_date = datetime.strptime(week_param, '%Y-%m-%d').date()
        except ValueError:
            ref_date = timezone.localdate()
    else:
        ref_date = timezone.localdate()

    week_start, week_end = _week_bounds(ref_date)

    wb = openpyxl.Workbook()
    ws = wb.active

    slots_qs = GroupWeeklySchedule.objects.filter(
        group__school=school,
        valid_from__lte=week_end,
        is_active=True
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=week_start)
    ).select_related('group', 'trainer__user', 'training_type', 'arena').prefetch_related('trainers__user').order_by('weekday', 'start_time')

    week_label = f"{week_start.strftime('%d.%m.%Y')} — {week_end.strftime('%d.%m.%Y')}"

    if group_id:
        group = get_object_or_404(TrainingGroup, id=group_id, school=school)
        slots_qs = slots_qs.filter(group=group)
        title_text = f'Расписание ({week_label}): {group.title} ({school.name})'
        filename = f"schedule_{group.title.replace(' ', '_')}_{week_start.strftime('%Y%m%d')}.xlsx"
    else:
        title_text = f'Общее расписание ({week_label}): {school.name}'
        filename = f"school_schedule_{week_start.strftime('%Y%m%d')}.xlsx"

    ws.title = "Расписание"

    font_title = Font(name="Calibri", size=14, bold=True, color="1F497D")
    font_header = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    font_bold = Font(name="Calibri", size=10, bold=True)
    font_regular = Font(name="Calibri", size=10)

    fill_header = PatternFill(start_color="198754", end_color="198754", fill_type="solid")
    fill_day = PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid")

    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")

    thin_border = Border(
        left=Side(style='thin', color='CCCCCC'),
        right=Side(style='thin', color='CCCCCC'),
        top=Side(style='thin', color='CCCCCC'),
        bottom=Side(style='thin', color='CCCCCC')
    )

    ws.merge_cells("A1:F1")
    title_cell = ws["A1"]
    title_cell.value = title_text
    title_cell.font = font_title
    title_cell.alignment = align_center
    ws.row_dimensions[1].height = 30

    headers = ["День недели", "Время", "Группа", "Вид занятия", "Арена", "Тренер"]
    ws.append([])
    ws.append(headers)
    ws.row_dimensions[3].height = 24

    for col_num, _ in enumerate(headers, 1):
        cell = ws.cell(row=3, column=col_num)
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = align_center
        cell.border = thin_border

    weekday_names = {
        0: 'Понедельник', 1: 'Вторник', 2: 'Среда', 3: 'Четверг',
        4: 'Пятница', 5: 'Суббота', 6: 'Воскресенье'
    }

    current_row = 4
    current_day = None

    for slot in slots_qs:
        day_name = weekday_names.get(slot.weekday, '')
        time_str = f"{slot.start_time.strftime('%H:%M')} — {slot.finish_time.strftime('%H:%M')}"
        group_title = slot.group.title
        type_name = slot.training_type.name
        arena_raw = _get_arena_name(slot)
        if _is_custom_arena(slot) and arena_raw:
            arena_name = f"! {arena_raw}"
        else:
            arena_name = arena_raw or "—"
        trainer_names = [_format_trainer_name(t) for t in _get_rule_trainers(slot)]
        trainer_name = ", ".join([n for n in trainer_names if n])

        day_display = day_name if day_name != current_day else ""
        current_day = day_name

        row_data = [day_display, time_str, group_title, type_name, arena_name, trainer_name]
        ws.append(row_data)

        for col_num in range(1, 7):
            cell = ws.cell(row=current_row, column=col_num)
            cell.border = thin_border
            if col_num in [1, 2]:
                cell.alignment = align_center
            else:
                cell.alignment = align_left

            if day_display:
                cell.fill = fill_day
                cell.font = font_bold
            else:
                cell.font = font_regular

        ws.row_dimensions[current_row].height = 20
        current_row += 1

    col_widths = {1: 18, 2: 18, 3: 20, 4: 24, 5: 26, 6: 32}
    for col_idx, width in col_widths.items():
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_dashboard(request):
    school = request.user.methodist.school
    groups = TrainingGroup.objects.filter(school=school)
    invitations_by_group = _ensure_all_groups_permanent_invitations(school, groups, request.user)

    today = timezone.localdate()
    week_param = request.GET.get('week')
    if week_param:
        try:
            ref_date = datetime.strptime(week_param, '%Y-%m-%d').date()
        except ValueError:
            ref_date = today
    else:
        ref_date = today

    week_start, week_end = _week_bounds(ref_date)

    if request.method == 'POST':
        if 'create_training_type' in request.POST:
            type_name = request.POST.get('type_name')
            if type_name:
                TrainingType.objects.get_or_create(school=school, name=type_name)
                messages.success(request, f"Вид тренировки «{type_name}» успешно добавлен!")
            return redirect(f"{reverse('users:methodist_dashboard')}?week={week_start.strftime('%Y-%m-%d')}")

        elif 'delete_training_type' in request.POST:
            type_id = request.POST.get('type_id')
            tt = get_object_or_404(TrainingType, Q(id=type_id) & (Q(school=school) | Q(school__isnull=True)))
            tt.delete()
            messages.success(request, "Вид тренировки успешно удален.")
            return redirect(f"{reverse('users:methodist_dashboard')}?week={week_start.strftime('%Y-%m-%d')}")

        elif 'create_arena' in request.POST:
            arena_name = request.POST.get('arena_name')
            if arena_name:
                Arena.objects.get_or_create(school=school, name=arena_name.strip())
                messages.success(request, f"Арена «{arena_name.strip()}» успешно добавлена!")
            return redirect(f"{reverse('users:methodist_dashboard')}?week={week_start.strftime('%Y-%m-%d')}")

        elif 'delete_arena' in request.POST:
            arena_id = request.POST.get('arena_id')
            arena_obj = get_object_or_404(Arena, Q(id=arena_id) & (Q(school=school) | Q(school__isnull=True)))
            arena_obj.delete()
            messages.success(request, "Арена успешно удалена.")
            return redirect(f"{reverse('users:methodist_dashboard')}?week={week_start.strftime('%Y-%m-%d')}")

    selected_group = None
    schedule_slots = []
    active_invitation = None

    selected_group_id = request.GET.get('group_id')
    if not selected_group_id and groups.exists():
        selected_group = groups.first()
        selected_group_id = selected_group.id
    elif selected_group_id:
        selected_group = get_object_or_404(TrainingGroup, id=selected_group_id, school=school)

    if selected_group:
        schedule_slots = list(
            GroupWeeklySchedule.objects.filter(
                group=selected_group,
                valid_from__lte=week_end
            ).filter(
                Q(valid_until__isnull=True) | Q(valid_until__gte=week_start)
            ).select_related('trainer__user', 'training_type', 'arena').prefetch_related('trainers__user').order_by('weekday', 'start_time')
        )
        for slot in schedule_slots:
            names = [_format_trainer_name(t) for t in _get_rule_trainers(slot)]
            slot.trainers_display = ", ".join([n for n in names if n])
            slot.arena_display = _get_arena_name(slot)
            slot.is_custom_arena_flag = _is_custom_arena(slot)

        active_invitation = invitations_by_group.get(selected_group.id)

    slots_by_day = {i: [] for i in range(7)}
    for slot in schedule_slots:
        slots_by_day[slot.weekday].append(slot)

    weekday_names = [
        (0, 'Понедельник'),
        (1, 'Вторник'),
        (2, 'Среда'),
        (3, 'Четверг'),
        (4, 'Пятница'),
        (5, 'Суббота'),
        (6, 'Воскресенье'),
    ]

    context = {
        'school': school,
        'groups': groups,
        'selected_group': selected_group,
        'slots_by_day': slots_by_day,
        'schedule_slots': schedule_slots,
        'weekday_names': weekday_names,
        'trainers': Trainer.objects.filter(school=school).select_related('user').prefetch_related('groups'),
        'training_types': TrainingType.objects.filter(Q(school=school) | Q(school__isnull=True)),
        'arenas': Arena.objects.filter(Q(school=school) | Q(school__isnull=True)),
        'active_invitation': active_invitation,
        'invitations_by_group': invitations_by_group,
        'week_start': week_start,
        'week_end': week_end,
        'week_param': week_start.strftime('%Y-%m-%d'),
        'prev_week_param': (week_start - timedelta(days=7)).strftime('%Y-%m-%d'),
        'next_week_param': (week_start + timedelta(days=7)).strftime('%Y-%m-%d'),
    }
    return render(request, 'users/methodist_dashboard.html', context)


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_people(request):
    school = request.user.methodist.school
    groups = TrainingGroup.objects.filter(school=school)
    invitations_by_group = _ensure_all_groups_permanent_invitations(school, groups, request.user)

    if request.method == 'POST':
        if 'create_trainer_manually' in request.POST:
            username = request.POST.get('username')
            password = request.POST.get('password')
            first_name = request.POST.get('first_name', '')
            last_name = request.POST.get('last_name', '')
            email = request.POST.get('email', '')

            if username and password:
                if User.objects.filter(username=username).exists():
                    messages.error(request, "Пользователь с таким логином уже существует!")
                else:
                    new_user = User.objects.create_user(
                        username=username, password=password,
                        first_name=first_name, last_name=last_name, email=email
                    )
                    Trainer.objects.create(user=new_user, school=school)
                    messages.success(request, f"Тренер {first_name} {last_name} ({username}) успешно создан!")
            return redirect('users:methodist_people')

        elif 'assign_trainer_group' in request.POST:
            trainer_id = request.POST.get('trainer_id')
            group_id = request.POST.get('group_id')
            action = request.POST.get('action')

            trainer = get_object_or_404(Trainer, id=trainer_id, school=school)
            group = get_object_or_404(TrainingGroup, id=group_id, school=school)

            if action == 'attach':
                trainer.groups.add(group)
                messages.success(request, f"Тренер привязан к группе «{group.title}»")
            elif action == 'detach':
                trainer.groups.remove(group)
                messages.success(request, f"Тренер отвязан от группы «{group.title}»")
            return redirect('users:methodist_people')

    selected_group = None
    group_sportsmen = []
    active_invitation = None

    selected_group_id = request.GET.get('group_id')
    if not selected_group_id and groups.exists():
        selected_group = groups.first()
        selected_group_id = selected_group.id
    elif selected_group_id:
        selected_group = get_object_or_404(TrainingGroup, id=selected_group_id, school=school)

    if selected_group:
        group_sportsmen = Sportsman.objects.filter(
            training_group=selected_group
        ).select_related('user')

        active_invitation = invitations_by_group.get(selected_group.id)

    trainer_invitation = TrainerInvitation.objects.filter(school=school, is_active=True).order_by('-created_at').first()
    if not trainer_invitation:
        trainer_invitation = TrainerInvitation.objects.create(school=school, created_by=request.user)

    context = {
        'school': school,
        'groups': groups,
        'selected_group': selected_group,
        'trainers': Trainer.objects.filter(school=school).select_related('user').prefetch_related('groups'),
        'group_sportsmen': group_sportsmen,
        'active_invitation': active_invitation,
        'invitations_by_group': invitations_by_group,
        'trainer_invitation': trainer_invitation,
    }
    return render(request, 'users/methodist_people.html', context)


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_add_schedule_slot(request):
    if request.method != 'POST':
        return redirect('users:methodist_dashboard')

    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1'

    try:
        school = request.user.methodist.school
        group_id = request.POST.get('group_id')
        group = get_object_or_404(TrainingGroup, id=group_id, school=school)

        weekday = int(request.POST.get('weekday', 0))
        if weekday < 0 or weekday > 6:
            raise ValueError('Некорректный день недели')

        def parse_time_str(val):
            parts = [int(p) for p in val.strip().split(':')]
            if len(parts) >= 2:
                return time(parts[0], parts[1])
            return time(12, 0)

        start_time = parse_time_str(request.POST.get('start_time', '15:00'))
        finish_time = parse_time_str(request.POST.get('finish_time', '16:30'))

        if finish_time <= start_time:
            raise ValueError('Время окончания должно быть позже времени начала')

        trainer_ids = request.POST.getlist('trainer_ids')
        if not trainer_ids:
            single_id = request.POST.get('trainer_id')
            if single_id:
                trainer_ids = [single_id]

        if not trainer_ids:
            raise ValueError('Выберите хотя бы одного тренера')

        selected_trainers = []
        seen_ids = set()
        for tid in trainer_ids:
            tr = get_object_or_404(Trainer.objects.select_related('user'), id=tid, school=school)
            if tr.id not in seen_ids:
                seen_ids.add(tr.id)
                selected_trainers.append(tr)

        primary_trainer = selected_trainers[0]
        training_type_id = request.POST.get('training_type_id')
        training_type = get_object_or_404(TrainingType, id=training_type_id)

        custom_arena = (request.POST.get('custom_arena') or '').strip()
        arena_id = request.POST.get('arena_id')
        arena_obj = None
        if custom_arena:
            arena_obj = None
        elif arena_id:
            arena_obj = get_object_or_404(Arena, Q(id=arena_id) & (Q(school=school) | Q(school__isnull=True)))

        week_start_raw = request.POST.get('week_start') or request.POST.get('valid_from')
        if week_start_raw:
            try:
                parsed_date = datetime.strptime(week_start_raw, '%Y-%m-%d').date()
            except ValueError:
                parsed_date = timezone.localdate()
        else:
            parsed_date = timezone.localdate()

        valid_from, valid_until = _week_bounds(parsed_date)

        for tr in selected_trainers:
            conflict_msg = _find_trainer_schedule_conflict(
                trainer=tr,
                weekday=weekday,
                start_time=start_time,
                finish_time=finish_time,
                valid_from=valid_from,
                valid_until=valid_until,
            )
            if conflict_msg:
                raise ValueError(conflict_msg)

        slot = GroupWeeklySchedule.objects.create(
            group=group,
            weekday=weekday,
            start_time=start_time,
            finish_time=finish_time,
            trainer=primary_trainer,
            training_type=training_type,
            arena=arena_obj,
            custom_arena=custom_arena or None,
            valid_from=valid_from,
            valid_until=valid_until
        )
        slot.trainers.set(selected_trainers)

        trainers_str = ", ".join([_format_trainer_name(t) for t in selected_trainers if _format_trainer_name(t)])
        arena_str = _get_arena_name(slot)

        if is_ajax:
            return JsonResponse({
                'status': 'ok',
                'slot': {
                    'id': slot.id,
                    'weekday': slot.weekday,
                    'time': f"{slot.start_time.strftime('%H:%M')} — {slot.finish_time.strftime('%H:%M')}",
                    'type': slot.training_type.name,
                    'arena': arena_str,
                    'is_custom_arena': bool(custom_arena),
                    'trainer': trainers_str,
                    'delete_url': reverse('users:methodist_delete_schedule_slot', args=[slot.id])
                }
            })

        messages.success(request, 'Занятие добавлено в расписание на неделю!')
        return redirect(f"{reverse('users:methodist_dashboard')}?group_id={group.id}&week={valid_from.strftime('%Y-%m-%d')}")

    except Exception as e:
        if is_ajax:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
        messages.error(request, f'Ошибка: {e}')
        return redirect('users:methodist_dashboard')


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_delete_schedule_slot(request, slot_id):
    if request.method == 'POST':
        school = request.user.methodist.school
        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1'

        try:
            slot = get_object_or_404(GroupWeeklySchedule, id=slot_id, group__school=school)
            group_id = slot.group.id
            slot.delete()

            if is_ajax:
                return JsonResponse({'status': 'ok'})

            messages.success(request, 'Тренировка удалена из расписания.')
            return redirect(f"{reverse('users:methodist_dashboard')}?group_id={group_id}")
        except Exception as e:
            if is_ajax:
                return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
            messages.error(request, f'Ошибка при удалении: {e}')
            return redirect('users:methodist_dashboard')

    return redirect('users:methodist_dashboard')


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def create_group_invitation(request, group_id):
    school = request.user.methodist.school
    group = get_object_or_404(TrainingGroup, id=group_id, school=school)

    GroupInvitation.objects.filter(school=school, group=group, is_active=True).update(is_active=False)
    GroupInvitation.objects.create(
        school=school,
        group=group,
        created_by=request.user,
        expires_at=None,
        is_active=True,
    )
    messages.success(request, f'Постоянная инвайт-ссылка для группы "{group.title}" успешно создана!')
    return redirect(f"{reverse('users:methodist_people')}?group_id={group.id}")


def notify_school_methodists(school, title, message):
    full_text = f"{title}: {message}" if title else message
    methodists = Methodist.objects.filter(school=school).select_related('user')
    for m in methodists:
        try:
            Notification.objects.create(
                user=m.user,
                message=full_text
            )
        except TypeError:
            try:
                Notification.objects.create(
                    recipient=m.user,
                    text=full_text
                )
            except Exception:
                pass


def join_by_invitation(request, token):
    invitation = get_object_or_404(GroupInvitation, token=token)

    if not invitation.is_valid():
        messages.error(request, 'Срок действия этой ссылки-приглашения истек.')
        return render(request, 'users/invite_invalid.html')

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        email = (request.POST.get('email') or '').strip()
        birth_date_raw = (request.POST.get('birth_date') or '').strip()
        password = request.POST.get('password') or ''
        password_confirm = request.POST.get('password_confirm') or ''

        ctx = {
            'invitation': invitation,
            'username': username,
            'first_name': first_name,
            'last_name': last_name,
            'email': email,
            'birth_date': birth_date_raw,
        }

        if password != password_confirm:
            messages.error(request, 'Пароли не совпадают.')
            return render(request, 'users/join_group.html', ctx)

        if User.objects.filter(username=username).exists():
            messages.error(request, 'Пользователь с таким логином уже существует.')
            return render(request, 'users/join_group.html', ctx)

        try:
            parsed_birth_date = datetime.strptime(birth_date_raw, '%Y-%m-%d').date()
        except ValueError:
            messages.error(request, 'Укажите корректную дату рождения.')
            return render(request, 'users/join_group.html', ctx)

        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name
            )

            Sportsman.objects.create(
                user=user,
                school=invitation.school,
                training_group=invitation.group,
                phone=None,
                parent_name=None,
                birth_date=parsed_birth_date,
                is_active=True
            )

            notify_school_methodists(
                school=invitation.school,
                title="Новый ученик",
                message=f'В группу "{invitation.group.title}" по ссылке записался {user.get_full_name() or user.username}.'
            )

        login(request, user)
        messages.success(request, f'Добро пожаловать в группу "{invitation.group.title}"!')
        return redirect('users:calendar')

    return render(request, 'users/join_group.html', {'invitation': invitation})


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_remove_sportsman(request, sportsman_id):
    if request.method != 'POST':
        return redirect('users:methodist_dashboard')

    school = request.user.methodist.school
    sportsman = get_object_or_404(Sportsman, id=sportsman_id, school=school)
    group = sportsman.training_group
    from_people = request.POST.get('from_people') == '1'

    if group:
        sportsman.training_group = None
        sportsman.save()
        messages.success(request, f'Спортсмен {sportsman.user.get_full_name() or sportsman.user.username} удален из группы "{group.title}".')
        target_url = reverse('users:methodist_people') if from_people else reverse('users:methodist_dashboard')
        return redirect(f"{target_url}?group_id={group.id}")

    return redirect('users:methodist_people' if from_people else 'users:methodist_dashboard')


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_transfer_sportsman(request, sportsman_id):
    if request.method == 'POST':
        school = request.user.methodist.school
        sportsman = get_object_or_404(Sportsman, id=sportsman_id, training_group__school=school)
        new_group_id = request.POST.get('new_group_id')
        new_group = get_object_or_404(TrainingGroup, id=new_group_id, school=school)
        from_people = request.POST.get('from_people') == '1'

        old_group_id = sportsman.training_group_id
        old_title = sportsman.training_group.title

        sportsman.training_group = new_group
        sportsman.save(update_fields=['training_group'])

        messages.success(
            request,
            f'Спортсмен {sportsman.user.get_full_name() or sportsman.user.username} успешно переведен из "{old_title}" в "{new_group.title}".'
        )
        target_url = reverse('users:methodist_people') if from_people else reverse('users:methodist_dashboard')
        return redirect(f"{target_url}?group_id={old_group_id}")

    return redirect('users:methodist_dashboard')


def join_trainer_by_invitation(request, token):
    invitation = get_object_or_404(TrainerInvitation, token=token, is_active=True)

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        first_name = request.POST.get('first_name', '')
        last_name = request.POST.get('last_name', '')
        email = request.POST.get('email', '')

        if User.objects.filter(username=username).exists():
            messages.error(request, "Этот логин уже занят. Выберите другой.")
        else:
            user = User.objects.create_user(
                username=username, password=password,
                first_name=first_name, last_name=last_name, email=email
            )
            Trainer.objects.create(user=user, school=invitation.school)

            login(request, user)

            messages.success(request, f"Добро пожаловать в спортивную школу {invitation.school.name}!")
            return redirect('home')

    return render(request, 'users/join_trainer.html', {'invitation': invitation})


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_remove_trainer(request, trainer_id):
    if request.method != 'POST':
        return redirect('users:methodist_people')

    school = request.user.methodist.school
    trainer = get_object_or_404(Trainer, id=trainer_id, school=school)

    trainer_name = trainer.user.get_full_name() or trainer.user.username

    if trainer.user:
        trainer.user.delete()
    else:
        trainer.delete()

    messages.success(request, f'Тренер {trainer_name} успешно удален из школы.')
    return redirect('users:methodist_people')


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_clear_group_schedule(request, group_id):
    if request.method == 'POST':
        school = request.user.methodist.school
        group = get_object_or_404(TrainingGroup, id=group_id, school=school)
        week_param = request.POST.get('week')

        qs = GroupWeeklySchedule.objects.filter(group=group)
        if week_param:
            try:
                ref_date = datetime.strptime(week_param, '%Y-%m-%d').date()
                w_start, w_end = _week_bounds(ref_date)
                qs = qs.filter(valid_from__lte=w_end).filter(Q(valid_until__isnull=True) | Q(valid_until__gte=w_start))
            except ValueError:
                pass

        deleted_count, _ = qs.delete()
        messages.success(
            request,
            f'Расписание группы "{group.title}" очищено (удалено занятий: {deleted_count}). Теперь можно заполнить на неделю заново!'
        )
        suffix = f"&week={week_param}" if week_param else ""
        return redirect(f"{reverse('users:methodist_dashboard')}?group_id={group.id}{suffix}")
    return redirect('users:methodist_dashboard')


def _build_attendance_report_data(school, group, period, ref_date):
    """
    Собирает матрицу и сводную статистику посещаемости группы за period ('week', 'month', 'year').
    """
    if period == 'week':
        period_start, period_end = _week_bounds(ref_date)
        period_title = f"Неделя {period_start.strftime('%d.%m.%Y')} — {period_end.strftime('%d.%m.%Y')}"
    elif period == 'year':
        period_start = date(ref_date.year, 1, 1)
        period_end = date(ref_date.year, 12, 31)
        period_title = f"{ref_date.year} год"
    else:
        period = 'month'
        last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
        period_start = date(ref_date.year, ref_date.month, 1)
        period_end = date(ref_date.year, ref_date.month, last_day)
        month_names_ru = [
            '', 'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
            'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'
        ]
        period_title = f"{month_names_ru[ref_date.month]} {ref_date.year}"

    sportsmen = list(
        Sportsman.objects.filter(
            training_group=group,
            is_active=True
        ).select_related('user').order_by('user__last_name', 'user__first_name', 'user__username')
    )

    attendances = list(
        TrainingAttendance.objects.filter(
            Q(weekly_schedule__group=group) | Q(sportsman__in=sportsmen),
            date__range=(period_start, period_end)
        ).distinct().select_related('weekly_schedule__training_type', 'sportsman')
    )

    att_by_sp_date = {}
    recorded_dates = set()
    for att in attendances:
        recorded_dates.add(att.date)
        att_by_sp_date.setdefault((att.sportsman_id, att.date), []).append(att.status)

    status_short = {'present': 'Б', 'absent': 'Н', 'excused': 'У'}

    if period in ('week', 'month'):
        rules = list(
            GroupWeeklySchedule.objects.filter(
                group=group,
                valid_from__lte=period_end,
                is_active=True
            ).filter(Q(valid_until__isnull=True) | Q(valid_until__gte=period_start))
        )
        cancelled_set = set(
            ScheduleOverride.objects.filter(
                weekly_schedule__group=group,
                date__range=(period_start, period_end),
                action='cancelled'
            ).values_list('weekly_schedule_id', 'date')
        )
        cur = period_start
        while cur <= period_end:
            wd = cur.weekday()
            for r in rules:
                if r.weekday == wd and r.valid_from <= cur and (not r.valid_until or cur <= r.valid_until):
                    if (r.id, cur) not in cancelled_set:
                        recorded_dates.add(cur)
            cur += timedelta(days=1)

        sorted_dates = sorted(recorded_dates)
        wd_short = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
        columns = [
            {'key': d, 'label': f"{wd_short[d.weekday()]} {d.strftime('%d.%m')}" if period == 'week' else d.strftime('%d.%m')}
            for d in sorted_dates
        ]

        rows = []
        for sp in sportsmen:
            cells = []
            present_cnt = 0
            absent_cnt = 0
            excused_cnt = 0

            for d in sorted_dates:
                statuses = att_by_sp_date.get((sp.id, d), [])
                for st in statuses:
                    if st == 'present':
                        present_cnt += 1
                    elif st == 'absent':
                        absent_cnt += 1
                    elif st == 'excused':
                        excused_cnt += 1

                if not statuses:
                    cells.append({'text': '—', 'code': 'empty'})
                elif len(statuses) == 1:
                    st = statuses[0]
                    cells.append({'text': status_short.get(st, '—'), 'code': st})
                else:
                    txt = "/".join(status_short.get(st, '?') for st in statuses)
                    dominant = 'absent' if 'absent' in statuses else ('excused' if 'excused' in statuses else 'present')
                    cells.append({'text': txt, 'code': dominant})

            marked_total = present_cnt + absent_cnt + excused_cnt
            rate = round((present_cnt / marked_total) * 100) if marked_total > 0 else None

            rows.append({
                'sportsman': sp,
                'full_name': sp.user.get_full_name() or sp.user.username,
                'cells': cells,
                'present': present_cnt,
                'absent': absent_cnt,
                'excused': excused_cnt,
                'total_marked': marked_total,
                'rate': rate,
            })

    else:
        short_months = ['Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек']
        columns = [{'key': m, 'label': short_months[m - 1]} for m in range(1, 13)]

        monthly_counts = {}
        for att in attendances:
            key = (att.sportsman_id, att.date.month)
            bucket = monthly_counts.setdefault(key, {'present': 0, 'absent': 0, 'excused': 0})
            if att.status in bucket:
                bucket[att.status] += 1

        rows = []
        for sp in sportsmen:
            cells = []
            present_cnt = 0
            absent_cnt = 0
            excused_cnt = 0

            for m in range(1, 13):
                bucket = monthly_counts.get((sp.id, m))
                if not bucket:
                    cells.append({'text': '—', 'code': 'empty'})
                else:
                    p, a, e = bucket['present'], bucket['absent'], bucket['excused']
                    present_cnt += p
                    absent_cnt += a
                    excused_cnt += e
                    m_tot = p + a + e
                    m_rate = round((p / m_tot) * 100) if m_tot > 0 else 0
                    code = 'present' if m_rate >= 80 else ('excused' if m_rate >= 50 else 'absent')
                    cells.append({'text': f"{m_rate}%", 'code': code})

            marked_total = present_cnt + absent_cnt + excused_cnt
            rate = round((present_cnt / marked_total) * 100) if marked_total > 0 else None

            rows.append({
                'sportsman': sp,
                'full_name': sp.user.get_full_name() or sp.user.username,
                'cells': cells,
                'present': present_cnt,
                'absent': absent_cnt,
                'excused': excused_cnt,
                'total_marked': marked_total,
                'rate': rate,
            })

    return {
        'period': period,
        'period_start': period_start,
        'period_end': period_end,
        'period_title': period_title,
        'columns': columns,
        'rows': rows,
    }


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_attendance_report(request):
    school = request.user.methodist.school
    groups = TrainingGroup.objects.filter(school=school)

    period = request.GET.get('period', 'month')
    if period not in ('week', 'month', 'year'):
        period = 'month'

    today = timezone.localdate()
    date_param = request.GET.get('date')
    if date_param:
        try:
            ref_date = datetime.strptime(date_param, '%Y-%m-%d').date()
        except ValueError:
            ref_date = today
    else:
        ref_date = today

    selected_group = None
    selected_group_id = request.GET.get('group_id')
    if not selected_group_id and groups.exists():
        selected_group = groups.first()
    elif selected_group_id:
        selected_group = get_object_or_404(TrainingGroup, id=selected_group_id, school=school)

    if period == 'week':
        w_start, _ = _week_bounds(ref_date)
        prev_date = (w_start - timedelta(days=7)).strftime('%Y-%m-%d')
        next_date = (w_start + timedelta(days=7)).strftime('%Y-%m-%d')
    elif period == 'year':
        prev_date = date(ref_date.year - 1, 1, 1).strftime('%Y-%m-%d')
        next_date = date(ref_date.year + 1, 1, 1).strftime('%Y-%m-%d')
    else:
        first_cur = date(ref_date.year, ref_date.month, 1)
        prev_month_last = first_cur - timedelta(days=1)
        prev_date = date(prev_month_last.year, prev_month_last.month, 1).strftime('%Y-%m-%d')
        next_month_first = (first_cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        next_date = next_month_first.strftime('%Y-%m-%d')

    report = None
    if selected_group:
        report = _build_attendance_report_data(school, selected_group, period, ref_date)

    context = {
        'school': school,
        'groups': groups,
        'selected_group': selected_group,
        'period': period,
        'ref_date': ref_date,
        'date_param': ref_date.strftime('%Y-%m-%d'),
        'prev_date': prev_date,
        'next_date': next_date,
        'report': report,
    }
    return render(request, 'users/methodist_attendance.html', context)


@login_required
@user_passes_test(is_methodist, login_url='users:profile')
def methodist_export_attendance_excel(request):
    school = request.user.methodist.school
    group_id = request.GET.get('group_id')
    period = request.GET.get('period', 'month')
    if period not in ('week', 'month', 'year'):
        period = 'month'

    date_param = request.GET.get('date')
    if date_param:
        try:
            ref_date = datetime.strptime(date_param, '%Y-%m-%d').date()
        except ValueError:
            ref_date = timezone.localdate()
    else:
        ref_date = timezone.localdate()

    group = get_object_or_404(TrainingGroup, id=group_id, school=school)
    report = _build_attendance_report_data(school, group, period, ref_date)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Посещаемость"

    font_title = Font(name="Calibri", size=14, bold=True, color="1F497D")
    font_header = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_bold = Font(name="Calibri", size=10, bold=True)
    font_regular = Font(name="Calibri", size=10)

    fill_header = PatternFill(start_color="198754", end_color="198754", fill_type="solid")
    fill_present = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    fill_absent = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    fill_excused = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")

    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")

    thin_border = Border(
        left=Side(style='thin', color='CCCCCC'),
        right=Side(style='thin', color='CCCCCC'),
        top=Side(style='thin', color='CCCCCC'),
        bottom=Side(style='thin', color='CCCCCC')
    )

    headers = ["№", "Спортсмен"] + [c['label'] for c in report['columns']] + ["Был", "Не был", "Уваж.", "% посещ."]
    total_cols = len(headers)
    last_col_letter = openpyxl.utils.get_column_letter(total_cols)

    ws.merge_cells(f"A1:{last_col_letter}1")
    title_cell = ws["A1"]
    title_cell.value = f"Табель посещаемости: {group.title} — {report['period_title']} ({school.name})"
    title_cell.font = font_title
    title_cell.alignment = align_center
    ws.row_dimensions[1].height = 28

    ws.append([])
    ws.append(headers)
    ws.row_dimensions[3].height = 24

    for col_idx in range(1, total_cols + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = align_center
        cell.border = thin_border

    for idx, row in enumerate(report['rows'], 1):
        rate_str = f"{row['rate']}%" if row['rate'] is not None else "—"
        row_values = [idx, row['full_name']] + [c['text'] for c in row['cells']] + [
            row['present'], row['absent'], row['excused'], rate_str
        ]
        ws.append(row_values)
        excel_row = idx + 3
        ws.row_dimensions[excel_row].height = 20

        for col_idx in range(1, total_cols + 1):
            cell = ws.cell(row=excel_row, column=col_idx)
            cell.border = thin_border
            if col_idx == 2:
                cell.alignment = align_left
                cell.font = font_bold
            else:
                cell.alignment = align_center
                cell.font = font_regular

            if 3 <= col_idx < 3 + len(report['columns']):
                code = row['cells'][col_idx - 3]['code']
                if code == 'present':
                    cell.fill = fill_present
                elif code == 'absent':
                    cell.fill = fill_absent
                elif code == 'excused':
                    cell.fill = fill_excused

    ws.column_dimensions['A'].width = 5
    ws.column_dimensions['B'].width = 28
    for c_i in range(3, 3 + len(report['columns'])):
        ws.column_dimensions[openpyxl.utils.get_column_letter(c_i)].width = 8
    for tail_i in range(3 + len(report['columns']), total_cols + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(tail_i)].width = 10

    filename = f"attendance_{group.title.replace(' ', '_')}_{period}_{ref_date.strftime('%Y%m%d')}.xlsx"
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


import json
from .models import PushSubscription


@login_required
@require_POST
def push_subscribe(request):
    try:
        data = json.loads(request.body.decode('utf-8'))
        endpoint = data.get('endpoint')
        keys = data.get('keys') or {}
        p256dh = keys.get('p256dh')
        auth = keys.get('auth')
        if not endpoint or not p256dh or not auth:
            return JsonResponse({'status': 'error', 'message': 'Invalid subscription'}, status=400)

        PushSubscription.objects.update_or_create(
            endpoint=endpoint,
            defaults={
                'user': request.user,
                'p256dh': p256dh,
                'auth': auth,
                'user_agent': (request.META.get('HTTP_USER_AGENT') or '')[:255],
            }
        )
        return JsonResponse({'status': 'ok'})
    except Exception as exc:
        return JsonResponse({'status': 'error', 'message': str(exc)}, status=400)


def service_worker(request):
    from django.http import HttpResponse
    js = """self.addEventListener('install', function (event) {
    self.skipWaiting();
});

self.addEventListener('activate', function (event) {
    event.waitUntil(self.clients.claim());
});

self.addEventListener('push', function (event) {
    let data = { title: 'NAVKA', body: 'Новое уведомление', url: '/users/notifications/' };
    if (event.data) {
        try {
            data = Object.assign(data, event.data.json());
        } catch (e) {
            data.body = event.data.text();
        }
    }
    event.waitUntil(
        self.registration.showNotification(data.title || 'NAVKA', {
            body: data.body || 'Новое уведомление',
            icon: '/static/images/app_icon_dark.png',
            badge: '/static/images/app_icon_dark.png',
            data: { url: data.url || '/users/notifications/' }
        })
    );
});

self.addEventListener('notificationclick', function (event) {
    event.notification.close();
    const targetUrl = (event.notification.data && event.notification.data.url) || '/users/notifications/';
    event.waitUntil(
        self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (clientList) {
            for (let i = 0; i < clientList.length; i++) {
                if ('focus' in clientList[i]) {
                    clientList[i].navigate(targetUrl);
                    return clientList[i].focus();
                }
            }
            if (self.clients.openWindow) {
                return self.clients.openWindow(targetUrl);
            }
        })
    );
});"""
    return HttpResponse(js, content_type='application/javascript; charset=utf-8')

