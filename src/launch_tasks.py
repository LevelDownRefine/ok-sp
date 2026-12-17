"""List the native entries supported by files in this installation; no input."""
from pathlib import Path

ACTIVITIES = (
    ('咖啡工坊', 'coffee', 'CoffeeTask'),
    ('红藤秘弈', 'vine', 'VineTask'),
    ('皇家骑术竞技赛', 'ride', 'RidingTask'),
)
COMBAT = ('src.tasks.CombatTask', 'CombatTask')
TRAINING = ('src.tasks.TrainingTask', 'TrainingTask')
PHASE = ('src.tasks.PhaseTask', 'PhaseTask')


def assets_for_entries(folder='assets/templates'):
    folder = Path(folder)
    def has(prefix):
        return any(path.is_file() for path in folder.glob(f'sp_auto_{prefix}_*.png'))
    common = (folder / 'sp_auto_hud_h.png').is_file()
    return {label: has(prefix) for label, prefix, _ in ACTIVITIES} | {
        '自动战斗': has('combat_clock'), '自动历练': has('combat_clock') and has('training_level'),
        '阶段计划领取（实验）': common,
    }


def extend_entries(entries, *, folder='assets/templates', combat=False, activities=False):
    if not any(name == 'GameEstateTask' for _, name in entries):
        return entries
    if combat:
        return [list(COMBAT)]
    ready = assets_for_entries(folder)
    result = [] if activities else list(entries)
    result.extend(['src.tasks.ActivityTask', name]
                  for label, _, name in ACTIVITIES if activities or ready[label])
    if not activities and ready['自动战斗']:
        result.append(list(COMBAT))
        if ready['自动历练']:
            result.append(list(TRAINING))
    if not activities and ready['阶段计划领取（实验）']:
        result.append(list(PHASE))
    return result


def asset_report(folder='assets/templates'):
    lines = ['本地模板检查：只检查任务能否出现在列表，不代表模板齐全或已实机验证。']
    for name, present in assets_for_entries(folder).items():
        lines.append(f'{name}：' + ('检测到入口模板' if present else '缺少入口模板'))
    lines.append('公开包不附带私人识别素材。当前自动输入模块仍以 1920×1080 客户区为验收基线。')
    return '\n'.join(lines)
