"""State retained for one hotel task, independent of its eventual room count."""


class HotelProgress:
    def __init__(self):
        self.room = None
        self.candidate = None
        self.conflict = False
        self.door_walked = False
        self.provisional = False
        self.sent = set()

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
            self.sent.clear()
        self.provisional = False
        return True

    def begin_provisional(self):
        if not self.provisional:
            self.provisional = True
            self.sent.clear()
