from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass

from bot.config.settings import get_settings
from bot.database.connection import Database
from bot.services.pokemon.pokedex_service import PokedexService


@dataclass(frozen=True, slots=True)
class SpeciesRarityUpdate:
    pokemon_id: int
    pokemon_name: str
    old_rarity: str
    new_rarity: str
    capture_count: int


async def run_backfill(*, dry_run: bool = False, only_common: bool = False) -> None:
    settings = get_settings()
    database = Database(settings.database_url)
    pokedex = PokedexService()

    await database.connect()
    try:
        before_counts = await _rarity_counts(database)
        species_rows = await database.fetchall(
            """
            SELECT pokemon_id,
                   MAX(pokemon_name) AS pokemon_name,
                   COALESCE(rarity, 'common') AS rarity,
                   COUNT(*) AS capture_count
            FROM user_pokemon_captures
            GROUP BY pokemon_id, COALESCE(rarity, 'common')
            ORDER BY pokemon_id ASC
            """
        )

        updates: list[SpeciesRarityUpdate] = []
        failures: list[str] = []

        for row in species_rows:
            current_rarity = row["rarity"] or "common"
            if only_common and current_rarity != "common":
                continue

            try:
                species = await pokedex.get_pokemon(str(row["pokemon_id"]))
            except RuntimeError as exc:
                failures.append(f"{row['pokemon_name']} ({row['pokemon_id']}): {exc}")
                continue

            if species.rarity == current_rarity:
                continue

            updates.append(
                SpeciesRarityUpdate(
                    pokemon_id=row["pokemon_id"],
                    pokemon_name=row["pokemon_name"],
                    old_rarity=current_rarity,
                    new_rarity=species.rarity,
                    capture_count=row["capture_count"],
                )
            )

            if not dry_run:
                await database.execute(
                    """
                    UPDATE user_pokemon_captures
                    SET rarity = ?
                    WHERE pokemon_id = ?
                      AND COALESCE(rarity, 'common') = ?
                    """,
                    (species.rarity, row["pokemon_id"], current_rarity),
                )

        after_counts = before_counts if dry_run else await _rarity_counts(database)
        _print_summary(
            before_counts=before_counts,
            after_counts=after_counts,
            updates=updates,
            failures=failures,
            dry_run=dry_run,
            only_common=only_common,
        )
    finally:
        await pokedex.close()
        await database.close()


async def _rarity_counts(database: Database) -> Counter[str]:
    rows = await database.fetchall(
        """
        SELECT COALESCE(rarity, 'common') AS rarity, COUNT(*) AS total
        FROM user_pokemon_captures
        GROUP BY COALESCE(rarity, 'common')
        ORDER BY rarity ASC
        """
    )
    return Counter({row["rarity"]: row["total"] for row in rows})


def _format_counts(counts: Counter[str]) -> str:
    if not counts:
        return "nenhuma captura"
    order = ("common", "uncommon", "rare", "ultra_rare", "mythical", "legendary")
    parts = [f"{rarity}={counts[rarity]}" for rarity in order if counts[rarity]]
    return ", ".join(parts) if parts else "nenhuma captura"


def _print_summary(
    *,
    before_counts: Counter[str],
    after_counts: Counter[str],
    updates: list[SpeciesRarityUpdate],
    failures: list[str],
    dry_run: bool,
    only_common: bool,
) -> None:
    mode = "DRY-RUN" if dry_run else "APLICADO"
    scope = "somente common" if only_common else "todas as raridades"
    total_updated_captures = sum(update.capture_count for update in updates)

    print(f"Pokemon rarity backfill: {mode} | escopo: {scope}")
    print(f"Antes: {_format_counts(before_counts)}")
    print(f"Depois: {_format_counts(after_counts)}")
    print(f"Especies alteradas: {len(updates)}")
    print(f"Capturas afetadas: {total_updated_captures}")

    if updates:
        print("Alteracoes:")
        for update in updates:
            print(
                "- "
                f"{update.pokemon_name} ({update.pokemon_id}): "
                f"{update.old_rarity} -> {update.new_rarity} "
                f"({update.capture_count} captura(s))"
            )

    if failures:
        print("Falhas:")
        for failure in failures:
            print(f"- {failure}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Recalcula a raridade de Pokemon capturados usando a regra atual da PokeAPI."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Mostra o que seria atualizado sem gravar no banco.",
    )
    parser.add_argument(
        "--only-common",
        action="store_true",
        help="Atualiza apenas capturas atualmente marcadas como common.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    asyncio.run(run_backfill(dry_run=args.dry_run, only_common=args.only_common))


if __name__ == "__main__":
    main()
