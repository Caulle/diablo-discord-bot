from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime
import re


@dataclass(frozen=True, slots=True)
class SecurityAction:
    rule: str
    reason: str
    severity: str
    timeout_seconds: int
    delete_recent_messages: bool = False


class AntiRaidService:
    MESSAGE_WINDOW_SECONDS = 6
    MESSAGE_LIMIT = 8
    DUPLICATE_WINDOW_SECONDS = 20
    DUPLICATE_LIMIT = 4
    MASS_MENTION_LIMIT = 8
    INVITE_WINDOW_SECONDS = 20
    INVITE_LIMIT = 3
    ATTACHMENT_WINDOW_SECONDS = 12
    ATTACHMENT_LIMIT = 6

    JOIN_WINDOW_SECONDS = 60
    JOIN_LIMIT = 8
    YOUNG_JOIN_LIMIT = 4
    STRICT_JOIN_LIMIT = 14
    YOUNG_ACCOUNT_SECONDS = 3 * 24 * 60 * 60
    RAID_LOCKDOWN_SECONDS = 10 * 60

    SPAM_TIMEOUT_SECONDS = 5 * 60
    DUPLICATE_TIMEOUT_SECONDS = 10 * 60
    MENTION_TIMEOUT_SECONDS = 15 * 60
    RAID_TIMEOUT_SECONDS = 10 * 60

    INVITE_PATTERN = re.compile(
        r"(?:discord(?:app)?\.com/invite|discord\.gg)/[a-z0-9-]+",
        re.IGNORECASE,
    )

    def __init__(self) -> None:
        self._message_times: dict[tuple[int, int], deque[float]] = defaultdict(deque)
        self._message_contents: dict[tuple[int, int], deque[tuple[float, str]]] = defaultdict(deque)
        self._invite_times: dict[tuple[int, int], deque[float]] = defaultdict(deque)
        self._attachment_times: dict[tuple[int, int], deque[float]] = defaultdict(deque)
        self._join_events: dict[int, deque[tuple[float, bool, int]]] = defaultdict(deque)
        self._guild_lockdown_until: dict[int, float] = {}

    def inspect_message(
        self,
        *,
        guild_id: int,
        user_id: int,
        content: str,
        mention_count: int,
        mention_everyone: bool,
        attachment_count: int,
        now: float | None = None,
    ) -> list[SecurityAction]:
        now = self._now(now)
        key = (guild_id, user_id)
        actions: list[SecurityAction] = []

        message_times = self._message_times[key]
        message_times.append(now)
        self._trim_time_deque(message_times, now, self.MESSAGE_WINDOW_SECONDS)
        if len(message_times) >= self.MESSAGE_LIMIT:
            actions.append(
                SecurityAction(
                    rule="message_spam",
                    reason=f"{len(message_times)} mensagens em {self.MESSAGE_WINDOW_SECONDS}s.",
                    severity="alta",
                    timeout_seconds=self.SPAM_TIMEOUT_SECONDS,
                    delete_recent_messages=True,
                )
            )

        normalized_content = self._normalize_content(content)
        if normalized_content:
            content_times = self._message_contents[key]
            content_times.append((now, normalized_content))
            self._trim_pair_deque(content_times, now, self.DUPLICATE_WINDOW_SECONDS)
            repeated_count = sum(1 for _, value in content_times if value == normalized_content)
            if repeated_count >= self.DUPLICATE_LIMIT:
                actions.append(
                    SecurityAction(
                        rule="duplicate_spam",
                        reason=f"Mensagem repetida {repeated_count} vezes em {self.DUPLICATE_WINDOW_SECONDS}s.",
                        severity="alta",
                        timeout_seconds=self.DUPLICATE_TIMEOUT_SECONDS,
                        delete_recent_messages=True,
                    )
                )

        if mention_everyone or mention_count >= self.MASS_MENTION_LIMIT:
            mention_reason = (
                "Tentativa de mencionar @everyone/@here."
                if mention_everyone
                else f"{mention_count} mencoes em uma unica mensagem."
            )
            actions.append(
                SecurityAction(
                    rule="mass_mention",
                    reason=mention_reason,
                    severity="critica",
                    timeout_seconds=self.MENTION_TIMEOUT_SECONDS,
                    delete_recent_messages=True,
                )
            )

        if self.INVITE_PATTERN.search(content):
            invite_times = self._invite_times[key]
            invite_times.append(now)
            self._trim_time_deque(invite_times, now, self.INVITE_WINDOW_SECONDS)
            if len(invite_times) >= self.INVITE_LIMIT:
                actions.append(
                    SecurityAction(
                        rule="invite_spam",
                        reason=f"{len(invite_times)} convites em {self.INVITE_WINDOW_SECONDS}s.",
                        severity="alta",
                        timeout_seconds=self.SPAM_TIMEOUT_SECONDS,
                        delete_recent_messages=True,
                    )
                )

        if attachment_count > 0:
            attachment_times = self._attachment_times[key]
            for _ in range(attachment_count):
                attachment_times.append(now)
            self._trim_time_deque(attachment_times, now, self.ATTACHMENT_WINDOW_SECONDS)
            if len(attachment_times) >= self.ATTACHMENT_LIMIT:
                actions.append(
                    SecurityAction(
                        rule="attachment_flood",
                        reason=f"{len(attachment_times)} anexos em {self.ATTACHMENT_WINDOW_SECONDS}s.",
                        severity="alta",
                        timeout_seconds=self.SPAM_TIMEOUT_SECONDS,
                        delete_recent_messages=True,
                    )
                )

        return actions

    def inspect_member_join(
        self,
        *,
        guild_id: int,
        user_id: int,
        account_created_at: datetime,
        now: float | None = None,
    ) -> SecurityAction | None:
        now = self._now(now)
        account_age_seconds = max(0, now - account_created_at.timestamp())
        is_young_account = account_age_seconds <= self.YOUNG_ACCOUNT_SECONDS

        join_events = self._join_events[guild_id]
        join_events.append((now, is_young_account, user_id))
        self._trim_join_deque(join_events, now, self.JOIN_WINDOW_SECONDS)

        join_count = len(join_events)
        young_join_count = sum(1 for _, is_young, _ in join_events if is_young)
        lockdown_active = self.is_guild_in_lockdown(guild_id, now=now)

        if join_count >= self.JOIN_LIMIT or young_join_count >= self.YOUNG_JOIN_LIMIT:
            self._guild_lockdown_until[guild_id] = now + self.RAID_LOCKDOWN_SECONDS
            lockdown_active = True

        if join_count >= self.STRICT_JOIN_LIMIT:
            return SecurityAction(
                rule="join_raid",
                reason=f"{join_count} entradas em {self.JOIN_WINDOW_SECONDS}s.",
                severity="critica",
                timeout_seconds=self.RAID_TIMEOUT_SECONDS,
            )

        if lockdown_active and is_young_account:
            return SecurityAction(
                rule="young_account_join_raid",
                reason=(
                    f"Onda de entradas detectada: {join_count} entradas, "
                    f"{young_join_count} contas novas em {self.JOIN_WINDOW_SECONDS}s."
                ),
                severity="critica",
                timeout_seconds=self.RAID_TIMEOUT_SECONDS,
            )

        return None

    def is_guild_in_lockdown(self, guild_id: int, *, now: float | None = None) -> bool:
        now = self._now(now)
        lockdown_until = self._guild_lockdown_until.get(guild_id)
        return lockdown_until is not None and lockdown_until > now

    @staticmethod
    def strongest_action(actions: list[SecurityAction]) -> SecurityAction | None:
        if not actions:
            return None
        severity_weight = {"baixa": 1, "media": 2, "alta": 3, "critica": 4}
        return max(
            actions,
            key=lambda action: (
                severity_weight.get(action.severity, 0),
                action.timeout_seconds,
                action.delete_recent_messages,
            ),
        )

    @staticmethod
    def _now(now: float | None) -> float:
        return datetime.now(tz=UTC).timestamp() if now is None else now

    @staticmethod
    def _normalize_content(content: str) -> str:
        normalized = " ".join(content.casefold().split())
        return normalized if len(normalized) >= 5 else ""

    @staticmethod
    def _trim_time_deque(values: deque[float], now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        while values and values[0] < cutoff:
            values.popleft()

    @staticmethod
    def _trim_pair_deque(values: deque[tuple[float, str]], now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        while values and values[0][0] < cutoff:
            values.popleft()

    @staticmethod
    def _trim_join_deque(values: deque[tuple[float, bool, int]], now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        while values and values[0][0] < cutoff:
            values.popleft()
