"""Restore only verified, still-live game windows; never guess a replacement."""
import sys


def describe(target):
    from .game import identity, window_pid
    if not target or len(target) < 2:
        return None
    hwnd, pid = target[:2]
    path = identity(hwnd)
    if not path or not pid or window_pid(hwnd) != pid:
        return None
    return [hwnd, pid, path]


def resolve(saved):
    if not isinstance(saved, list) or len(saved) != 3:
        return None
    if type(saved[0]) is not int or type(saved[1]) is not int or not isinstance(saved[2], str):
        return None
    return tuple(saved[:2]) if describe(saved[:2]) == saved else None


def capture(app):
    state = app.ui_state
    if sys.platform != 'win32':
        return
    monitors = {}
    for name in ('天地', '梦魇夜叉'):
        entry = app.pages.get(name)
        if not entry:
            continue
        page = entry[1]
        bound = app.monitor_control.bound.get(name)
        try:
            target = describe(page.target or (bound[1] if bound else None))
            if target:
                monitors[name] = {'window': target, 'running': bool(page.target and page.stop_event),
                                  'status_bound': bool(page.keys and page.keys.target)}
        except Exception:
            state.log.exception('Cannot capture monitor %s', name)
    state.data['session.monitors'] = monitors
    hot = app.pages.get('快捷键')
    if hot:
        page = hot[1]
        state.data['session.fixed'] = bool(page.fixed.get())
        state.data['session.pair'] = {}
        for side, target in (page.pair or {}).items():
            try:
                saved = describe(target)
                if saved:
                    state.data['session.pair'][side] = saved
            except Exception:
                state.log.exception('Cannot capture hotkey window %s', side)
    state.log.info('Captured session before shutdown')


def restore(app):
    if sys.platform != 'win32':
        return
    state = app.ui_state
    monitors = state.data.get('session.monitors', {})
    suspended = app.spawns.suspended
    if isinstance(monitors, dict):
        for name in ('天地', '梦魇夜叉'):
            saved = monitors.get(name)
            if not isinstance(saved, dict):
                continue
            try:
                target = resolve(saved.get('window'))
                if not target:
                    state.log.info('Skipped stale monitor binding %s', name)
                    continue
                page = app.ensure_page(name)
                if saved.get('running') is True:
                    page.begin(None, bound_target=target, restoring=True)
                else:
                    app.monitor_control.bind(page, target)
                    if saved.get('status_bound') is True and page.keys:
                        page.attach_status(target)
                state.log.info('Restored monitor %s', name)
            except Exception:
                state.log.exception('Cannot restore monitor %s', name)
    if suspended:
        app.spawns.suspend()
    if state.data.get('session.fixed') is True:
        try:
            page = app.ensure_page('快捷键')
            page.fixed.set(True)
            page.change_pair()
            pair = state.data.get('session.pair', {})
            if isinstance(pair, dict):
                for side in ('A', 'B'):
                    saved = pair.get(side)
                    target = resolve(saved)
                    if target and not any(v[0] == target[0] for v in page.pair.values()):
                        page.pair[side] = (*target, saved[2])
            page.pair_hint.configure(text='  '.join(f'{k} · {page.pair[k][0] if k in page.pair else "未绑定"}' for k in 'AB'))
        except Exception:
            state.log.exception('Cannot restore fixed hotkey windows')
