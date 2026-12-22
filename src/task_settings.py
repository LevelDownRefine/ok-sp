"""六个手动任务共用的设置布局：首屏常用项加默认收起的「高级设置」。

布局只用 OK 原生 ``sub_configs``：「高级设置」是一个开关，打开时显示其下各项。
``install()`` 在界面上补两件 OK 没有的小事，失败时保持原生行为：
展开或收起只改内存、不写配置文件，并按 ``config_tooltip`` 给行加悬停提示。
本模块不在顶层导入 OK 或 Qt。
"""

ADVANCED = '高级设置'
ADVANCED_TIP = '展开或收起不改变任何设置和运行结果；每次打开助手默认收起。'
_MARK = '_ok_sp_task_settings'


def arrange(task, common, advanced, *, descriptions=None, tips=None):
    """把设置排成「常用项 → 高级设置 → 高级项」，未归类的可见项视为错误。

    common、advanced 只列顶层键；某项自身的子项（如分类下的具体副本）跟随父项显示，不必列出。
    """
    config_type = task.config_type
    default = task.default_config
    nested = {key for spec in config_type.values() if isinstance(spec, dict)
              for keys in (spec.get('sub_configs') or {}).values()
              for key in ([keys] if isinstance(keys, str) else keys or ())}
    listed = [*common, *advanced]
    if len(set(listed)) != len(listed) or ADVANCED in listed:
        raise ValueError('设置项重复归类')
    missing = [key for key in listed if key not in default]
    if missing:
        raise ValueError(f'设置项不存在：{missing}')
    if nested & set(listed):
        raise ValueError(f'子项不能再归入首屏或高级设置：{sorted(nested & set(listed))}')
    rest = [key for key in default if key not in listed and key not in nested and key != ADVANCED]
    visible = [key for key in rest if not str(key).startswith('_')
               and not (isinstance(config_type.get(key), dict) and config_type[key].get('hidden'))]
    if visible:
        raise ValueError(f'设置项未归类：{visible}')
    ordered = {key: default[key] for key in common}
    ordered[ADVANCED] = False
    ordered.update((key, default[key]) for key in advanced)
    ordered.update((key, value) for key, value in default.items() if key not in ordered)
    default.clear()
    default.update(ordered)
    config_type[ADVANCED] = {'sub_configs': {True: list(advanced)}}
    task.advanced_keys = tuple(advanced)
    if hasattr(task, 'config_description'):
        task.config_description[ADVANCED] = f'默认收起，含 {len(advanced)} 项。'
        task.config_description.update(descriptions or {})
    task.config_tooltip = {**getattr(task, 'config_tooltip', {}), ADVANCED: ADVANCED_TIP, **(tips or {})}


def collapse(config):
    """只在内存中收起，不写文件。"""
    if config is not None and ADVANCED in config and config.get(ADVANCED) is not False:
        dict.__setitem__(config, ADVANCED, False)


def load(task, load_config, migrate=None):
    """先读原始 json 再交给 OK 加载：OK 会丢弃已改名或已删除的旧键，迁移须在此之前取值。"""
    raw = None
    if migrate is not None:
        from ok.util.config import Config
        from ok.util.file import get_relative_path, read_json_file
        raw = read_json_file(get_relative_path(Config.config_folder, f'{type(task).__name__}.json'))
    load_config()
    config = task.config
    collapse(config)
    if migrate is not None and isinstance(raw, dict):
        notes = migrate(raw, config)
        if notes:
            config.save_file()
            task.migration_notes = notes
            log = getattr(task, 'log_info', None)
            if callable(log):
                log('设置已迁移：' + '；'.join(notes))


def rename(raw, config, renames):
    """旧键改名。只在新键尚未保存且旧值类型与新默认相同时搬值，否则保持 OK 已补的默认值。"""
    notes = []
    for old, new in renames.items():
        if old in raw and new not in raw and new in config and type(raw[old]) is type(config[new]):
            if config[new] != raw[old]:
                dict.__setitem__(config, new, raw[old])
            notes.append(f'「{old}」改名为「{new}」，保留原值 {raw[old]!r}')
    return notes


def install():
    """给 OK 任务设置表单补悬停提示和不落盘的展开开关。不改 site-packages，失败时保持原生表单。"""
    try:
        from ok.ui.qt.tasks.config_form import ConfigForm
    except Exception:
        return False
    original = ConfigForm._create_config_widget
    if getattr(original, _MARK, False):
        return True

    def create(form, key, value):
        widget = original(form, key, value)
        try:
            decorate(widget, getattr(form, 'task', None), key)
        except Exception:
            pass  # 只是展示增强，不能影响原生表单
        return widget

    setattr(create, _MARK, True)
    ConfigForm._create_config_widget = create
    return True


def decorate(widget, task, key):
    tip = (getattr(task, 'config_tooltip', None) or {}).get(key)
    if tip:
        widget.setToolTip(tip)
    if key != ADVANCED or not getattr(task, 'advanced_keys', None):
        return
    config = widget.config
    title = widget.title_label.text()

    def mark(expanded):
        widget.title_label.setText(f'{title} {"▾" if expanded else "▸"}')

    def update_config(value):
        dict.__setitem__(config, key, bool(value))  # 只改内存，不写配置文件
        mark(bool(value))
        widget.value_changed.emit(value)

    native_update = widget.update_value

    def update_value():
        native_update()
        mark(config.get(key) is True)

    widget.update_config = update_config
    widget.update_value = update_value
    mark(config.get(key) is True)
