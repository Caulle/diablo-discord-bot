from __future__ import annotations

from bot.database.connection import Database
from bot.models.pokemon_economy import PokemonDollarAccount, PokemonSpeciesDust
from bot.models.pokemon_capture import PokemonCapture
from bot.models.pokemon_spawn import ActivePokemonSpawn, PokemonSpawnSettings
from bot.models.pokemon_species import PokemonSpecies


class PokemonRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def ensure_guild_settings(self, guild_id: int) -> PokemonSpawnSettings:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO pokemon_guild_settings (guild_id)
            VALUES (?)
            """,
            (guild_id,),
        )
        settings = await self.get_guild_settings(guild_id)
        if settings is None:
            raise RuntimeError("Failed to load pokemon guild settings.")
        return settings

    async def get_guild_settings(self, guild_id: int) -> PokemonSpawnSettings | None:
        row = await self.database.fetchone(
            """
            SELECT guild_id, spawn_channel_id, missed_spawn_cycles, last_spawned_at,
                   check_interval_seconds, base_spawn_chance, spawn_chance_increment,
                   min_seconds_between_spawns, capture_window_seconds, last_spawn_checked_at
            FROM pokemon_guild_settings
            WHERE guild_id = ?
            """,
            (guild_id,),
        )
        if row is None:
            return None
        return PokemonSpawnSettings(
            guild_id=row["guild_id"],
            spawn_channel_id=row["spawn_channel_id"],
            missed_spawn_cycles=row["missed_spawn_cycles"],
            last_spawned_at=row["last_spawned_at"],
            check_interval_seconds=row["check_interval_seconds"],
            base_spawn_chance=row["base_spawn_chance"],
            spawn_chance_increment=row["spawn_chance_increment"],
            min_seconds_between_spawns=row["min_seconds_between_spawns"],
            capture_window_seconds=row["capture_window_seconds"],
            last_spawn_checked_at=row["last_spawn_checked_at"],
        )

    async def list_spawn_enabled_guilds(self) -> list[PokemonSpawnSettings]:
        rows = await self.database.fetchall(
            """
            SELECT guild_id, spawn_channel_id, missed_spawn_cycles, last_spawned_at,
                   check_interval_seconds, base_spawn_chance, spawn_chance_increment,
                   min_seconds_between_spawns, capture_window_seconds, last_spawn_checked_at
            FROM pokemon_guild_settings
            WHERE spawn_channel_id IS NOT NULL
            """
        )
        return [
            PokemonSpawnSettings(
                guild_id=row["guild_id"],
                spawn_channel_id=row["spawn_channel_id"],
                missed_spawn_cycles=row["missed_spawn_cycles"],
                last_spawned_at=row["last_spawned_at"],
                check_interval_seconds=row["check_interval_seconds"],
                base_spawn_chance=row["base_spawn_chance"],
                spawn_chance_increment=row["spawn_chance_increment"],
                min_seconds_between_spawns=row["min_seconds_between_spawns"],
                capture_window_seconds=row["capture_window_seconds"],
                last_spawn_checked_at=row["last_spawn_checked_at"],
            )
            for row in rows
        ]

    async def mark_spawn_checked(self, guild_id: int, checked_at: int) -> None:
        await self.ensure_guild_settings(guild_id)
        await self.database.execute(
            """
            UPDATE pokemon_guild_settings
            SET last_spawn_checked_at = ?
            WHERE guild_id = ?
            """,
            (checked_at, guild_id),
        )

    async def set_spawn_channel(self, guild_id: int, channel_id: int) -> PokemonSpawnSettings:
        await self.ensure_guild_settings(guild_id)
        await self.database.execute(
            """
            UPDATE pokemon_guild_settings
            SET spawn_channel_id = ?
            WHERE guild_id = ?
            """,
            (channel_id, guild_id),
        )
        settings = await self.get_guild_settings(guild_id)
        if settings is None:
            raise RuntimeError("Failed to update pokemon spawn channel.")
        return settings

    async def increment_missed_spawn_cycles(self, guild_id: int) -> None:
        await self.ensure_guild_settings(guild_id)
        await self.database.execute(
            """
            UPDATE pokemon_guild_settings
            SET missed_spawn_cycles = missed_spawn_cycles + 1
            WHERE guild_id = ?
            """,
            (guild_id,),
        )

    async def reset_spawn_cycle(self, guild_id: int, spawned_at: int) -> None:
        await self.ensure_guild_settings(guild_id)
        await self.database.execute(
            """
            UPDATE pokemon_guild_settings
            SET missed_spawn_cycles = 0,
                last_spawned_at = ?
            WHERE guild_id = ?
            """,
            (spawned_at, guild_id),
        )

    async def create_active_spawn(
        self,
        guild_id: int,
        channel_id: int,
        message_id: int,
        pokemon: PokemonSpecies,
        expires_at: int,
    ) -> None:
        await self.database.execute(
            """
            INSERT OR REPLACE INTO active_pokemon_spawns (
                guild_id,
                channel_id,
                message_id,
                pokemon_id,
                pokemon_name,
                image_url,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (guild_id, channel_id, message_id, pokemon.id, pokemon.name, pokemon.image_url, expires_at),
        )

    async def get_active_spawn(self, guild_id: int) -> ActivePokemonSpawn | None:
        row = await self.database.fetchone(
            """
            SELECT guild_id, channel_id, message_id, pokemon_id, pokemon_name, image_url, expires_at
            FROM active_pokemon_spawns
            WHERE guild_id = ?
            """,
            (guild_id,),
        )
        if row is None:
            return None
        return ActivePokemonSpawn(
            guild_id=row["guild_id"],
            channel_id=row["channel_id"],
            message_id=row["message_id"],
            pokemon_id=row["pokemon_id"],
            pokemon_name=row["pokemon_name"],
            image_url=row["image_url"],
            expires_at=row["expires_at"],
        )

    async def clear_active_spawn(self, guild_id: int) -> None:
        await self.database.execute(
            """
            DELETE FROM active_pokemon_spawns
            WHERE guild_id = ?
            """,
            (guild_id,),
        )

    async def record_capture(self, guild_id: int, user_id: int, pokemon: PokemonSpecies, captured_at: int) -> None:
        await self.database.execute(
            """
            INSERT INTO user_pokemon_captures (
                guild_id,
                user_id,
                pokemon_id,
                pokemon_name,
                image_url,
                rarity,
                is_shiny,
                captured_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (guild_id, user_id, pokemon.id, pokemon.name, pokemon.image_url, pokemon.rarity, 0, captured_at),
        )

    async def list_user_captures(self, guild_id: int, user_id: int) -> list[PokemonCapture]:
        rows = await self.database.fetchall(
            """
            SELECT id, guild_id, user_id, pokemon_id, pokemon_name, image_url, captured_at,
                   COALESCE(rarity, 'common') AS rarity,
                   COALESCE(is_shiny, 0) AS is_shiny
            FROM user_pokemon_captures
            WHERE user_id = ?
            ORDER BY captured_at DESC, id DESC
            """,
            (user_id,),
        )
        return [
            PokemonCapture(
                id=row["id"],
                guild_id=row["guild_id"],
                user_id=row["user_id"],
                pokemon_id=row["pokemon_id"],
                pokemon_name=row["pokemon_name"],
                image_url=row["image_url"],
                captured_at=row["captured_at"],
                rarity=row["rarity"],
                is_shiny=bool(row["is_shiny"]),
            )
            for row in rows
        ]

    async def get_capture(self, guild_id: int, capture_id: int) -> PokemonCapture | None:
        row = await self.database.fetchone(
            """
            SELECT id, guild_id, user_id, pokemon_id, pokemon_name, image_url, captured_at,
                   COALESCE(rarity, 'common') AS rarity,
                   COALESCE(is_shiny, 0) AS is_shiny
            FROM user_pokemon_captures
            WHERE id = ?
            """,
            (capture_id,),
        )
        if row is None:
            return None
        return PokemonCapture(
            id=row["id"],
            guild_id=row["guild_id"],
            user_id=row["user_id"],
            pokemon_id=row["pokemon_id"],
            pokemon_name=row["pokemon_name"],
            image_url=row["image_url"],
            captured_at=row["captured_at"],
            rarity=row["rarity"],
            is_shiny=bool(row["is_shiny"]),
        )

    async def update_capture_rarity(self, capture_id: int, rarity: str) -> None:
        await self.database.execute(
            """
            UPDATE user_pokemon_captures
            SET rarity = ?
            WHERE id = ?
            """,
            (rarity, capture_id),
        )

    async def mark_capture_shiny(self, capture_id: int, shiny_image_url: str) -> None:
        await self.database.execute(
            """
            UPDATE user_pokemon_captures
            SET is_shiny = 1,
                image_url = ?
            WHERE id = ?
            """,
            (shiny_image_url, capture_id),
        )

    async def delete_capture(self, *, user_id: int, capture_id: int) -> None:
        connection = self.database.connection
        try:
            await connection.execute("BEGIN")
            await connection.execute(
                """
                DELETE FROM pokemon_capture_moves
                WHERE user_id = ? AND capture_id = ?
                """,
                (user_id, capture_id),
            )
            await connection.execute(
                """
                UPDATE user_profiles
                SET featured_pokemon_capture_id = NULL
                WHERE user_id = ? AND featured_pokemon_capture_id = ?
                """,
                (user_id, capture_id),
            )
            await connection.execute(
                """
                UPDATE global_user_profiles
                SET featured_pokemon_capture_id = NULL
                WHERE user_id = ? AND featured_pokemon_capture_id = ?
                """,
                (user_id, capture_id),
            )
            await connection.execute(
                """
                DELETE FROM user_pokemon_captures
                WHERE user_id = ? AND id = ?
                """,
                (user_id, capture_id),
            )
            await connection.commit()
        except Exception:
            await connection.rollback()
            raise

    async def ensure_pokedollar_account(self, user_id: int) -> PokemonDollarAccount:
        await self.database.execute(
            """
            INSERT OR IGNORE INTO pokemon_dollar_accounts (user_id)
            VALUES (?)
            """,
            (user_id,),
        )
        account = await self.get_pokedollar_account(user_id)
        if account is None:
            raise RuntimeError("Failed to ensure Pokemon dollar account.")
        return account

    async def get_pokedollar_account(self, user_id: int) -> PokemonDollarAccount | None:
        row = await self.database.fetchone(
            """
            SELECT user_id, balance, created_at, updated_at
            FROM pokemon_dollar_accounts
            WHERE user_id = ?
            """,
            (user_id,),
        )
        if row is None:
            return None
        return PokemonDollarAccount(
            user_id=row["user_id"],
            balance=row["balance"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    async def add_pokedollars(
        self,
        *,
        user_id: int,
        amount: int,
        source: str,
        description: str,
    ) -> PokemonDollarAccount:
        await self.ensure_pokedollar_account(user_id)
        await self.database.execute(
            """
            UPDATE pokemon_dollar_accounts
            SET balance = balance + ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (amount, user_id),
        )
        account = await self.get_pokedollar_account(user_id)
        if account is None:
            raise RuntimeError("Failed to load Pokemon dollar account.")
        await self.database.execute(
            """
            INSERT INTO pokemon_dollar_transactions (
                user_id, amount, balance_after, source, description
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, amount, account.balance, source, description),
        )
        return account

    async def spend_pokedollars(
        self,
        *,
        user_id: int,
        amount: int,
        source: str,
        description: str,
    ) -> PokemonDollarAccount:
        account = await self.ensure_pokedollar_account(user_id)
        if account.balance < amount:
            raise ValueError("Insufficient Pokemon dollars.")
        await self.database.execute(
            """
            UPDATE pokemon_dollar_accounts
            SET balance = balance - ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (amount, user_id),
        )
        updated_account = await self.get_pokedollar_account(user_id)
        if updated_account is None:
            raise RuntimeError("Failed to load Pokemon dollar account.")
        await self.database.execute(
            """
            INSERT INTO pokemon_dollar_transactions (
                user_id, amount, balance_after, source, description
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, -amount, updated_account.balance, source, description),
        )
        return updated_account

    async def get_species_dust(self, user_id: int, pokemon_id: int) -> PokemonSpeciesDust | None:
        row = await self.database.fetchone(
            """
            SELECT user_id, pokemon_id, pokemon_name, amount, updated_at
            FROM pokemon_species_dust
            WHERE user_id = ? AND pokemon_id = ?
            """,
            (user_id, pokemon_id),
        )
        if row is None:
            return None
        return PokemonSpeciesDust(
            user_id=row["user_id"],
            pokemon_id=row["pokemon_id"],
            pokemon_name=row["pokemon_name"],
            amount=row["amount"],
            updated_at=row["updated_at"],
        )

    async def list_species_dust(self, user_id: int, limit: int = 10) -> list[PokemonSpeciesDust]:
        rows = await self.database.fetchall(
            """
            SELECT user_id, pokemon_id, pokemon_name, amount, updated_at
            FROM pokemon_species_dust
            WHERE user_id = ? AND amount > 0
            ORDER BY amount DESC, pokemon_name ASC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [
            PokemonSpeciesDust(
                user_id=row["user_id"],
                pokemon_id=row["pokemon_id"],
                pokemon_name=row["pokemon_name"],
                amount=row["amount"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    async def add_species_dust(
        self,
        *,
        user_id: int,
        pokemon_id: int,
        pokemon_name: str,
        amount: int,
        source: str,
        description: str,
    ) -> PokemonSpeciesDust:
        await self.database.execute(
            """
            INSERT INTO pokemon_species_dust (user_id, pokemon_id, pokemon_name, amount)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, pokemon_id) DO UPDATE SET
                pokemon_name = excluded.pokemon_name,
                amount = pokemon_species_dust.amount + excluded.amount,
                updated_at = strftime('%s', 'now')
            """,
            (user_id, pokemon_id, pokemon_name, amount),
        )
        dust = await self.get_species_dust(user_id, pokemon_id)
        if dust is None:
            raise RuntimeError("Failed to load species dust.")
        await self.database.execute(
            """
            INSERT INTO pokemon_species_dust_transactions (
                user_id, pokemon_id, pokemon_name, amount, balance_after, source, description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, pokemon_id, pokemon_name, amount, dust.amount, source, description),
        )
        return dust

    async def find_species_dust(self, *, user_id: int, pokemon: str) -> PokemonSpeciesDust | None:
        pokemon_key = pokemon.strip()
        if not pokemon_key:
            return None

        if pokemon_key.isdigit():
            return await self.get_species_dust(user_id, int(pokemon_key))

        row = await self.database.fetchone(
            """
            SELECT user_id, pokemon_id, pokemon_name, amount, updated_at
            FROM pokemon_species_dust
            WHERE user_id = ?
              AND LOWER(pokemon_name) = LOWER(?)
            """,
            (user_id, pokemon_key),
        )
        if row is None:
            return None
        return PokemonSpeciesDust(
            user_id=row["user_id"],
            pokemon_id=row["pokemon_id"],
            pokemon_name=row["pokemon_name"],
            amount=row["amount"],
            updated_at=row["updated_at"],
        )

    async def spend_species_dust(
        self,
        *,
        user_id: int,
        pokemon_id: int,
        pokemon_name: str,
        amount: int,
        source: str,
        description: str,
    ) -> PokemonSpeciesDust:
        dust = await self.get_species_dust(user_id, pokemon_id)
        if dust is None or dust.amount < amount:
            raise ValueError("Insufficient species dust.")
        await self.database.execute(
            """
            UPDATE pokemon_species_dust
            SET amount = amount - ?,
                updated_at = strftime('%s', 'now')
            WHERE user_id = ? AND pokemon_id = ?
            """,
            (amount, user_id, pokemon_id),
        )
        updated_dust = await self.get_species_dust(user_id, pokemon_id)
        if updated_dust is None:
            raise RuntimeError("Failed to load species dust.")
        await self.database.execute(
            """
            INSERT INTO pokemon_species_dust_transactions (
                user_id, pokemon_id, pokemon_name, amount, balance_after, source, description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, pokemon_id, pokemon_name, -amount, updated_dust.amount, source, description),
        )
        return updated_dust

    async def swap_capture_owners(
        self,
        guild_id: int,
        first_capture_id: int,
        first_new_owner_id: int,
        second_capture_id: int,
        second_new_owner_id: int,
    ) -> None:
        await self.database.execute(
            """
            UPDATE user_pokemon_captures
            SET user_id = ?
            WHERE id = ?
            """,
            (first_new_owner_id, first_capture_id),
        )
        await self.database.execute(
            """
            UPDATE user_pokemon_captures
            SET user_id = ?
            WHERE id = ?
            """,
            (second_new_owner_id, second_capture_id),
        )
