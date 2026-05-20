from __future__ import annotations

from bot.database.connection import Database


async def initialize_schema(database: Database) -> None:
    await database.execute(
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
    columns = await database.fetchall("PRAGMA table_info(guild_settings)")
    column_names = {column["name"] for column in columns}
    if "prefix" not in column_names:
        await database.execute(
            "ALTER TABLE guild_settings ADD COLUMN prefix TEXT NOT NULL DEFAULT 'd_'"
        )
    if "command_channel_id" not in column_names:
        await database.execute(
            "ALTER TABLE guild_settings ADD COLUMN command_channel_id INTEGER"
        )
    if "log_channel_id" not in column_names:
        await database.execute(
            "ALTER TABLE guild_settings ADD COLUMN log_channel_id INTEGER"
        )
    if "auto_role_id" not in column_names:
        await database.execute(
            "ALTER TABLE guild_settings ADD COLUMN auto_role_id INTEGER"
        )
    if "dj_role_id" not in column_names:
        await database.execute(
            "ALTER TABLE guild_settings ADD COLUMN dj_role_id INTEGER"
        )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profiles (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            description TEXT NOT NULL DEFAULT 'Vegetando.',
            embed_color INTEGER,
            featured_pokemon_capture_id INTEGER,
            total_xp INTEGER NOT NULL DEFAULT 10,
            total_messages INTEGER NOT NULL DEFAULT 0,
            total_call_joins INTEGER NOT NULL DEFAULT 0,
            last_message_xp_at INTEGER,
            total_voice_seconds INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS global_user_profiles (
            user_id INTEGER PRIMARY KEY,
            description TEXT NOT NULL DEFAULT 'Vegetando.',
            embed_color INTEGER,
            featured_pokemon_capture_id INTEGER,
            total_messages INTEGER NOT NULL DEFAULT 0,
            total_call_joins INTEGER NOT NULL DEFAULT 0,
            total_voice_seconds INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    global_profile_columns = await database.fetchall("PRAGMA table_info(global_user_profiles)")
    global_profile_column_names = {column["name"] for column in global_profile_columns}
    if "embed_color" not in global_profile_column_names:
        await database.execute(
            "ALTER TABLE global_user_profiles ADD COLUMN embed_color INTEGER"
        )
    if "featured_pokemon_capture_id" not in global_profile_column_names:
        await database.execute(
            "ALTER TABLE global_user_profiles ADD COLUMN featured_pokemon_capture_id INTEGER"
        )
    profile_columns = await database.fetchall("PRAGMA table_info(user_profiles)")
    profile_column_names = {column["name"] for column in profile_columns}
    if "embed_color" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN embed_color INTEGER"
        )
    if "featured_pokemon_capture_id" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN featured_pokemon_capture_id INTEGER"
        )
    if "total_messages" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN total_messages INTEGER NOT NULL DEFAULT 0"
        )
    if "total_call_joins" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN total_call_joins INTEGER NOT NULL DEFAULT 0"
        )
    await database.execute(
        """
        INSERT OR IGNORE INTO global_user_profiles (
            user_id,
            description,
            embed_color,
            featured_pokemon_capture_id,
            total_messages,
            total_call_joins,
            total_voice_seconds,
            created_at,
            updated_at
        )
        SELECT
            user_id,
            COALESCE(NULLIF(MAX(description), ''), 'Vegetando.'),
            MAX(embed_color),
            MAX(featured_pokemon_capture_id),
            SUM(total_messages),
            SUM(total_call_joins),
            SUM(total_voice_seconds),
            MIN(created_at),
            CURRENT_TIMESTAMP
        FROM user_profiles
        GROUP BY user_id
        """
    )
    profile_columns = await database.fetchall("PRAGMA table_info(user_profiles)")
    profile_column_names = {column["name"] for column in profile_columns}
    if "last_message_xp_at" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN last_message_xp_at INTEGER"
        )
    if "embed_color" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN embed_color INTEGER"
        )
    if "featured_pokemon_capture_id" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN featured_pokemon_capture_id INTEGER"
        )
    if "total_messages" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN total_messages INTEGER NOT NULL DEFAULT 0"
        )
    if "total_call_joins" not in profile_column_names:
        await database.execute(
            "ALTER TABLE user_profiles ADD COLUMN total_call_joins INTEGER NOT NULL DEFAULT 0"
        )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS active_voice_sessions (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            started_at INTEGER NOT NULL,
            last_xp_awarded_at INTEGER NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    voice_session_columns = await database.fetchall("PRAGMA table_info(active_voice_sessions)")
    voice_session_column_names = {column["name"] for column in voice_session_columns}
    if "last_xp_awarded_at" not in voice_session_column_names:
        await database.execute(
            "ALTER TABLE active_voice_sessions ADD COLUMN last_xp_awarded_at INTEGER NOT NULL DEFAULT 0"
        )
    await database.execute(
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
    pokemon_settings_columns = await database.fetchall("PRAGMA table_info(pokemon_guild_settings)")
    pokemon_settings_column_names = {column["name"] for column in pokemon_settings_columns}
    pokemon_settings_migrations = {
        "check_interval_seconds": "ALTER TABLE pokemon_guild_settings ADD COLUMN check_interval_seconds INTEGER NOT NULL DEFAULT 300",
        "base_spawn_chance": "ALTER TABLE pokemon_guild_settings ADD COLUMN base_spawn_chance INTEGER NOT NULL DEFAULT 10",
        "spawn_chance_increment": "ALTER TABLE pokemon_guild_settings ADD COLUMN spawn_chance_increment INTEGER NOT NULL DEFAULT 5",
        "min_seconds_between_spawns": "ALTER TABLE pokemon_guild_settings ADD COLUMN min_seconds_between_spawns INTEGER NOT NULL DEFAULT 900",
        "capture_window_seconds": "ALTER TABLE pokemon_guild_settings ADD COLUMN capture_window_seconds INTEGER NOT NULL DEFAULT 180",
        "last_spawn_checked_at": "ALTER TABLE pokemon_guild_settings ADD COLUMN last_spawn_checked_at INTEGER",
    }
    for column_name, statement in pokemon_settings_migrations.items():
        if column_name not in pokemon_settings_column_names:
            await database.execute(statement)
    await database.execute(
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
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS active_pokemon_spawns (
            guild_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            pokemon_id INTEGER NOT NULL,
            pokemon_name TEXT NOT NULL,
            image_url TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS user_pokemon_captures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            pokemon_id INTEGER NOT NULL,
            pokemon_name TEXT NOT NULL,
            image_url TEXT NOT NULL,
            rarity TEXT NOT NULL DEFAULT 'common',
            is_shiny INTEGER NOT NULL DEFAULT 0,
            captured_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    pokemon_capture_columns = await database.fetchall("PRAGMA table_info(user_pokemon_captures)")
    pokemon_capture_column_names = {column["name"] for column in pokemon_capture_columns}
    if "rarity" not in pokemon_capture_column_names:
        await database.execute(
            "ALTER TABLE user_pokemon_captures ADD COLUMN rarity TEXT NOT NULL DEFAULT 'common'"
        )
    if "is_shiny" not in pokemon_capture_column_names:
        await database.execute(
            "ALTER TABLE user_pokemon_captures ADD COLUMN is_shiny INTEGER NOT NULL DEFAULT 0"
        )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_dollar_accounts (
            user_id INTEGER PRIMARY KEY,
            balance INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_dollar_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            balance_after INTEGER NOT NULL,
            source TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_species_dust (
            user_id INTEGER NOT NULL,
            pokemon_id INTEGER NOT NULL,
            pokemon_name TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (user_id, pokemon_id)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_species_dust_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            pokemon_id INTEGER NOT NULL,
            pokemon_name TEXT NOT NULL,
            amount INTEGER NOT NULL,
            balance_after INTEGER NOT NULL,
            source TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_user_items (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            item_key TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (guild_id, user_id, item_key)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_user_moves (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            move_name TEXT NOT NULL,
            unlocked_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (guild_id, user_id, move_name)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS pokemon_capture_moves (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            capture_id INTEGER NOT NULL,
            move_name TEXT NOT NULL,
            unlocked_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (guild_id, user_id, capture_id, move_name)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS economy_accounts (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            balance INTEGER NOT NULL DEFAULT 0,
            last_daily_at INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    economy_columns = await database.fetchall("PRAGMA table_info(economy_accounts)")
    economy_column_names = {column["name"] for column in economy_columns}
    if "last_daily_at" not in economy_column_names:
        await database.execute(
            "ALTER TABLE economy_accounts ADD COLUMN last_daily_at INTEGER"
        )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS economy_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            balance_after INTEGER NOT NULL,
            source TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS flappy_game_claims (
            nonce TEXT PRIMARY KEY,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            reward INTEGER NOT NULL,
            claimed_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS fishing_profiles (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            has_upgraded_rod INTEGER NOT NULL DEFAULT 0,
            has_harpoon INTEGER NOT NULL DEFAULT 0,
            last_fished_at INTEGER,
            failed_fishing_attempts INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    fishing_columns = await database.fetchall("PRAGMA table_info(fishing_profiles)")
    fishing_column_names = {column["name"] for column in fishing_columns}
    if "failed_fishing_attempts" not in fishing_column_names:
        await database.execute(
            "ALTER TABLE fishing_profiles ADD COLUMN failed_fishing_attempts INTEGER NOT NULL DEFAULT 0"
        )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS horse_race_profiles (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            last_raced_at INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS demonic_bet_profiles (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            last_bet_at INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS user_achievements (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            achievement_key TEXT NOT NULL,
            unlocked_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (guild_id, user_id, achievement_key)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS global_user_achievements (
            user_id INTEGER NOT NULL,
            achievement_key TEXT NOT NULL,
            unlocked_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (user_id, achievement_key)
        )
        """
    )
    await database.execute(
        """
        INSERT OR IGNORE INTO global_user_achievements (
            user_id,
            achievement_key,
            unlocked_at
        )
        SELECT
            user_id,
            achievement_key,
            MIN(unlocked_at)
        FROM user_achievements
        GROUP BY user_id, achievement_key
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS user_reputation_votes (
            guild_id INTEGER NOT NULL,
            target_user_id INTEGER NOT NULL,
            voter_user_id INTEGER NOT NULL,
            vote_value INTEGER NOT NULL,
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (guild_id, target_user_id, voter_user_id)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS global_user_reputation_votes (
            target_user_id INTEGER NOT NULL,
            voter_user_id INTEGER NOT NULL,
            vote_value INTEGER NOT NULL,
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (target_user_id, voter_user_id)
        )
        """
    )
    await database.execute(
        """
        INSERT OR REPLACE INTO global_user_reputation_votes (
            target_user_id,
            voter_user_id,
            vote_value,
            updated_at
        )
        SELECT
            target_user_id,
            voter_user_id,
            vote_value,
            MAX(updated_at)
        FROM user_reputation_votes
        GROUP BY target_user_id, voter_user_id
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS seasonal_stats (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            season_key TEXT NOT NULL,
            xp_gained INTEGER NOT NULL DEFAULT 0,
            voice_seconds INTEGER NOT NULL DEFAULT 0,
            message_count INTEGER NOT NULL DEFAULT 0,
            economy_earned INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id, season_key)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS season_state (
            guild_id INTEGER PRIMARY KEY,
            last_processed_season TEXT NOT NULL
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS season_role_rewards (
            guild_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            role_id INTEGER NOT NULL,
            user_id INTEGER,
            season_key TEXT,
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            PRIMARY KEY (guild_id, category)
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS treasure_players (
            user_id INTEGER PRIMARY KEY,
            level INTEGER NOT NULL DEFAULT 1,
            xp INTEGER NOT NULL DEFAULT 0,
            money INTEGER NOT NULL DEFAULT 0,
            sanity INTEGER NOT NULL DEFAULT 100,
            hp INTEGER NOT NULL DEFAULT 100,
            max_hp INTEGER NOT NULL DEFAULT 100,
            shield INTEGER NOT NULL DEFAULT 0,
            magic_resistance INTEGER NOT NULL DEFAULT 0,
            physical_damage INTEGER NOT NULL DEFAULT 10,
            magic_damage INTEGER NOT NULL DEFAULT 5,
            attack_speed INTEGER NOT NULL DEFAULT 10,
            crit_chance INTEGER NOT NULL DEFAULT 5,
            luck INTEGER NOT NULL DEFAULT 5,
            dexterity INTEGER NOT NULL DEFAULT 8,
            precision INTEGER NOT NULL DEFAULT 85,
            dodge INTEGER NOT NULL DEFAULT 5,
            class_key TEXT,
            guild_key TEXT,
            adventures_completed INTEGER NOT NULL DEFAULT 0,
            deaths INTEGER NOT NULL DEFAULT 0,
            reputation INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    treasure_player_columns = await database.fetchall("PRAGMA table_info(treasure_players)")
    treasure_player_column_names = {column["name"] for column in treasure_player_columns}
    if "dexterity" not in treasure_player_column_names:
        await database.execute(
            "ALTER TABLE treasure_players ADD COLUMN dexterity INTEGER NOT NULL DEFAULT 8"
        )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS treasure_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_user_id INTEGER,
            template_key TEXT NOT NULL,
            name TEXT NOT NULL,
            slot TEXT NOT NULL,
            rarity TEXT NOT NULL,
            min_level INTEGER NOT NULL,
            durability INTEGER NOT NULL,
            max_durability INTEGER NOT NULL,
            internal_value INTEGER NOT NULL,
            market_price INTEGER,
            is_cursed INTEGER NOT NULL DEFAULT 0,
            attributes_json TEXT NOT NULL DEFAULT '{}',
            effects_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'inventory',
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS treasure_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            guild_id INTEGER NOT NULL,
            owner_user_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            level INTEGER NOT NULL,
            biome TEXT NOT NULL,
            stage_index INTEGER NOT NULL DEFAULT 0,
            total_stages INTEGER NOT NULL,
            clues INTEGER NOT NULL DEFAULT 0,
            party_user_ids_json TEXT NOT NULL DEFAULT '[]',
            current_event_json TEXT NOT NULL DEFAULT '{}',
            carried_item_ids_json TEXT NOT NULL DEFAULT '[]',
            loot_item_ids_json TEXT NOT NULL DEFAULT '[]',
            started_at INTEGER,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    treasure_session_columns = await database.fetchall("PRAGMA table_info(treasure_sessions)")
    treasure_session_column_names = {column["name"] for column in treasure_session_columns}
    if "started_at" not in treasure_session_column_names:
        await database.execute("ALTER TABLE treasure_sessions ADD COLUMN started_at INTEGER")
        await database.execute(
            """
            UPDATE treasure_sessions
            SET started_at = COALESCE(started_at, created_at)
            WHERE status = 'active'
            """
        )
    if "clues" not in treasure_session_column_names:
        await database.execute("ALTER TABLE treasure_sessions ADD COLUMN clues INTEGER NOT NULL DEFAULT 0")
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS treasure_adventure_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            guild_id INTEGER NOT NULL,
            session_code TEXT NOT NULL,
            level INTEGER NOT NULL,
            biome TEXT NOT NULL,
            result TEXT NOT NULL,
            xp_delta INTEGER NOT NULL DEFAULT 0,
            money_delta INTEGER NOT NULL DEFAULT 0,
            sanity_delta INTEGER NOT NULL DEFAULT 0,
            stages_completed INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    await database.execute(
        """
        CREATE TABLE IF NOT EXISTS treasure_market_listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL DEFAULT 0,
            item_id INTEGER NOT NULL,
            seller_user_id INTEGER NOT NULL,
            price INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
            updated_at INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
        )
        """
    )
    treasure_market_columns = await database.fetchall("PRAGMA table_info(treasure_market_listings)")
    treasure_market_column_names = {column["name"] for column in treasure_market_columns}
    if "guild_id" not in treasure_market_column_names:
        await database.execute(
            "ALTER TABLE treasure_market_listings ADD COLUMN guild_id INTEGER NOT NULL DEFAULT 0"
        )
    await database.execute(
        """
        UPDATE treasure_sessions
        SET stage_index = MAX(0, total_stages - 1),
            updated_at = strftime('%s', 'now')
        WHERE status = 'active'
          AND stage_index >= total_stages
          AND current_event_json NOT LIKE '%"type": "completed"%'
        """
    )
