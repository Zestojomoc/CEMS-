/* CEMS UX Helpers: instant progress bar, hover/touch prefetch, button loading states, AJAX toggles */
(function () {
    'use strict';

    var progressBar = null;
    var progressTimer = null;

    function getProgressBar() {
        if (!progressBar) {
            progressBar = document.getElementById('cems-progress-bar');
            if (!progressBar && document.body) {
                progressBar = document.createElement('div');
                progressBar.id = 'cems-progress-bar';
                progressBar.setAttribute('aria-hidden', 'true');
                document.body.appendChild(progressBar);
            }
        }
        return progressBar;
    }

    function startProgress() {
        var bar = getProgressBar();
        if (!bar) return;
        if (progressTimer) {
            clearInterval(progressTimer);
            progressTimer = null;
        }
        bar.style.transition = 'none';
        bar.style.width = '0%';
        bar.classList.add('is-loading');
        // Force reflow before animating width
        void bar.offsetWidth;
        bar.style.transition = 'width 0.25s ease-out, opacity 0.15s ease';
        var current = 32;
        bar.style.width = current + '%';
        progressTimer = setInterval(function () {
            if (current < 88) {
                current += Math.max(1.5, (90 - current) * 0.14);
                bar.style.width = Math.min(88, current).toFixed(1) + '%';
            }
        }, 220);
    }

    function resetProgress() {
        if (progressTimer) {
            clearInterval(progressTimer);
            progressTimer = null;
        }
        if (progressBar) {
            progressBar.classList.remove('is-loading');
            progressBar.style.width = '0%';
        }
        // Restore any disabled submit buttons (e.g. bfcache back navigation)
        document.querySelectorAll('button[data-cems-orig-html]').forEach(function (btn) {
            btn.disabled = false;
            btn.removeAttribute('aria-busy');
            btn.classList.remove('opacity-75', 'cursor-wait');
            btn.innerHTML = btn.dataset.cemsOrigHtml;
            delete btn.dataset.cemsOrigHtml;
        });
    }

    function isNavigableLink(link) {
        if (!link || !link.href) return false;
        var rawHref = link.getAttribute('href') || '';
        if (!rawHref || rawHref.startsWith('#') || rawHref.startsWith('javascript:') || rawHref.startsWith('mailto:') || rawHref.startsWith('tel:')) {
            return false;
        }
        if (link.target && link.target !== '_self') return false;
        if (link.hasAttribute('download')) return false;
        try {
            var url = new URL(link.href, window.location.origin);
            if (url.origin !== window.location.origin) return false;
            if (url.pathname === window.location.pathname && url.search === window.location.search && url.hash) {
                return false;
            }
            return url;
        } catch (e) {
            return false;
        }
    }

    function shouldSkipPrefetch(url) {
        var path = url.pathname.toLowerCase();
        if (path === window.location.pathname.toLowerCase() && url.search === window.location.search) {
            return true;
        }
        return /\/(logout|export|delete|toggle|check-in)(\/|$)/.test(path);
    }

    function isDownloadPath(url) {
        return /\/export(\/|$)/i.test(url.pathname);
    }

    // 1. Smooth scroll for same-page #anchor links + instant progress bar on page navigation
    document.addEventListener('click', function (e) {
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        var link = e.target.closest('a[href]');
        if (!link) return;

        var rawHref = link.getAttribute('href') || '';
        if (rawHref.startsWith('#') && rawHref.length > 1) {
            var targetId = '';
            try {
                targetId = decodeURIComponent(rawHref.slice(1));
            } catch (err) {
                targetId = rawHref.slice(1);
            }
            var target = document.getElementById(targetId);
            if (target) {
                e.preventDefault();
                var prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
                target.scrollIntoView({ behavior: prefersReduced ? 'auto' : 'smooth', block: 'start' });
                if (window.history && window.history.replaceState) {
                    window.history.replaceState(null, '', rawHref);
                }
            }
            return;
        }

        var url = isNavigableLink(link);
        if (!url || isDownloadPath(url)) return;
        startProgress();
    });

    // 2. Hover / pointerdown / touchstart prefetching (deduped, capped at 10)
    var prefetched = new Set();
    var MAX_PREFETCH = 10;
    var hoverTimer = null;

    function canPrefetch() {
        var conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
        if (conn && (conn.saveData || /2g/.test(conn.effectiveType || ''))) return false;
        return prefetched.size < MAX_PREFETCH;
    }

    function prefetchUrl(link) {
        if (!canPrefetch()) return;
        var url = isNavigableLink(link);
        if (!url || shouldSkipPrefetch(url)) return;
        var href = url.href;
        if (prefetched.has(href)) return;
        prefetched.add(href);
        var el = document.createElement('link');
        el.rel = 'prefetch';
        el.as = 'document';
        el.href = href;
        document.head.appendChild(el);
    }

    document.addEventListener('mouseover', function (e) {
        var link = e.target.closest('a[href]');
        if (!link) return;
        if (hoverTimer) clearTimeout(hoverTimer);
        hoverTimer = setTimeout(function () {
            prefetchUrl(link);
        }, 65);
    }, { passive: true });

    document.addEventListener('mouseout', function (e) {
        if (e.target.closest('a[href]') && hoverTimer) {
            clearTimeout(hoverTimer);
            hoverTimer = null;
        }
    }, { passive: true });

    document.addEventListener('pointerdown', function (e) {
        var link = e.target.closest('a[href]');
        if (link) prefetchUrl(link);
    }, { passive: true });

    document.addEventListener('touchstart', function (e) {
        var link = e.target.closest('a[href]');
        if (link) prefetchUrl(link);
    }, { passive: true });

    // 3. Form submit loading feedback + AJAX toggles
    function setButtonLoading(btn, label) {
        if (!btn || btn.dataset.cemsOrigHtml) return;
        btn.dataset.cemsOrigHtml = btn.innerHTML;
        btn.setAttribute('aria-busy', 'true');
        btn.classList.add('opacity-75', 'cursor-wait');
        var text = label || btn.dataset.loadingText || 'Loading...';
        btn.innerHTML = '<span class="inline-flex items-center justify-center gap-2"><span class="cems-spinner" aria-hidden="true"></span><span>' + text + '</span></span>';
        // Defer disable so native form submission proceeds reliably
        setTimeout(function () {
            btn.disabled = true;
        }, 0);
    }

    async function handleAjaxToggle(form) {
        var kind = form.dataset.ajaxToggle;
        var btn = form.querySelector('button[type="submit"]');
        if (btn && btn.disabled) return;

        var csrfInput = form.querySelector('input[name="csrfmiddlewaretoken"]');
        var csrfToken = csrfInput ? csrfInput.value : '';

        if (btn) {
            btn.disabled = true;
            btn.classList.add('opacity-60', 'cursor-wait');
        }

        try {
            var actionUrl = form.getAttribute('action') || window.location.href;
            var res = await fetch(actionUrl, {
                method: 'POST',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: new FormData(form),
                credentials: 'same-origin'
            });

            if (!res.ok) throw new Error('HTTP ' + res.status);
            var data = await res.json();
            if (!data || !data.success) throw new Error('Unexpected response');

            if (kind === 'attendance-icon' && btn) {
                var attended = Boolean(data.is_attended);
                btn.classList.toggle('text-blue-600', attended);
                btn.classList.toggle('text-gray-300', !attended);
                btn.setAttribute('aria-pressed', attended ? 'true' : 'false');
                var svg = btn.querySelector('svg');
                if (svg) svg.setAttribute('fill', attended ? 'currentColor' : 'none');
            } else if (kind === 'attendance-row' && btn) {
                var isAtt = Boolean(data.is_attended);
                btn.textContent = isAtt ? 'Undo' : 'Check In';
                btn.classList.toggle('bg-gray-100', isAtt);
                btn.classList.toggle('text-gray-600', isAtt);
                btn.classList.toggle('hover:bg-gray-200', isAtt);
                btn.classList.toggle('bg-blue-600', !isAtt);
                btn.classList.toggle('text-white', !isAtt);
                btn.classList.toggle('hover:bg-blue-700', !isAtt);

                var row = form.closest('tr');
                var badge = row ? row.querySelector('[data-attendance-badge]') : null;
                if (badge) {
                    badge.textContent = isAtt ? 'Present' : 'Absent';
                    badge.classList.toggle('bg-blue-100', isAtt);
                    badge.classList.toggle('text-blue-700', isAtt);
                    badge.classList.toggle('bg-gray-100', !isAtt);
                    badge.classList.toggle('text-gray-500', !isAtt);
                }
            } else if (kind === 'announcement') {
                var active = Boolean(data.is_active);
                var card = form.closest('[data-announcement-card]');
                var statusBadge = card ? card.querySelector('[data-announcement-badge]') : null;
                if (statusBadge) {
                    statusBadge.textContent = active ? 'Active' : 'Inactive';
                    statusBadge.classList.toggle('bg-blue-100', active);
                    statusBadge.classList.toggle('text-blue-700', active);
                    statusBadge.classList.toggle('bg-gray-100', !active);
                    statusBadge.classList.toggle('text-gray-500', !active);
                }
            }
        } catch (err) {
            // Progressive enhancement fallback: normal POST submit
            if (btn) {
                btn.disabled = false;
                btn.classList.remove('opacity-60', 'cursor-wait');
            }
            form.removeAttribute('data-ajax-toggle');
            startProgress();
            HTMLFormElement.prototype.submit.call(form);
            return;
        }

        if (btn) {
            btn.disabled = false;
            btn.classList.remove('opacity-60', 'cursor-wait');
        }
    }

    document.addEventListener('submit', function (e) {
        if (e.defaultPrevented) return;
        var form = e.target;
        if (!(form instanceof HTMLFormElement)) return;

        if (form.dataset.ajaxToggle) {
            e.preventDefault();
            handleAjaxToggle(form);
            return;
        }

        startProgress();
        var submitter = e.submitter || form.querySelector('button[type="submit"][data-loading-text]');
        if (submitter && submitter.dataset.loadingText) {
            setButtonLoading(submitter, submitter.dataset.loadingText);
        }
    });

    // Also start progress when auto-submitting selects (e.g., attendance event filter)
    window.cemsStartProgress = startProgress;

    window.addEventListener('pageshow', resetProgress);
    window.addEventListener('DOMContentLoaded', resetProgress);
})();
