import csv
import io
import os
from PIL import Image, ImageOps
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db import IntegrityError
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_time
from events.models import Event, Department
from registrations.models import Registration, Attendance
from .models import Announcement


class _Echo:
    """Pseudo-buffer that implements only write() for StreamingHttpResponse."""
    def write(self, value):
        return value


def _is_ajax(request):
    return (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('Accept', '')
    )


def is_admin(user):
    return user.is_staff


def _safe_media_stem(filename, max_len=60):
    raw_name = os.path.basename(filename or '')
    stem = os.path.splitext(raw_name)[0].strip()
    if not stem:
        stem = 'event'
    return stem[:max_len]


def _optimize_event_image(uploaded_file, max_width=1200, quality=82):
    """Resize and compress uploaded event image to RGB JPEG; fall back safely on error."""
    orig_name = getattr(uploaded_file, 'name', '') or 'event.jpg'
    stem = _safe_media_stem(orig_name)
    try:
        if hasattr(uploaded_file, 'seek') and callable(uploaded_file.seek):
            uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img.load()
        img = ImageOps.exif_transpose(img)
        if img.width > max_width:
            ratio = max_width / float(img.width)
            new_height = max(1, int(img.height * ratio))
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        has_alpha = (
            img.mode in ('RGBA', 'LA', 'PA')
            or (img.mode == 'P' and 'transparency' in img.info)
        )
        if has_alpha:
            rgba = img.convert('RGBA')
            background = Image.new('RGB', rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel('A'))
            img = background
        elif img.mode != 'RGB':
            img = img.convert('RGB')

        output = io.BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True)
        content = ContentFile(output.getvalue(), name=f'{stem}.jpg')
        content.content_type = 'image/jpeg'
        return content
    except Exception:
        try:
            if hasattr(uploaded_file, 'seek') and callable(uploaded_file.seek):
                uploaded_file.seek(0)
            raw_bytes = uploaded_file.read()
            ext = os.path.splitext(os.path.basename(orig_name))[1][:10] or '.bin'
            fallback = ContentFile(raw_bytes, name=f'{stem}{ext}')
            if getattr(uploaded_file, 'content_type', None):
                fallback.content_type = uploaded_file.content_type
            return fallback
        except Exception:
            try:
                uploaded_file.seek(0)
            except Exception:
                pass
            return uploaded_file


VALID_EVENT_STATUSES = {choice[0] for choice in Event.STATUS_CHOICES}


def _parse_event_post_data(post_data):
    """Parse and validate Event POST fields cleanly to avoid 500 errors on bad/empty inputs."""
    title = post_data.get('title', '').strip()
    description = post_data.get('description', '').strip()
    location = post_data.get('location', '').strip()

    if not title or not description or not location:
        return None, 'Title, description, and location are required.'
    if len(title) > 200 or len(location) > 200:
        return None, 'Title and location must be 200 characters or fewer.'

    date_val = parse_date(post_data.get('date', '').strip())
    time_val = parse_time(post_data.get('time', '').strip())
    if not date_val or not time_val:
        return None, 'Please provide a valid start date and start time.'

    end_date_raw = post_data.get('end_date', '').strip()
    end_date_val = parse_date(end_date_raw) if end_date_raw else None
    if end_date_raw and not end_date_val:
        return None, 'Please provide a valid end date.'

    end_time_raw = post_data.get('end_time', '').strip()
    end_time_val = parse_time(end_time_raw) if end_time_raw else None
    if end_time_raw and not end_time_val:
        return None, 'Please provide a valid end time.'

    deadline_raw = post_data.get('registration_deadline', '').strip()
    deadline_val = parse_datetime(deadline_raw) if deadline_raw else None
    if not deadline_val:
        return None, 'Please provide a valid registration deadline.'
    if timezone.is_naive(deadline_val):
        deadline_val = timezone.make_aware(deadline_val, timezone.get_current_timezone())

    limit_raw = post_data.get('participant_limit', '').strip()
    if not limit_raw:
        participant_limit = 0
    else:
        try:
            participant_limit = max(0, int(limit_raw))
        except (TypeError, ValueError):
            participant_limit = 0

    status_val = post_data.get('status', 'upcoming').strip()
    if status_val not in VALID_EVENT_STATUSES:
        status_val = 'upcoming'

    return {
        'title': title,
        'description': description,
        'date': date_val,
        'time': time_val,
        'end_date': end_date_val,
        'end_time': end_time_val,
        'location': location,
        'registration_deadline': deadline_val,
        'participant_limit': participant_limit,
        'status': status_val,
        'is_active': post_data.get('is_active') == 'on',
    }, None


@login_required
def index(request):
    event_stats = Event.objects.aggregate(
        total_events=Count('id'),
        active_events=Count('id', filter=Q(is_active=True) & ~Q(status='closed')),
    )
    reg_stats = Registration.objects.aggregate(
        total_registrations=Count('id'),
        total_attended=Count('id', filter=Q(is_attended=True)),
    )
    recent_registrations = (
        Registration.objects.select_related('event')
        .only('id', 'full_name', 'registered_at', 'event__title')[:10]
    )
    events_with_counts = (
        Event.objects.only('id', 'title', 'date')
        .annotate(reg_count=Count('registrations'))
        .order_by('-date')[:5]
    )

    total_registrations = reg_stats['total_registrations']
    total_attended = reg_stats['total_attended']
    attendance_rate = round((total_attended / total_registrations) * 100) if total_registrations else 0

    return render(request, 'dashboard/index.html', {
        'total_events': event_stats['total_events'],
        'total_registrations': total_registrations,
        'active_events': event_stats['active_events'],
        'total_attended': total_attended,
        'attendance_rate': attendance_rate,
        'recent_registrations': recent_registrations,
        'events_with_counts': events_with_counts,
    })


# ── Event CRUD ──────────────────────────────────────────────

@login_required
def manage_events(request):
    events_qs = (
        Event.objects.defer('description')
        .annotate(reg_count=Count('registrations'))
        .order_by('-created_at')
    )
    paginator = Paginator(events_qs, 25)
    events = paginator.get_page(request.GET.get('page'))
    return render(request, 'dashboard/events.html', {
        'events': events,
        'total_count': paginator.count,
    })


@login_required
def event_create(request):
    if request.method == 'POST':
        parsed, error = _parse_event_post_data(request.POST)
        if error:
            messages.error(request, error)
            return render(request, 'dashboard/event_form.html')

        event = Event(**parsed)
        if 'image' in request.FILES and request.FILES['image']:
            event.image = _optimize_event_image(request.FILES['image'])
        event.save()
        messages.success(request, f'Event "{event.title}" created successfully!')
        return redirect('dashboard:manage_events')
    return render(request, 'dashboard/event_form.html')


@login_required
def event_edit(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if request.method == 'POST':
        parsed, error = _parse_event_post_data(request.POST)
        if error:
            messages.error(request, error)
            return render(request, 'dashboard/event_form.html', {'event': event})

        for field, value in parsed.items():
            setattr(event, field, value)
        if 'image' in request.FILES and request.FILES['image']:
            event.image = _optimize_event_image(request.FILES['image'])
        event.save()
        messages.success(request, f'Event "{event.title}" updated successfully!')
        return redirect('dashboard:manage_events')
    return render(request, 'dashboard/event_form.html', {'event': event})


@login_required
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if request.method == 'POST':
        title = event.title
        event.delete()
        messages.success(request, f'Event "{title}" deleted successfully!')
    return redirect('dashboard:manage_events')


# ── Registrations ───────────────────────────────────────────

@login_required
def registrations_list(request):
    registrations_qs = Registration.objects.select_related('event', 'department').only(
        'id', 'full_name', 'email', 'year_level', 'section', 'is_attended',
        'registered_at', 'event__id', 'event__title', 'department__id', 'department__code',
    )

    # Filters
    event_id = request.GET.get('event')
    department_id = request.GET.get('department')
    year = request.GET.get('year')
    section = request.GET.get('section')
    search = request.GET.get('search', '')

    if event_id:
        registrations_qs = registrations_qs.filter(event_id=event_id)
    if department_id:
        registrations_qs = registrations_qs.filter(department_id=department_id)
    if year:
        registrations_qs = registrations_qs.filter(year_level=year)
    if section:
        registrations_qs = registrations_qs.filter(section__icontains=section)
    if search:
        registrations_qs = registrations_qs.filter(
            Q(full_name__icontains=search) | Q(email__icontains=search)
        )

    paginator = Paginator(registrations_qs, 25)
    registrations = paginator.get_page(request.GET.get('page'))

    events = Event.objects.only('id', 'title')
    departments = Department.objects.only('id', 'code')

    return render(request, 'dashboard/registrations.html', {
        'registrations': registrations,
        'total_count': paginator.count,
        'events': events,
        'departments': departments,
        'filters': {
            'event': event_id or '',
            'department': department_id or '',
            'year': year or '',
            'section': section or '',
            'search': search,
        }
    })


@login_required
def registration_delete(request, pk):
    reg = get_object_or_404(Registration, pk=pk)
    if request.method == 'POST':
        reg.delete()
        messages.success(request, 'Registration deleted.')
    return redirect('dashboard:registrations')


@login_required
def export_csv(request):
    registrations = Registration.objects.select_related('event', 'department').only(
        'full_name', 'email', 'year_level', 'section', 'contact_number',
        'is_attended', 'registered_at', 'event__title', 'department__code',
    )

    event_id = request.GET.get('event')
    if event_id:
        registrations = registrations.filter(event_id=event_id)

    def excel_text(value):
        if value in (None, ''):
            return ''
        return f'\t{value}'

    def row_stream():
        writer = csv.writer(_Echo())
        yield '\ufeff'
        yield writer.writerow([
            'Full Name', 'Email', 'Department', 'Year Level', 'Section',
            'Contact', 'Event', 'Attended', 'Registered At',
        ])
        for r in registrations.iterator(chunk_size=1000):
            yield writer.writerow([
                r.full_name, r.email or '', r.department.code, r.year_level,
                r.section, excel_text(r.contact_number), r.event.title,
                'Yes' if r.is_attended else 'No',
                excel_text(r.registered_at.strftime('%Y-%m-%d %H:%M')),
            ])

    response = StreamingHttpResponse(row_stream(), content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="registrations.csv"'
    return response


# ── Attendance ──────────────────────────────────────────────

@login_required
def attendance_page(request):
    events = list(Event.objects.only('id', 'title'))
    event_id = request.GET.get('event')
    registrations = None
    selected_event = None
    total_count = 0

    if event_id:
        try:
            event_id_int = int(event_id)
        except (TypeError, ValueError):
            raise Http404("Event not found")
        selected_event = next((e for e in events if e.pk == event_id_int), None)
        if selected_event is None:
            raise Http404("Event not found")

        registrations_qs = (
            Registration.objects.filter(event_id=selected_event.pk)
            .select_related('department')
            .only('id', 'full_name', 'year_level', 'section', 'is_attended', 'registered_at', 'department__code')
        )
        paginator = Paginator(registrations_qs, 25)
        registrations = paginator.get_page(request.GET.get('page'))
        total_count = paginator.count

    return render(request, 'dashboard/attendance.html', {
        'events': events,
        'registrations': registrations,
        'selected_event': selected_event,
        'total_count': total_count,
    })


@login_required
def check_in(request):
    if request.method == 'POST':
        code = request.POST.get('code', '').strip()
        # Support both full QR string and plain code
        if code.startswith('CEMS-REG-'):
            code = code.replace('CEMS-REG-', '')

        try:
            registration = (
                Registration.objects.select_related('event')
                .only('id', 'full_name', 'is_attended', 'event__title')
                .get(registration_code=code)
            )
            if registration.is_attended:
                return JsonResponse({'status': 'already', 'name': registration.full_name})

            registration.is_attended = True
            registration.save(update_fields=['is_attended'])
            Attendance.objects.bulk_create([Attendance(registration=registration)], ignore_conflicts=True)
            return JsonResponse({'status': 'success', 'name': registration.full_name, 'event': registration.event.title})
        except Registration.DoesNotExist:
            return JsonResponse({'status': 'not_found'})

    return JsonResponse({'status': 'error'}, status=400)


@login_required
def toggle_attendance(request, pk):
    if request.method == 'POST':
        reg = get_object_or_404(Registration.objects.only('id', 'full_name', 'is_attended'), pk=pk)
        reg.is_attended = not reg.is_attended
        reg.save(update_fields=['is_attended'])
        if reg.is_attended:
            Attendance.objects.bulk_create([Attendance(registration=reg)], ignore_conflicts=True)
        else:
            Attendance.objects.filter(registration=reg).delete()

        if _is_ajax(request):
            return JsonResponse({
                'success': True,
                'is_attended': reg.is_attended,
                'registration_id': reg.pk,
            })
        messages.success(request, f"Attendance updated for {reg.full_name}.")
    return redirect(request.META.get('HTTP_REFERER', 'dashboard:attendance'))


# ── Analytics ───────────────────────────────────────────────

@login_required
def analytics(request):
    events = list(
        Event.objects.only('id', 'title', 'status', 'date')
        .annotate(reg_count=Count('registrations'))
        .order_by('-date')
    )
    dept_stats = list(
        Department.objects.annotate(reg_count=Count('registrations')).order_by('-reg_count')
    )

    events_asc = list(reversed(events))
    chart_data = {
        'event_labels': [e.title[:25] for e in events_asc],
        'event_counts': [e.reg_count for e in events_asc],
        'dept_labels': [d.code for d in dept_stats],
        'dept_counts': [d.reg_count for d in dept_stats],
    }

    return render(request, 'dashboard/analytics.html', {
        'events': events,
        'dept_stats': dept_stats,
        'chart_data': chart_data,
    })


@login_required
def analytics_data(request):
    events = list(
        Event.objects.only('id', 'title', 'date')
        .annotate(reg_count=Count('registrations'))
        .order_by('date')
    )
    departments = list(
        Department.objects.only('id', 'code')
        .annotate(reg_count=Count('registrations'))
        .order_by('-reg_count')
    )

    event_counts = [e.reg_count for e in events]
    dept_counts = [d.reg_count for d in departments]

    return JsonResponse({
        'event_labels': [e.title[:25] for e in events],
        'event_data': event_counts,
        'event_counts': event_counts,
        'dept_labels': [d.code for d in departments],
        'dept_data': dept_counts,
        'dept_counts': dept_counts,
    })


# ── Announcements ──────────────────────────────────────────

@login_required
def announcements(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            Announcement.objects.create(
                title=request.POST['title'],
                content=request.POST['content'],
                is_active=request.POST.get('is_active') == 'on',
            )
            messages.success(request, 'Announcement created!')
        elif action == 'delete':
            Announcement.objects.filter(pk=request.POST.get('pk')).delete()
            messages.success(request, 'Announcement deleted!')
        elif action == 'toggle':
            ann = get_object_or_404(Announcement.objects.only('id', 'is_active'), pk=request.POST.get('pk'))
            ann.is_active = not ann.is_active
            ann.save(update_fields=['is_active'])
            if _is_ajax(request):
                return JsonResponse({
                    'success': True,
                    'is_active': ann.is_active,
                    'announcement_id': ann.pk,
                })
            messages.success(request, f'Announcement {"activated" if ann.is_active else "deactivated"}!')
        return redirect('dashboard:announcements')

    announcements_qs = Announcement.objects.all()
    paginator = Paginator(announcements_qs, 25)
    all_announcements = paginator.get_page(request.GET.get('page'))
    return render(request, 'dashboard/announcements.html', {
        'announcements': all_announcements,
        'total_count': paginator.count,
    })


# ── Departments CRUD ───────────────────────────────────────

@login_required
@user_passes_test(is_admin)
def departments_manage(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            name = request.POST.get('name', '').strip()
            code = request.POST.get('code', '').strip().upper()
            if not name or not code:
                messages.error(request, 'Both department name and code are required.')
            elif len(name) > 150 or len(code) > 20:
                messages.error(request, 'Department name (max 150) or code (max 20) is too long.')
            elif Department.objects.filter(Q(name__iexact=name) | Q(code__iexact=code)).exists():
                messages.error(request, f'A department with name "{name}" or code "{code}" already exists.')
            else:
                try:
                    Department.objects.create(name=name, code=code)
                    messages.success(request, f'Department "{code} - {name}" created successfully!')
                except IntegrityError:
                    messages.error(request, f'A department with name "{name}" or code "{code}" already exists.')
        elif action == 'edit':
            dept_id = request.POST.get('dept_id')
            name = request.POST.get('name', '').strip()
            code = request.POST.get('code', '').strip().upper()
            try:
                dept_pk = int(dept_id)
            except (TypeError, ValueError):
                messages.error(request, 'Invalid department selected.')
                return redirect('dashboard:departments')

            dept = get_object_or_404(Department, pk=dept_pk)
            if not name or not code:
                messages.error(request, 'Both department name and code are required.')
            elif len(name) > 150 or len(code) > 20:
                messages.error(request, 'Department name (max 150) or code (max 20) is too long.')
            elif Department.objects.filter(Q(name__iexact=name) | Q(code__iexact=code)).exclude(pk=dept.pk).exists():
                messages.error(request, f'Another department with name "{name}" or code "{code}" already exists.')
            else:
                try:
                    dept.name = name
                    dept.code = code
                    dept.save(update_fields=['name', 'code'])
                    messages.success(request, f'Department "{dept.code} - {dept.name}" updated successfully!')
                except IntegrityError:
                    messages.error(request, f'Another department with name "{name}" or code "{code}" already exists.')
        elif action == 'delete':
            dept_id = request.POST.get('dept_id')
            try:
                dept_pk = int(dept_id)
            except (TypeError, ValueError):
                messages.error(request, 'Invalid department selected.')
                return redirect('dashboard:departments')

            dept = get_object_or_404(Department, pk=dept_pk)
            if dept.registrations.exists():
                messages.error(
                    request,
                    f'Cannot delete "{dept.code} - {dept.name}" because it has linked registrations.'
                )
            else:
                label = f'{dept.code} - {dept.name}'
                dept.delete()
                messages.success(request, f'Department "{label}" deleted successfully!')
        return redirect('dashboard:departments')

    departments = list(
        Department.objects.annotate(reg_count=Count('registrations')).order_by('name')
    )
    return render(request, 'dashboard/departments.html', {
        'departments': departments,
        'total_count': len(departments),
    })
