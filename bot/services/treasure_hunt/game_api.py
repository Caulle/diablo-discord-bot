from __future__ import annotations

from dataclasses import dataclass
import random
import secrets
import string
import time

from bot.models.treasure_hunt import TreasureItem, TreasurePlayer, TreasureSession
from bot.repositories.treasure_hunt_repository import TreasureHuntRepository
from bot.services.economy.economy_service import EconomyService


class TreasureHuntError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class GameResult:
    title: str
    description: str
    player: TreasurePlayer
    session: TreasureSession | None = None
    private_message: str | None = None


class TreasureHuntGameAPI:
    ADVENTURE_TIMEOUT_SECONDS = 30 * 60
    COMBAT_EVENTS = {"combat", "mini_boss", "boss"}
    EVENT_ACTIONS = {
        "choice": (),
        "combat": ("light_attack", "heavy_attack", "skill:guarded_stance", "skill:quick_focus", "skill:arcane_spark", "flee"),
        "mini_boss": ("light_attack", "heavy_attack", "skill:guarded_stance", "skill:quick_focus", "skill:arcane_spark", "flee"),
        "boss": ("light_attack", "heavy_attack", "skill:guarded_stance", "skill:quick_focus", "skill:arcane_spark", "flee"),
        "trap": ("interact", "path"),
        "loot": ("collect", "path"),
        "psychological": ("interact", "path"),
        "path": ("interact", "path"),
    }
    INVESTIGATION_TRAITS = {
        "forca": "physical_damage",
        "destreza": "dexterity",
        "percepcao": "precision",
        "conhecimento": "magic_damage",
        "sorte": "luck",
    }
    BIOMES = ("floresta", "ruinas", "pantano", "cemiterio", "caverna", "templo", "cidade perdida", "abismo")
    RARITIES = ("comum", "incomum", "raro", "epico", "lendario", "amaldicoado", "ancestral")
    CLASSES = {
        "sentinela": "Mais vida, escudo e resistencia mental.",
        "arcanista": "Mais dano magico e resistencia magica.",
        "rastreador": "Mais precisao, esquiva, sorte e velocidade.",
    }
    BASIC_SKILLS = {
        "guarded_stance": {
            "name": "Postura defensiva",
            "description": "Reduz o dano recebido neste turno e causa pouco dano.",
        },
        "quick_focus": {
            "name": "Foco preciso",
            "description": "Ataque de alta precisao baseado em destreza.",
        },
        "arcane_spark": {
            "name": "Faisca arcana",
            "description": "Ataque magico basico com precisao estavel.",
        },
    }
    GUILDS = {
        "vigias": {
            "name": "Vigias da Lamparina",
            "description": "Favorece ruinas, cemiterios e eventos de protecao mental.",
            "biomes": ("ruinas", "cemiterio", "templo"),
        },
        "mercadores": {
            "name": "Liga dos Mercadores",
            "description": "Favorece loot, mercado e encontros economicos.",
            "biomes": ("cidade perdida", "floresta", "ruinas"),
        },
        "abissais": {
            "name": "Ordem do Abismo",
            "description": "Favorece riscos maiores, bosses e recompensas sombrias.",
            "biomes": ("abismo", "pantano", "caverna"),
        },
    }
    EQUIPMENT_SLOTS = (
        "capacete",
        "peitoral",
        "luvas",
        "anel",
        "arma",
        "calcas",
        "botas",
        "colar",
    )
    NEGATIVE_STATUS = ("sangramento", "veneno", "queimadura", "maldicao", "confusao", "medo", "loucura")

    def __init__(self, repository: TreasureHuntRepository, economy_service: EconomyService | None = None) -> None:
        self.repository = repository
        self.economy_service = economy_service

    async def get_profile(self, user_id: int) -> TreasurePlayer:
        return await self.repository.ensure_player(user_id)

    async def get_available_adventures(self, user_id: int) -> list[dict]:
        player = await self.repository.ensure_player(user_id)
        target_level = player.level + 1
        return [
            self._adventure_option(target_level, index, guild_key=player.guild_key)
            for index in range(3)
        ]

    async def list_inventory(self, user_id: int) -> list[TreasureItem]:
        await self.repository.ensure_player(user_id)
        return await self.repository.list_inventory(user_id)

    async def start_solo_adventure(
        self,
        *,
        guild_id: int,
        user_id: int,
        adventure_key: str,
        carried_item_ids: list[int] | None = None,
    ) -> GameResult:
        await self.expire_stale_adventures()
        player = await self.repository.ensure_player(user_id)
        active_session = await self.repository.get_active_session_for_user(user_id)
        if active_session is not None:
            raise TreasureHuntError(f"Voce ja tem uma aventura ativa: `{active_session.code}`.")

        adventure = self._parse_adventure_key(player.level + 1, adventure_key, guild_key=player.guild_key)
        event = self._path_choice_event(level=adventure["level"], biome=adventure["biome"], stage_index=0, total_stages=adventure["stages"])
        session = await self.repository.create_session(
            code=await self._unique_code(),
            guild_id=guild_id,
            owner_user_id=user_id,
            mode="solo",
            level=adventure["level"],
            biome=adventure["biome"],
            total_stages=adventure["stages"],
            party_user_ids=[user_id],
            carried_item_ids=(carried_item_ids or [])[:3],
            current_event=event,
        )
        return GameResult(
            title="A aventura comeca",
            description=self._describe_event(event),
            player=player,
            session=session,
        )

    async def create_coop_lobby(self, *, guild_id: int, user_id: int) -> GameResult:
        await self.expire_stale_adventures()
        player = await self.repository.ensure_player(user_id)
        active_session = await self.repository.get_active_session_for_user(user_id)
        if active_session is not None:
            raise TreasureHuntError(f"Voce ja tem uma aventura ativa: `{active_session.code}`.")

        target_level = player.level + 1
        biome = random.choice(self._biomes_for_guild(player.guild_key))
        session = await self.repository.create_session(
            code=await self._unique_code(),
            guild_id=guild_id,
            owner_user_id=user_id,
            mode="coop",
            level=target_level,
            biome=biome,
            total_stages=self._stage_count(target_level) + 2,
            party_user_ids=[user_id],
            carried_item_ids=[],
            current_event={"type": "lobby", "text": "Aguardando aventureiros."},
            status="lobby",
        )
        return GameResult(
            title="Sessao cooperativa criada",
            description=f"Codigo da aventura: `{session.code}`. Ate 4 jogadores podem entrar.",
            player=player,
            session=session,
        )

    async def join_coop_lobby(self, *, user_id: int, code: str) -> GameResult:
        await self.expire_stale_adventures()
        player = await self.repository.ensure_player(user_id)
        session = await self.repository.get_session_by_code(code)
        if session is None or session.status != "lobby":
            raise TreasureHuntError("Nao encontrei uma sessao cooperativa aberta com esse codigo.")
        if user_id in session.party_user_ids:
            return GameResult("Voce ja esta na sessao", f"Sessao `{session.code}`.", player, session)
        if len(session.party_user_ids) >= 4:
            raise TreasureHuntError("Essa sessao ja esta cheia.")
        updated_party = [*session.party_user_ids, user_id]
        updated = await self.repository.update_session(session=session, party_user_ids=updated_party)
        return GameResult(
            title="Aventureiro entrou na sessao",
            description=f"Voce entrou na sessao `{updated.code}`. Participantes: {len(updated.party_user_ids)}/4.",
            player=player,
            session=updated,
        )

    async def start_coop_lobby(self, *, user_id: int, code: str) -> GameResult:
        await self.expire_stale_adventures()
        player = await self.repository.ensure_player(user_id)
        session = await self.repository.get_session_by_code(code)
        if session is None or session.status != "lobby":
            raise TreasureHuntError("Nao encontrei essa sessao cooperativa aberta.")
        if session.owner_user_id != user_id:
            raise TreasureHuntError("Apenas o criador da sessao pode iniciar a aventura.")
        event = self._path_choice_event(level=session.level, biome=session.biome, stage_index=0, total_stages=session.total_stages)
        updated = await self.repository.update_session(session=session, status="active", current_event=event)
        return GameResult("A aventura cooperativa comeca", self._describe_event(event), player, updated)

    async def perform_action(self, *, guild_id: int, user_id: int, action: str) -> GameResult:
        await self.expire_stale_adventures()
        player = await self.repository.ensure_player(user_id)
        session = await self.repository.get_active_session_for_user(user_id)
        if session is None or session.guild_id != guild_id:
            raise TreasureHuntError("Voce nao tem uma aventura ativa neste servidor.")
        if session.status == "lobby":
            raise TreasureHuntError("Essa aventura cooperativa ainda nao foi iniciada.")

        session = await self._normalize_active_session(session)
        event = dict(session.current_event)
        available_actions = self.available_actions_for_event(event)
        if action not in available_actions:
            raise TreasureHuntError("Essa acao nao esta disponivel para o acontecimento atual.")

        sanity_effect = self._sanity_check(player)
        if sanity_effect["forced_action"] in available_actions:
            action = sanity_effect["forced_action"]

        description_parts: list[str] = []
        private_message = sanity_effect["private_message"]
        sanity_loss = sanity_effect["sanity_loss"]
        xp_delta = 0
        money_delta = 0
        hp = player.hp
        status = session.status
        loot_ids = list(session.loot_item_ids)
        advance_stage = False
        clue_delta = 0

        if sanity_effect["blocked"]:
            description_parts.append(sanity_effect["text"])
            sanity_loss += 2
        elif event.get("type") == "choice":
            path_result = self._resolve_path_choice(player, session, event, action)
            description_parts.append(path_result["text"])
            sanity_loss += path_result["sanity_loss"]
            event = self._generate_event(
                level=session.level,
                biome=session.biome,
                stage_index=session.stage_index,
                total_stages=session.total_stages,
                party_size=len(session.party_user_ids),
            )
        elif event.get("type") in self.COMBAT_EVENTS:
            combat_result = self._resolve_combat_action(player, event, action, party_size=len(session.party_user_ids))
            hp = max(0, player.hp - combat_result["damage_taken"])
            event = combat_result["event"]
            description_parts.append(combat_result["text"])
            sanity_loss += combat_result["sanity_loss"]
            sanity_loss += self._sanity_pressure_for_action(action, event)
            if combat_result["victory"]:
                clue_delta += 1
                xp_delta += self._xp_reward(session.level, event.get("rank", "normal"))
                money_delta += self._money_reward(session.level, event.get("rank", "normal"))
                if random.randint(1, 100) <= min(80, 25 + player.luck):
                    item = await self._create_loot(player.user_id, session.level, session.biome)
                    loot_ids.append(item.id)
                    description_parts.append(f"Loot obtido: **{item.name}** ({item.rarity}).")
                event = self._next_or_final_event(session, party_size=len(session.party_user_ids))
                advance_stage = True
        else:
            exploration = await self._resolve_exploration_action(player, session, event, action)
            hp = max(0, player.hp - exploration["damage_taken"])
            sanity_loss += exploration["sanity_loss"]
            xp_delta += exploration["xp_delta"]
            money_delta += exploration["money_delta"]
            clue_delta += exploration["clue_delta"]
            loot_ids.extend(exploration["loot_item_ids"])
            description_parts.append(exploration["text"])
            event = self._next_or_final_event(session, party_size=len(session.party_user_ids))
            advance_stage = True

        if hp <= 0:
            return await self._handle_death(player, session, sanity_loss=sanity_loss)

        next_stage = min(session.total_stages, session.stage_index + 1) if advance_stage else session.stage_index
        if event.get("type") == "completed":
            status = "completed"
            next_stage = session.total_stages

        new_clues = min(session.total_stages, max(0, session.clues + clue_delta))
        new_sanity = max(0, min(100, player.sanity - sanity_loss))
        if status != "completed" and new_sanity <= 0:
            status = "failed"
            event = {
                "type": "failed",
                "text": (
                    "Sua sanidade chegou a 0%. O caso saiu do controle e a aventura foi encerrada. "
                    "Voce volta para a cidade com a sensacao de que algo te seguiu."
                ),
            }
            xp_delta = 0
            money_delta = 0
            next_stage = session.stage_index

        new_level = self._level_after_xp(player.level, player.xp + xp_delta)
        updated_player = await self.repository.update_player_state(
            user_id=user_id,
            hp=hp,
            sanity=new_sanity,
            xp_delta=xp_delta,
            money_delta=money_delta,
            level=new_level,
            completed_delta=1 if status == "completed" else 0,
        )
        updated_session = await self.repository.update_session(
            session=session,
            status=status,
            stage_index=next_stage,
            current_event=event,
            loot_item_ids=loot_ids,
            clues=new_clues,
        )

        if status in {"completed", "failed"}:
            await self.repository.add_history(
                user_id=user_id,
                guild_id=guild_id,
                session_code=session.code,
                level=session.level,
                biome=session.biome,
                result=status,
                xp_delta=xp_delta,
                money_delta=money_delta,
                sanity_delta=-sanity_loss,
                stages_completed=next_stage,
            )

        description_parts.append(self._describe_event(event))
        return GameResult(
            title="Aventura",
            description="\n\n".join(part for part in description_parts if part),
            player=updated_player,
            session=updated_session,
            private_message=private_message,
        )

    async def expire_stale_adventures(self, *, max_age_seconds: int | None = None) -> list[TreasureSession]:
        timeout_seconds = max_age_seconds or self.ADVENTURE_TIMEOUT_SECONDS
        expired_sessions = await self.repository.expire_stale_active_sessions(
            max_age_seconds=timeout_seconds,
            now=int(time.time()),
        )
        for session in expired_sessions:
            for user_id in session.party_user_ids:
                await self.repository.add_history(
                    user_id=user_id,
                    guild_id=session.guild_id,
                    session_code=session.code,
                    level=session.level,
                    biome=session.biome,
                    result="expired",
                    xp_delta=0,
                    money_delta=0,
                    sanity_delta=0,
                    stages_completed=session.stage_index,
                )
        return expired_sessions

    async def rest_at_temple(self, user_id: int) -> GameResult:
        player = await self.repository.ensure_player(user_id)
        missing_sanity = 100 - player.sanity
        missing_hp = player.max_hp - player.hp
        if missing_sanity <= 0 and missing_hp <= 0:
            return GameResult("Templo", "Voce ja esta em boas condicoes.", player)
        cost = max(20, missing_sanity * 8 + missing_hp * 2)
        if player.money < cost:
            raise TreasureHuntError(f"O templo cobra {cost} moedas internas. Voce nao tem saldo suficiente.")
        updated = await self.repository.update_player_state(
            user_id=user_id,
            hp=player.max_hp,
            sanity=100,
            money_delta=-cost,
        )
        return GameResult("Templo", f"Sua vida e sanidade foram restauradas por {cost} moedas internas.", updated)

    async def buy_blacksmith_item(self, user_id: int) -> GameResult:
        player = await self.repository.ensure_player(user_id)
        cost = 60 + player.level * 20
        if player.money < cost:
            raise TreasureHuntError(f"O ferreiro cobra {cost} moedas internas por um item adequado ao seu nivel.")
        item = await self._create_loot(user_id, player.level, random.choice(self.BIOMES))
        updated = await self.repository.update_player_state(user_id=user_id, money_delta=-cost)
        return GameResult("Ferreiro", f"Voce comprou **{item.name}** ({item.rarity}) por {cost} moedas internas.", updated)

    async def choose_class(self, *, user_id: int, class_key: str) -> GameResult:
        player = await self.repository.ensure_player(user_id)
        if class_key not in self.CLASSES:
            raise TreasureHuntError("Classe invalida.")
        if player.class_key is None and player.level < 10:
            raise TreasureHuntError("Classes so ficam disponiveis a partir do nivel 10.")
        if player.class_key is not None and player.level < 30:
            raise TreasureHuntError("A troca de classe so fica disponivel a partir do nivel 30.")
        updated = await self.repository.set_player_class(user_id=user_id, class_key=class_key)
        return GameResult("Classe definida", f"Classe atual: **{class_key.title()}**.\n{self.CLASSES[class_key]}", updated)

    async def choose_guild(self, *, user_id: int, guild_key: str) -> GameResult:
        player = await self.repository.ensure_player(user_id)
        if guild_key not in self.GUILDS:
            raise TreasureHuntError("Guilda invalida.")
        if player.level < 20:
            raise TreasureHuntError("Guildas so ficam disponiveis a partir do nivel 20.")
        updated = await self.repository.set_player_guild(user_id=user_id, guild_key=guild_key)
        guild = self.GUILDS[guild_key]
        return GameResult(
            "Guilda definida",
            f"Guilda atual: **{guild['name']}**.\n{guild['description']}",
            updated,
        )

    async def list_market(self, guild_id: int) -> list[dict]:
        return await self.repository.list_market_listings(guild_id, limit=10)

    async def list_item_on_market(
        self,
        *,
        guild_id: int,
        seller_user_id: int,
        item_id: int,
        price: int,
    ) -> GameResult:
        player = await self.repository.ensure_player(seller_user_id)
        item = await self.repository.get_item(item_id)
        if item is None or item.owner_user_id != seller_user_id or item.status not in {"inventory", "equipped"}:
            raise TreasureHuntError("Nao encontrei esse item no seu inventario.")
        minimum_price = item.market_price or item.internal_value
        if price < minimum_price:
            raise TreasureHuntError(f"O preco minimo desse item e {minimum_price} moedas principais.")
        listing = await self.repository.create_market_listing(
            guild_id=guild_id,
            seller_user_id=seller_user_id,
            item_id=item_id,
            price=price,
        )
        return GameResult(
            "Item listado no mercado",
            f"**{item.name}** foi listado por {listing['price']} moedas principais.",
            player,
        )

    async def buy_market_listing(self, *, guild_id: int, buyer_user_id: int, listing_id: int) -> GameResult:
        if self.economy_service is None:
            raise TreasureHuntError("Mercado indisponivel: economia principal nao configurada.")
        player = await self.repository.ensure_player(buyer_user_id)
        listing = await self.repository.get_market_listing(listing_id)
        if listing is None or listing["status"] != "active" or listing["guild_id"] != guild_id:
            raise TreasureHuntError("Nao encontrei essa listagem ativa.")
        if listing["seller_user_id"] == buyer_user_id:
            raise TreasureHuntError("Voce nao pode comprar seu proprio item.")
        try:
            await self.economy_service.spend_user_balance(
                guild_id=guild_id,
                user_id=buyer_user_id,
                amount=listing["price"],
                source="treasure_market_buy",
                description=f"Compra no mercado Caça ao Tesouro: {listing['name']}.",
            )
        except ValueError as exc:
            raise TreasureHuntError("Saldo insuficiente na economia principal do bot.") from exc
        await self.economy_service.reward_user(
            guild_id=guild_id,
            user_id=listing["seller_user_id"],
            amount=listing["price"],
            source="treasure_market_sell",
            description=f"Venda no mercado Caça ao Tesouro: {listing['name']}.",
        )
        await self.repository.complete_market_listing(listing_id=listing_id, buyer_user_id=buyer_user_id)
        return GameResult(
            "Compra concluida",
            f"Voce comprou **{listing['name']}** por {self.economy_service.format_money(listing['price'])}.",
            player,
        )

    async def toggle_item_equipment(self, *, user_id: int, item_id: int) -> GameResult:
        player = await self.repository.ensure_player(user_id)
        item = await self.repository.get_item(item_id)
        if item is None or item.owner_user_id != user_id or item.status not in {"inventory", "equipped"}:
            raise TreasureHuntError("Nao encontrei esse item no seu inventario.")
        if item.min_level > player.level:
            raise TreasureHuntError(f"Esse item exige nivel {item.min_level}.")

        if item.status == "equipped":
            updated_item = await self.repository.set_item_status(
                item_id=item.id,
                owner_user_id=user_id,
                status="inventory",
            )
            return GameResult("Equipamento removido", f"**{updated_item.name}** voltou para o inventario.", player)

        if item.slot == "anel":
            equipped_rings = await self.repository.count_equipped_by_slot(owner_user_id=user_id, slot="anel")
            if equipped_rings >= 2:
                raise TreasureHuntError("Voce so pode equipar 2 aneis ao mesmo tempo.")
        else:
            await self.repository.unequip_items_by_slot(owner_user_id=user_id, slot=item.slot)

        updated_item = await self.repository.set_item_status(
            item_id=item.id,
            owner_user_id=user_id,
            status="equipped",
        )
        return GameResult("Equipamento equipado", f"**{updated_item.name}** foi equipado.", player)

    def available_actions_for_event(self, event: dict) -> tuple[str, ...]:
        if event.get("type") == "choice":
            choices = event.get("choices") or []
            return tuple(f"choose_path:{index}" for index in range(min(3, len(choices))))
        return self.EVENT_ACTIONS.get(event.get("type"), ("interact",))

    async def _normalize_active_session(self, session: TreasureSession) -> TreasureSession:
        if session.stage_index < session.total_stages or session.current_event.get("type") == "completed":
            return session
        return await self.repository.update_session(
            session=session,
            stage_index=max(0, session.total_stages - 1),
        )

    def _adventure_option(self, level: int, index: int, *, guild_key: str | None = None) -> dict:
        biomes = self._biomes_for_guild(guild_key)
        biome = biomes[(level + index) % len(biomes)]
        stages = self._stage_count(level) + index
        return {
            "key": f"{level}:{index}",
            "level": level,
            "biome": biome,
            "stages": stages,
            "difficulty": level + index,
            "name": f"{biome.title()} nivel {level}",
        }

    def _parse_adventure_key(self, expected_level: int, adventure_key: str, *, guild_key: str | None = None) -> dict:
        try:
            level_text, index_text = adventure_key.split(":", maxsplit=1)
            level = int(level_text)
            index = int(index_text)
        except ValueError as exc:
            raise TreasureHuntError("Aventura invalida.") from exc
        if level != expected_level or index not in {0, 1, 2}:
            raise TreasureHuntError("Essa aventura nao esta disponivel para o seu nivel atual.")
        return self._adventure_option(level, index, guild_key=guild_key)

    def _biomes_for_guild(self, guild_key: str | None) -> tuple[str, ...]:
        if guild_key in self.GUILDS:
            return self.GUILDS[guild_key]["biomes"]
        return self.BIOMES

    def _generate_event(self, *, level: int, biome: str, stage_index: int, total_stages: int, party_size: int = 1) -> dict:
        if stage_index >= total_stages - 1:
            return self._monster_event(level, biome, "boss", party_size)
        if stage_index > 0 and stage_index % max(3, 6 - min(3, level // 10)) == 0:
            return self._monster_event(level, biome, "mini_boss", party_size)
        event_type = random.choices(
            ["combat", "trap", "loot", "psychological", "path"],
            weights=[36 + level, 18, 16, 15 + min(30, level), 15],
            k=1,
        )[0]
        if event_type == "combat":
            return self._monster_event(level, biome, "combat", party_size)
        return {"type": event_type, "biome": biome, "level": level, "text": self._event_text(event_type, biome)}

    def _path_choice_event(self, *, level: int, biome: str, stage_index: int, total_stages: int) -> dict:
        templates = [
            ("Seguir o corredor estreito", "O ar ali e frio e a parede parece respirar.", 1, "destreza"),
            ("Entrar pela porta a direita", "Marcas de unhas rodeiam a fechadura enferrujada.", 2, "percepcao"),
            ("Puxar a alavanca a esquerda", "O mecanismo range como se estivesse acordando.", 3, "forca"),
            ("Descer a escadaria quebrada", "Cada degrau parece mais antigo que o anterior.", 2, "destreza"),
            ("Cruzar a ponte de pedra", "Algo se move no vao abaixo.", 2, "sorte"),
            ("Acompanhar as pegadas recentes", "As marcas ainda guardam um pouco de lama fresca.", 1, "percepcao"),
            ("Abrir a cortina de nevoa", "A neblina pulsa devagar, quase obediente.", 3, "conhecimento"),
            ("Entrar no arco coberto por musgo", "O musgo cresce contra o vento.", 1, "sorte"),
        ]
        start = (level + stage_index + len(biome)) % len(templates)
        choices = []
        for offset in range(3):
            label, description, risk, trait = templates[(start + offset) % len(templates)]
            difficulty = 42 + level * 2 + risk * 7
            choices.append({"label": label, "description": description, "risk": risk, "trait": trait, "difficulty": difficulty})
        return {
            "type": "choice",
            "biome": biome,
            "level": level,
            "stage_index": stage_index,
            "total_stages": total_stages,
            "text": "O caso se abre em tres rotas de investigacao. Escolha para onde seguir.",
            "choices": choices,
        }

    def _resolve_path_choice(self, player: TreasurePlayer, session: TreasureSession, event: dict, action: str) -> dict:
        try:
            choice_index = int(action.split(":", maxsplit=1)[1])
            choice = event["choices"][choice_index]
        except (IndexError, KeyError, ValueError) as exc:
            raise TreasureHuntError("Esse caminho nao esta disponivel agora.") from exc
        risk = int(choice.get("risk", 1))
        trait = str(choice.get("trait", "sorte"))
        difficulty = int(choice.get("difficulty", 50))
        check = self._roll_stat_check(player, trait, difficulty)
        sanity_loss = max(0, risk - 1)
        if not check["success"]:
            sanity_loss += risk + session.level // 8
        return {
            "text": (
                f"Voce escolheu: **{choice['label']}**.\n"
                f"{choice['description']}\n"
                f"Teste de **{trait}**: `{check['roll']}/{difficulty}`.\n"
                + (
                    "Voce le o ambiente antes que ele leia voce."
                    if check["success"]
                    else "O lugar responde antes que voce esteja pronto."
                )
            ),
            "sanity_loss": sanity_loss,
        }

    def _monster_event(self, level: int, biome: str, rank: str, party_size: int) -> dict:
        multiplier = {"combat": 1.0, "mini_boss": 1.8, "boss": 3.2}[rank]
        party_multiplier = 1 + (max(1, party_size) - 1) * 0.45
        hp = int((35 + level * 9) * multiplier * party_multiplier)
        return {
            "type": rank,
            "rank": rank,
            "biome": biome,
            "level": level,
            "monster_name": self._monster_name(biome, rank),
            "monster_hp": hp,
            "monster_max_hp": hp,
            "monster_damage": int((7 + level * 2) * multiplier),
            "monster_dodge": min(35, 4 + level),
            "status": random.choice(self.NEGATIVE_STATUS) if rank != "combat" else None,
        }

    def _resolve_combat_action(self, player: TreasurePlayer, event: dict, action: str, party_size: int) -> dict:
        if action == "flee":
            damage = max(1, event["monster_damage"] // 2)
            return {"event": event, "text": f"Voce tentou fugir, mas a criatura te alcancou. Dano sofrido: {damage}.", "damage_taken": damage, "sanity_loss": 4, "victory": False}

        attack_profile = self._combat_attack_profile(player, action)
        hit_chance = max(10, min(98, attack_profile["hit_chance"] - event.get("monster_dodge", 0)))
        if random.randint(1, 100) > hit_chance:
            damage_taken = self._incoming_damage(player, event, attack_profile["damage_reduction"])
            return {"event": event, "text": f"Voce errou **{attack_profile['label']}**. Dano sofrido: {damage_taken}.", "damage_taken": damage_taken, "sanity_loss": 2, "victory": False}

        base_damage = attack_profile["base_damage"]
        critical = random.randint(1, 100) <= player.crit_chance + player.luck // 4
        damage_done = int(base_damage * (2 if critical else 1) + random.randint(0, max(1, player.luck)))
        remaining_hp = max(0, event["monster_hp"] - damage_done)
        event = {**event, "monster_hp": remaining_hp}
        if remaining_hp <= 0:
            return {"event": event, "text": f"Voce usou **{attack_profile['label']}**, causou {damage_done} de dano{' critico' if critical else ''} e venceu **{event['monster_name']}**.", "damage_taken": 0, "sanity_loss": 1, "victory": True}

        damage_taken = self._incoming_damage(player, event, attack_profile["damage_reduction"])
        return {"event": event, "text": f"Voce usou **{attack_profile['label']}** e causou {damage_done} de dano. **{event['monster_name']}** tem {remaining_hp}/{event['monster_max_hp']} HP. Dano sofrido: {damage_taken}.", "damage_taken": damage_taken, "sanity_loss": 2, "victory": False}

    def _combat_attack_profile(self, player: TreasurePlayer, action: str) -> dict:
        dexterity_bonus = player.dexterity * 2
        if action == "light_attack":
            return {
                "label": "ataque leve",
                "base_damage": max(1, int(player.physical_damage * 0.75) + player.dexterity // 3),
                "hit_chance": player.precision + dexterity_bonus + player.luck // 3 + 10,
                "damage_reduction": 0,
            }
        if action == "heavy_attack":
            return {
                "label": "ataque pesado",
                "base_damage": max(1, int(player.physical_damage * 1.45) + player.dexterity // 5),
                "hit_chance": player.precision + player.dexterity + player.luck // 4 - 18,
                "damage_reduction": 0,
            }
        if action == "skill:guarded_stance":
            return {
                "label": "Postura defensiva",
                "base_damage": max(1, int(player.physical_damage * 0.45) + player.dexterity // 4),
                "hit_chance": player.precision + player.dexterity + 5,
                "damage_reduction": 8 + player.dexterity // 2,
            }
        if action == "skill:quick_focus":
            return {
                "label": "Foco preciso",
                "base_damage": max(1, int(player.physical_damage * 0.95) + player.dexterity // 2),
                "hit_chance": player.precision + dexterity_bonus + player.luck // 2 + 15,
                "damage_reduction": 0,
            }
        if action == "skill:arcane_spark":
            return {
                "label": "Faisca arcana",
                "base_damage": max(1, player.magic_damage + 6 + player.dexterity // 5),
                "hit_chance": player.precision + player.luck // 2 + 8,
                "damage_reduction": 0,
            }
        raise TreasureHuntError("Essa acao de combate nao esta disponivel.")

    def _incoming_damage(self, player: TreasurePlayer, event: dict, damage_reduction: int = 0) -> int:
        return max(0, event["monster_damage"] - player.shield - player.magic_resistance // 3 - damage_reduction)

    def _sanity_pressure_for_action(self, action: str, event: dict) -> int:
        if action == "heavy_attack":
            return 1 + event.get("level", 1) // 12
        if action.startswith("skill:"):
            return 1
        if action == "flee":
            return 3
        return 0

    async def _resolve_exploration_action(self, player: TreasurePlayer, session: TreasureSession, event: dict, action: str) -> dict:
        event_type = event.get("type")
        damage_taken = 0
        sanity_loss = 1 + session.level // 12
        xp_delta = max(2, session.level * 2)
        money_delta = 0
        clue_delta = 0
        loot_item_ids: list[int] = []
        if event_type == "trap":
            avoidance_bonus = 15 if action == "interact" else 0
            check = self._roll_stat_check(player, "destreza", 48 + session.level * 2 - avoidance_bonus)
            avoided = check["success"] or random.randint(1, 100) <= player.dodge + player.luck + avoidance_bonus
            damage_taken = 0 if avoided else 8 + session.level * 3
            sanity_loss += 2
            clue_delta = 1 if avoided else 0
            text = (
                f"Voce percebeu a armadilha a tempo. Teste de destreza: `{check['roll']}/{check['difficulty']}`."
                if avoided
                else f"Uma armadilha rasga a escuridao. Teste de destreza: `{check['roll']}/{check['difficulty']}`. Dano sofrido: {damage_taken}."
            )
        elif event_type == "loot":
            if action == "collect":
                check = self._roll_stat_check(player, "sorte", 44 + session.level)
                money_delta = 15 + session.level * 5
                item = await self._create_loot(player.user_id, session.level, session.biome)
                loot_item_ids.append(item.id)
                clue_delta = 1 if check["success"] else 0
                extra = " Entre os objetos, uma pista faz sentido." if check["success"] else " O brilho toma mais atencao do que deveria."
                text = f"Voce encontrou {money_delta} moedas internas e **{item.name}** ({item.rarity}).{extra}"
            else:
                sanity_loss = 0
                xp_delta = 1
                text = "Voce deixa o brilho para tras e segue sem tocar no tesouro."
        elif event_type == "psychological":
            check = self._roll_stat_check(player, "conhecimento", 50 + session.level * 2)
            sanity_loss += (2 if action == "interact" and check["success"] else 6) + session.level // 5
            clue_delta = 1 if action == "interact" and check["success"] else 0
            text = (
                f"Voce encara a distorcao ate ela recuar. Teste de conhecimento: `{check['roll']}/{check['difficulty']}`."
                if check["success"]
                else f"As paredes sussurram seu nome. Teste de conhecimento: `{check['roll']}/{check['difficulty']}`."
            )
        else:
            check = self._roll_stat_check(player, "percepcao", 42 + session.level * 2)
            clue_delta = 1 if action == "interact" and check["success"] else 0
            sanity_loss += 0 if check["success"] else 2
            text = (
                f"Voce investiga marcas no chao. Teste de percepcao: `{check['roll']}/{check['difficulty']}`."
                if action == "interact"
                else "Voce avanca com cuidado pelo caminho escolhido."
            )
        return {
            "text": text,
            "damage_taken": damage_taken,
            "sanity_loss": sanity_loss,
            "xp_delta": xp_delta,
            "money_delta": money_delta,
            "clue_delta": clue_delta,
            "loot_item_ids": loot_item_ids,
        }

    def _roll_stat_check(self, player: TreasurePlayer, trait: str, difficulty: int) -> dict:
        value = self._trait_value(player, trait)
        roll = random.randint(1, 100) + value
        return {"success": roll >= difficulty, "roll": roll, "difficulty": difficulty, "trait": trait}

    def _trait_value(self, player: TreasurePlayer, trait: str) -> int:
        attribute_name = self.INVESTIGATION_TRAITS.get(trait, "luck")
        value = int(getattr(player, attribute_name, player.luck))
        if trait == "percepcao":
            return value // 5 + player.luck
        return value + player.luck // 2

    def _next_or_final_event(self, session: TreasureSession, *, party_size: int) -> dict:
        next_stage = session.stage_index + 1
        if next_stage >= session.total_stages:
            return {"type": "completed", "text": "A saida aparece entre a neblina. A aventura terminou."}
        return self._path_choice_event(
            level=session.level,
            biome=session.biome,
            stage_index=next_stage,
            total_stages=session.total_stages,
        )

    async def _handle_death(self, player: TreasurePlayer, session: TreasureSession, *, sanity_loss: int) -> GameResult:
        xp_loss = max(10, int(player.xp * 0.08))
        new_xp = max(0, player.xp - xp_loss)
        new_level = max(1, self._level_after_xp(player.level, new_xp))
        death_sanity = max(0, player.sanity - sanity_loss - 10 - session.stage_index * 2)
        await self.repository.delete_items([*session.carried_item_ids, *session.loot_item_ids])
        updated_player = await self.repository.update_player_state(
            user_id=player.user_id,
            hp=max(1, player.max_hp // 2),
            sanity=death_sanity,
            xp_delta=-xp_loss,
            level=new_level,
            deaths_delta=1,
        )
        updated_session = await self.repository.update_session(session=session, status="dead")
        await self.repository.add_history(
            user_id=player.user_id,
            guild_id=session.guild_id,
            session_code=session.code,
            level=session.level,
            biome=session.biome,
            result="dead",
            xp_delta=-xp_loss,
            money_delta=0,
            sanity_delta=death_sanity - player.sanity,
            stages_completed=session.stage_index,
        )
        return GameResult(
            title="Morte",
            description=f"Voce caiu na aventura. XP perdido: {xp_loss}. Itens levados e obtidos foram perdidos.",
            player=updated_player,
            session=updated_session,
        )

    async def _create_loot(self, owner_user_id: int, level: int, biome: str) -> TreasureItem:
        rarity = random.choices(self.RARITIES, weights=[45, 25, 14, 8, 4, 3, 1], k=1)[0]
        slot = random.choice(self.EQUIPMENT_SLOTS)
        cursed = rarity == "amaldicoado" or random.randint(1, 100) <= 3
        value = int((25 + level * 12) * (1 + self.RARITIES.index(rarity) * 0.55))
        return await self.repository.add_item(
            owner_user_id=owner_user_id,
            template_key=f"{biome}_{slot}_{rarity}".replace(" ", "_"),
            name=f"{slot.title()} de {biome.title()}",
            slot=slot,
            rarity=rarity,
            min_level=max(1, level - 2),
            durability=100,
            internal_value=value,
            market_price=max(1, value * 2),
            is_cursed=cursed,
            attributes={"physical_damage": level // 3, "luck": 1 if rarity in {"raro", "epico", "lendario", "ancestral"} else 0},
            effects={"sanity_drain": 2 if cursed else 0},
            status="inventory",
        )

    def _sanity_check(self, player: TreasurePlayer) -> dict:
        sanity = player.sanity
        if sanity >= 70:
            return {"blocked": False, "forced_action": None, "sanity_loss": 0, "text": "", "private_message": None}
        if sanity >= 50:
            chance, message = 10, "Por um instante, a tocha parece respirar."
        elif sanity >= 30:
            chance, message = 22, "Sua mao falha. A realidade escorrega por baixo dos seus dedos."
        elif sanity >= 10:
            chance, message = 35, "Voce ve um tesouro que talvez nunca tenha existido."
        else:
            chance, message = 50, "Algo dentro de voce decide antes que voce consiga pensar."
        if random.randint(1, 100) > chance:
            return {"blocked": False, "forced_action": None, "sanity_loss": 1, "text": "", "private_message": message if sanity < 50 else None}
        if sanity < 10:
            return {"blocked": False, "forced_action": random.choice(["flee", "heavy_attack"]), "sanity_loss": 6, "text": message, "private_message": message}
        if sanity < 30:
            return {"blocked": True, "forced_action": None, "sanity_loss": 5, "text": message, "private_message": message}
        return {"blocked": True, "forced_action": None, "sanity_loss": 3, "text": message, "private_message": message}

    def _describe_event(self, event: dict) -> str:
        event_type = event.get("type")
        if event_type == "choice":
            choices = event.get("choices") or []
            choice_lines = [
                f"**{index + 1}. {choice['label']}**\n"
                f"{choice['description']}\n"
                f"Teste: `{choice.get('trait', 'sorte')}` | Risco: `{choice.get('risk', 1)}`"
                for index, choice in enumerate(choices[:3])
            ]
            return f"**Investigacao**\n{event.get('text')}\n\n" + "\n\n".join(choice_lines)
        if event_type in {"combat", "mini_boss", "boss"}:
            label = {"combat": "Encontro", "mini_boss": "Mini-boss", "boss": "Boss final"}[event_type]
            return f"**{label}: {event['monster_name']}**\nHP: `{event['monster_hp']}/{event['monster_max_hp']}`\nStatus possivel: `{event.get('status') or 'nenhum'}`"
        if event_type == "completed":
            return event["text"]
        if event_type == "failed":
            return event["text"]
        return f"**{event_type.title()}**\n{event.get('text', 'O caminho adiante parece incerto.')}"

    def _event_text(self, event_type: str, biome: str) -> str:
        texts = {
            "trap": f"O {biome} esconde mecanismos antigos sob seus passos.",
            "loot": f"Um brilho impossivel pulsa no {biome}.",
            "psychological": f"No {biome}, as sombras se movem tarde demais.",
            "path": f"Tres marcas no chao sugerem rotas diferentes pelo {biome}.",
        }
        return texts.get(event_type, "Algo aguarda no escuro.")

    def _monster_name(self, biome: str, rank: str) -> str:
        prefix = {"combat": "Servo", "mini_boss": "Arauto", "boss": "Senhor"}[rank]
        return f"{prefix} do {biome.title()}"

    def _stage_count(self, level: int) -> int:
        return min(24, 5 + level // 2)

    def _xp_reward(self, level: int, rank: str) -> int:
        return int((15 + level * 6) * {"combat": 1, "mini_boss": 2, "boss": 4}.get(rank, 1))

    def _money_reward(self, level: int, rank: str) -> int:
        return int((8 + level * 3) * {"combat": 1, "mini_boss": 2, "boss": 4}.get(rank, 1))

    def _level_after_xp(self, current_level: int, xp: int) -> int:
        level = 1
        while xp >= self._xp_required_for_level(level + 1):
            level += 1
        return max(1, level)

    @staticmethod
    def _xp_required_for_level(level: int) -> int:
        return int((level - 1) ** 2 * 120)

    async def _unique_code(self) -> str:
        alphabet = string.ascii_uppercase + string.digits
        for _ in range(10):
            code = "".join(secrets.choice(alphabet) for _ in range(6))
            if await self.repository.get_session_by_code(code) is None:
                return code
        raise TreasureHuntError("Nao consegui gerar um codigo de sessao agora.")
