"""State retained for one hotel task, independent of its eventual room count."""


class HotelProgress:
    def __init__(self):
        self.room = None
        self.candidate = None
        self.conflict = False
        self.door_walked = False
        self.provisional = False
        self.sent = set()
        self.courtesy = []

    def new_courtesy(self, names):
        # 确认按钮重现不能证明换卡。须回到未选择状态且至少两张是新卡。
        return bool(names and self.courtesy and all(
            old and len(set(names) - set(old)) >= 2 for old in self.courtesy))

    def _reset_actions(self):
        self.sent.clear()
        self.courtesy.clear()

    def observe(self, raw):
        """Latch a number only on two consecutive fresh reads. Never infer +1."""
        stable = raw is not None and raw == self.candidate
        self.candidate = raw
        if raw is None or raw == self.room or not stable:
            return False
        if self.room is not None:
            current, total = self.room
            if not self.door_walked or raw != (current + 1, total):
                self.conflict = True
                return False
        self.room = raw
        self.door_walked = False
        # A battle/cards started provisionally after seeing the transition
        # belong to the newly verified room, not a second copy of that room.
        if not self.provisional:
            self._reset_actions()
        self.provisional = False
        return True

    def begin_provisional(self):
        if not self.provisional:
            self.provisional = True
            self._reset_actions()
