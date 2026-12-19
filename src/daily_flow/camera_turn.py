"""Shared, finite hotel camera commands for both Windows input backends."""

_FIXED = {'left': -200, 'right': 200, 'left_small': -50, 'right_small': 50}
_SWEEP = {'1000', '500', '250', '125', '62', '31', '100', '50', '25'}


def hotel_turn_delta(direction):
    if not isinstance(direction, str):
        raise RuntimeError('旅馆视角方向不明')
    step = _FIXED.get(direction)
    if step is not None:
        return step
    side, separator, amount = direction.partition('_sweep_')
    if separator and side in ('left', 'right') and amount in _SWEEP:
        return -int(amount) if side == 'left' else int(amount)
    raise RuntimeError('旅馆视角方向不明')
