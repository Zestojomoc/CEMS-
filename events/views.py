from django.shortcuts import render, get_object_or_404
from django.core.paginator import Paginator
from django.db.models import Count
from .models import Department, Event
from dashboard.models import Announcement


def home(request):
    active_events_qs = Event.objects.filter(is_active=True).exclude(status='closed')
    upcoming_events = (
        active_events_qs
        .annotate(_reg_count=Count('registrations'))
        .order_by('-date', '-time')
        .defer('description')[:6]
    )
    total_events_count = active_events_qs.count()
    department_count = Department.objects.count()
    announcements = Announcement.objects.filter(is_active=True)[:3]
    return render(request, 'events/home.html', {
        'events': upcoming_events,
        'announcements': announcements,
        'department_count': department_count,
        'total_events_count': total_events_count,
    })


def event_list(request):
    events_qs = (
        Event.objects.filter(is_active=True)
        .annotate(_reg_count=Count('registrations'))
        .order_by('-date', '-time')
    )
    status_filter = request.GET.get('status', '')
    if status_filter:
        events_qs = events_qs.filter(status=status_filter)

    paginator = Paginator(events_qs, 12)
    events_page = paginator.get_page(request.GET.get('page'))

    return render(request, 'events/event_list.html', {
        'events': events_page,
        'total_count': paginator.count,
        'status_filter': status_filter,
    })


def event_detail(request, pk):
    event = get_object_or_404(
        Event.objects.annotate(_reg_count=Count('registrations')),
        pk=pk,
        is_active=True,
    )
    return render(request, 'events/event_detail.html', {'event': event})
