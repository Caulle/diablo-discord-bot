from pathlib import Path
import logging

import aiosqlite
from pydantic import BaseModel

from app.config import get_settings

logger = logging.getLogger("dashboard.settings_store")


class GuildSettingsRecord(BaseModel):
    guild_id: int
    prefix: str
    command_channel_id: str | None = None
    log_channel_id: str | None = None
    auto_role_id: str | None = None
    dj_role_id: str | None = None
    created_at: str | None = None


class LogEventOption(BaseModel):
    key: str
    category: str
    label: str
    enabled: bool


class LogSettingsRecord(BaseModel):
    events: list[LogEventOption]


class PokemonSettingsRecord(BaseModel):
    guild_id: int
    spawn_channel_id: str | None = None
    missed_spawn_cycles: int
    last_spawned_at: int | None = None
    check_interval_seconds: int
    base_spawn_chance: int
    spawn_chance_increment: int
    min_seconds_between_spawns: int
    capture_window_seconds: int


LOG_EVENT_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("member_join", "Membros", "Entrada"),
    ("member_leave", "Membros", "Saida"),
    ("member_nick_update", "Membros", "Atualizacao de apelido"),
    ("member_roles_update", "Membros", "Cargos"),
    ("member_timeout_update", "Membros", "Timeout"),
    ("user_update", "Usuarios", "Nome/avatar global"),
    ("message_create", "Mensagens", "Mensagem enviada"),
    ("message_edit", "Mensagens", "Mensagem editada"),
    ("message_delete", "Mensagens", "Mensagem apagada"),
    ("message_delete_uncached", "Mensagens", "Apagada sem cache"),
    ("message_bulk_delete", "Mensagens", "Apagada em massa"),
    ("message_attachments", "Mensagens", "Anexos"),
    ("typing", "Mensagens", "Digitando"),
    ("reaction_add", "Reacoes", "Reacao adicionada"),
    ("reaction_remove", "Reacoes", "Reacao removida"),
    ("reaction_clear", "Reacoes", "Limpar reacoes"),
    ("reaction_clear_emoji", "Reacoes", "Limpar emoji especifico"),
    ("voice_channel", "Voz", "Entrada, saida e troca de canal"),
    ("voice_mute_deaf", "Voz", "Mute e deaf"),
    ("voice_camera", "Voz", "Camera"),
    ("voice_stream", "Voz", "Transmissao"),
    ("voice_suppress", "Voz", "Suppress"),
    ("guild_update", "Servidor", "Alteracoes gerais"),
    ("channel_create", "Canais", "Canal criado"),
    ("channel_delete", "Canais", "Canal apagado"),
    ("channel_update", "Canais", "Canal editado"),
    ("channel_permissions", "Canais", "Permissoes"),
    ("channel_slowmode", "Canais", "Slowmode"),
    ("channel_pins", "Canais", "Pins"),
    ("thread_create", "Threads", "Thread criada"),
    ("thread_update", "Threads", "Thread editada"),
    ("thread_delete", "Threads", "Thread apagada"),
    ("role_create", "Cargos", "Cargo criado"),
    ("role_update", "Cargos", "Cargo editado"),
    ("role_delete", "Cargos", "Cargo apagado"),
    ("moderation_ban", "Moderacao", "Ban"),
    ("moderation_unban", "Moderacao", "Unban"),
    ("invite_create", "Convites", "Convite criado"),
    ("invite_delete", "Convites", "Convite apagado"),
    ("webhooks_update", "Webhooks", "Atualizacoes"),
    ("emoji_update", "Emojis/Figurinhas", "Emojis"),
    ("sticker_update", "Emojis/Figurinhas", "Figurinhas"),
    ("scheduled_event_create", "Eventos agendados", "Criado"),
    ("scheduled_event_update", "Eventos agendados", "Editado"),
    ("scheduled_event_delete", "Eventos agendados", "Apagado"),
    ("scheduled_event_user_add", "Eventos agendados", "Inscricao"),
    ("scheduled_event_user_remove", "Eventos agendados", "Remocao de inscricao"),
    ("admin_command_prefix", "Comandos administrativos", "Comando por prefixo"),
    ("admin_command_slash", "Comandos administrativos", "Comando slash"),
    ("gateway_generic", "Gateway generico", "Eventos novos/dificeis"),
)


DEFAULT_POKEMON_CHECK_INTERVAL_SECONDS = 300
DEFAULT_POKEMON_BASE_SPAWN_CHANCE = 10
DEFAULT_POKEMON_SPAWN_CHANCE_INCREMENT = 5
DEFAULT_POKEMON_MIN_SECONDS_BETWEEN_SPAWNS = 900
DEFAULT_POKEMON_CAPTURE_WINDOW_SECONDS = 180


def resolve_sqlite_path(database_url: str) -> Path:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ValueError("Only sqlite:/// database URLs are supported.")

    path = Path(database_url.removeprefix(prefix))
    if path.is_absolute():
        return path

    return Path(__file__).resolve().parents[4] / path


async def ensure_schema(connection: aiosqlite.Connection) -> None:
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS guild_settings (
            guild_id INTEGER PRIMARY KEY,
            prefix TEXT NOT NULL DEFAULT 'd_',
            command_channel_id INTEGER,
            log_channel_id INTEGER,
            auto_role_id INTEGER,
            dj_role_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    guild_columns = await connection.execute_fetchall("PRAGMA table_info(guild_settings)")
    guild_column_names = {column["name"] for column in guild_columns}
    if "dj_role_id" not in guild_column_names:
        await connection.execute("ALTER TABLE guild_settings ADD COLUMN dj_role_id INTEGER")
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS guild_log_event_settings (
            guild_id INTEGER NOT NULL,
            event_key TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, event_key)
        )
        """
    )
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_guild_settings (
            guild_id INTEGER PRIMARY KEY,
            spawn_channel_id INTEGER,
            missed_spawn_cycles INTEGER NOT NULL DEFAULT 0,
            last_spawned_at INTEGER,
            check_interval_seconds INTEGER NOT NULL DEFAULT 300,
            base_spawn_chance INTEGER NOT NULL DEFAULT 10,
            spawn_chance_increment INTEGER NOT NULL DEFAULT 5,
            min_seconds_between_spawns INTEGER NOT NULL DEFAULT 900,
            capture_window_seconds INTEGER NOT NULL DEFAULT 180,
            last_spawn_checked_at INTEGER
        )
        """
    )
    pokemon_columns = await connection.execute_fetchall("PRAGMA table_info(pokemon_guild_settings)")
    pokemon_column_names = {column["name"] for column in pokemon_columns}
    pokemon_migrations = {
        "check_interval_seconds": "ALTER TABLE pokemon_guild_settings ADD COLUMN check_interval_seconds INTEGER NOT NULL DEFAULT 300",
        "base_spawn_chance": "ALTER TABLE pokemon_guild_settings ADD COLUMN base_spawn_chance INTEGER NOT NULL DEFAULT 10",
        "spawn_chance_increment": "ALTER TABLE pokemon_guild_settings ADD COLUMN spawn_chance_increment INTEGER NOT NULL DEFAULT 5",
        "min_seconds_between_spawns": "ALTER TABLE pokemon_guild_settings ADD COLUMN min_seconds_between_spawns INTEGER NOT NULL DEFAULT 900",
        "capture_window_seconds": "ALTER TABLE pokemon_guild_settings ADD COLUMN capture_window_seconds INTEGER NOT NULL DEFAULT 180",
        "last_spawn_checked_at": "ALTER TABLE pokemon_guild_settings ADD COLUMN last_spawn_checked_at INTEGER",
    }
    for column_name, statement in pokemon_migrations.items():
        if column_name not in pokemon_column_names:
            await connection.execute(statement)
    await connection.commit()


async def connect() -> aiosqlite.Connection:
    db_path = resolve_sqlite_path(get_settings().bot_database_url)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = await aiosqlite.connect(db_path)
    connection.row_factory = aiosqlite.Row
    await ensure_schema(connection)
    return connection


def row_to_settings(row: aiosqlite.Row) -> GuildSettingsRecord:
    return GuildSettingsRecord(
        guild_id=row["guild_id"],
        prefix=row["prefix"],
        command_channel_id=str(row["command_channel_id"]) if row["command_channel_id"] is not None else None,
        log_channel_id=str(row["log_channel_id"]) if row["log_channel_id"] is not None else None,
        auto_role_id=str(row["auto_role_id"]) if row["auto_role_id"] is not None else None,
        dj_role_id=str(row["dj_role_id"]) if row["dj_role_id"] is not None else None,
        created_at=row["created_at"],
    )


async def ensure_guild_settings(guild_id: int, default_prefix: str = "d_") -> GuildSettingsRecord:
    db_path = resolve_sqlite_path(get_settings().bot_database_url)
    logger.info("Guild settings DB read started: guild_id=%s db_path=%s", guild_id, db_path)
    connection = await connect()
    try:
        await connection.execute(
            "INSERT OR IGNORE INTO guild_settings (guild_id, prefix) VALUES (?, ?)",
            (guild_id, default_prefix),
        )
        await connection.commit()
        async with connection.execute(
            """
            SELECT guild_id, prefix, command_channel_id, log_channel_id, auto_role_id, dj_role_id, created_at
            FROM guild_settings
            WHERE guild_id = ?
            """,
            (guild_id,),
        ) as cursor:
            row = await cursor.fetchone()
    finally:
        await connection.close()

    if row is None:
        raise RuntimeError("Failed to load guild settings.")

    settings = row_to_settings(row)
    logger.info(
        "Guild settings DB read completed: guild_id=%s prefix=%s command_channel_set=%s log_channel_set=%s auto_role_set=%s dj_role_set=%s",
        guild_id,
        settings.prefix,
        bool(settings.command_channel_id),
        bool(settings.log_channel_id),
        bool(settings.auto_role_id),
        bool(settings.dj_role_id),
    )
    return settings


async def update_guild_settings(
    guild_id: int,
    *,
    prefix: str | None = None,
    command_channel_id: int | str | None = None,
    log_channel_id: int | str | None = None,
    auto_role_id: int | str | None = None,
    dj_role_id: int | str | None = None,
    clear_command_channel: bool = False,
    clear_log_channel: bool = False,
    clear_auto_role: bool = False,
    clear_dj_role: bool = False,
) -> GuildSettingsRecord:
    await ensure_guild_settings(guild_id)
    assignments: list[str] = []
    values: list[int | str | None] = []

    if prefix is not None:
        assignments.append("prefix = ?")
        values.append(prefix)
    if command_channel_id is not None or clear_command_channel:
        assignments.append("command_channel_id = ?")
        values.append(int(command_channel_id) if command_channel_id is not None else None)
    if log_channel_id is not None or clear_log_channel:
        assignments.append("log_channel_id = ?")
        values.append(int(log_channel_id) if log_channel_id is not None else None)
    if auto_role_id is not None or clear_auto_role:
        assignments.append("auto_role_id = ?")
        values.append(int(auto_role_id) if auto_role_id is not None else None)
    if dj_role_id is not None or clear_dj_role:
        assignments.append("dj_role_id = ?")
        values.append(int(dj_role_id) if dj_role_id is not None else None)

    if assignments:
        logger.info(
            "Guild settings DB update started: guild_id=%s fields=%s",
            guild_id,
            ",".join(assignment.split(" = ", 1)[0] for assignment in assignments),
        )
        values.append(guild_id)
        connection = await connect()
        try:
            await connection.execute(
                f"UPDATE guild_settings SET {', '.join(assignments)} WHERE guild_id = ?",
                tuple(values),
            )
            await connection.commit()
        finally:
            await connection.close()
        logger.info("Guild settings DB update completed: guild_id=%s", guild_id)

    return await ensure_guild_settings(guild_id)


async def get_log_settings(guild_id: int) -> LogSettingsRecord:
    connection = await connect()
    try:
        async with connection.execute(
            """
            SELECT event_key, enabled
            FROM guild_log_event_settings
            WHERE guild_id = ?
            """,
            (guild_id,),
        ) as cursor:
            rows = await cursor.fetchall()
    finally:
        await connection.close()

    enabled_by_key = {str(row["event_key"]): bool(row["enabled"]) for row in rows}
    return LogSettingsRecord(
        events=[
            LogEventOption(
                key=key,
                category=category,
                label=label,
                enabled=enabled_by_key.get(key, True),
            )
            for key, category, label in LOG_EVENT_CATALOG
        ]
    )


async def update_log_settings(guild_id: int, enabled_by_key: dict[str, bool]) -> LogSettingsRecord:
    valid_keys = {key for key, _, _ in LOG_EVENT_CATALOG}
    invalid_keys = sorted(set(enabled_by_key) - valid_keys)
    if invalid_keys:
        raise ValueError(f"Invalid log event keys: {', '.join(invalid_keys)}")

    connection = await connect()
    try:
        for key, enabled in enabled_by_key.items():
            await connection.execute(
                """
                INSERT INTO guild_log_event_settings (guild_id, event_key, enabled, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(guild_id, event_key)
                DO UPDATE SET enabled = excluded.enabled, updated_at = CURRENT_TIMESTAMP
                """,
                (guild_id, key, 1 if enabled else 0),
            )
        await connection.commit()
    finally:
        await connection.close()

    logger.info(
        "Guild log settings DB update completed: guild_id=%s events=%s",
        guild_id,
        len(enabled_by_key),
    )
    return await get_log_settings(guild_id)


def row_to_pokemon_settings(row: aiosqlite.Row) -> PokemonSettingsRecord:
    return PokemonSettingsRecord(
        guild_id=row["guild_id"],
        spawn_channel_id=str(row["spawn_channel_id"]) if row["spawn_channel_id"] is not None else None,
        missed_spawn_cycles=row["missed_spawn_cycles"],
        last_spawned_at=row["last_spawned_at"],
        check_interval_seconds=row["check_interval_seconds"],
        base_spawn_chance=row["base_spawn_chance"],
        spawn_chance_increment=row["spawn_chance_increment"],
        min_seconds_between_spawns=row["min_seconds_between_spawns"],
        capture_window_seconds=row["capture_window_seconds"],
    )


async def ensure_pokemon_settings(guild_id: int) -> PokemonSettingsRecord:
    connection = await connect()
    try:
        await connection.execute(
            """
            INSERT OR IGNORE INTO pokemon_guild_settings (
                guild_id,
                check_interval_seconds,
                base_spawn_chance,
                spawn_chance_increment,
                min_seconds_between_spawns,
                capture_window_seconds
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                DEFAULT_POKEMON_CHECK_INTERVAL_SECONDS,
                DEFAULT_POKEMON_BASE_SPAWN_CHANCE,
                DEFAULT_POKEMON_SPAWN_CHANCE_INCREMENT,
                DEFAULT_POKEMON_MIN_SECONDS_BETWEEN_SPAWNS,
                DEFAULT_POKEMON_CAPTURE_WINDOW_SECONDS,
            ),
        )
        await connection.commit()
        async with connection.execute(
            """
            SELECT guild_id, spawn_channel_id, missed_spawn_cycles, last_spawned_at,
                   check_interval_seconds, base_spawn_chance, spawn_chance_increment,
                   min_seconds_between_spawns, capture_window_seconds
            FROM pokemon_guild_settings
            WHERE guild_id = ?
            """,
            (guild_id,),
        ) as cursor:
            row = await cursor.fetchone()
    finally:
        await connection.close()

    if row is None:
        raise RuntimeError("Failed to load pokemon guild settings.")

    settings = row_to_pokemon_settings(row)
    logger.info(
        "Pokemon settings DB read completed: guild_id=%s spawn_channel_set=%s check_interval=%s base_chance=%s increment=%s",
        guild_id,
        bool(settings.spawn_channel_id),
        settings.check_interval_seconds,
        settings.base_spawn_chance,
        settings.spawn_chance_increment,
    )
    return settings


async def update_pokemon_settings(
    guild_id: int,
    *,
    spawn_channel_id: str | None = None,
    clear_spawn_channel: bool = False,
    check_interval_seconds: int | None = None,
    base_spawn_chance: int | None = None,
    spawn_chance_increment: int | None = None,
    min_seconds_between_spawns: int | None = None,
    capture_window_seconds: int | None = None,
) -> PokemonSettingsRecord:
    await ensure_pokemon_settings(guild_id)
    assignments: list[str] = []
    values: list[int | None] = []

    if spawn_channel_id is not None or clear_spawn_channel:
        assignments.append("spawn_channel_id = ?")
        values.append(int(spawn_channel_id) if spawn_channel_id is not None else None)
    if check_interval_seconds is not None:
        assignments.append("check_interval_seconds = ?")
        values.append(check_interval_seconds)
    if base_spawn_chance is not None:
        assignments.append("base_spawn_chance = ?")
        values.append(base_spawn_chance)
    if spawn_chance_increment is not None:
        assignments.append("spawn_chance_increment = ?")
        values.append(spawn_chance_increment)
    if min_seconds_between_spawns is not None:
        assignments.append("min_seconds_between_spawns = ?")
        values.append(min_seconds_between_spawns)
    if capture_window_seconds is not None:
        assignments.append("capture_window_seconds = ?")
        values.append(capture_window_seconds)

    if assignments:
        values.append(guild_id)
        connection = await connect()
        try:
            await connection.execute(
                f"UPDATE pokemon_guild_settings SET {', '.join(assignments)} WHERE guild_id = ?",
                tuple(values),
            )
            await connection.commit()
        finally:
            await connection.close()
        logger.info("Pokemon settings DB update completed: guild_id=%s fields=%s", guild_id, len(assignments))

    return await ensure_pokemon_settings(guild_id)
