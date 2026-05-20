from __future__ import annotations

from dataclasses import dataclass
import random
from datetime import UTC, datetime

from bot.models.economy_account import EconomyAccount
from bot.repositories.demonic_bet_repository import DemonicBetRepository
from bot.services.economy.economy_service import EconomyService


class InvalidDemonicBetError(Exception):
    pass


class DemonicBetCooldownError(Exception):
    def __init__(self, retry_at: int) -> None:
        super().__init__("Demonic bet is on cooldown.")
        self.retry_at = retry_at


@dataclass(frozen=True, slots=True)
class DemonicBetOption:
    key: str
    label: str


@dataclass(frozen=True, slots=True)
class DemonicBetSlip:
    sport: str
    event: str
    market: str
    options: tuple[DemonicBetOption, DemonicBetOption, DemonicBetOption]
    correct_option_key: str

    @property
    def correct_option(self) -> DemonicBetOption:
        return next(option for option in self.options if option.key == self.correct_option_key)


@dataclass(frozen=True, slots=True)
class RouletteOutcome:
    label: str
    numerator: int
    denominator: int
    weight: int

    def calculate(self, amount: int) -> int:
        return (amount * self.numerator + self.denominator - 1) // self.denominator


@dataclass(frozen=True, slots=True)
class DemonicBetResult:
    slip: DemonicBetSlip
    selected_option: DemonicBetOption
    amount: int
    won_prediction: bool
    roulette_name: str
    roulette_outcome: RouletteOutcome
    payout: int
    total_loss: int
    additional_loss: int
    balance_after: int


class DemonicBetService:
    COOLDOWN_SECONDS = 60 * 60
    MIN_BET = 1
    BLESSED_ROULETTE = (
        RouletteOutcome("1,5x", 3, 2, 45),
        RouletteOutcome("2,5x", 5, 2, 30),
        RouletteOutcome("3x", 3, 1, 20),
        RouletteOutcome("6x", 6, 1, 5),
    )
    DEMONIC_ROULETTE = (
        RouletteOutcome("1x", 1, 1, 45),
        RouletteOutcome("1,5x", 3, 2, 30),
        RouletteOutcome("2x", 2, 1, 18),
        RouletteOutcome("3x", 3, 1, 7),
    )
    SPORTS_MARKETS = (
        ("Futebol", "Atlético Aurora x União Serrana", "Resultado final", ("Atlético Aurora", "Empate", "União Serrana")),
        ("Futebol", "Real Vale x Ferroviária Norte", "Total de gols", ("Menos de 2,5", "Exatamente 3", "Mais de 3,5")),
        ("Futebol", "Porto Estelar x Vila Rubra", "Primeiro time a marcar", ("Porto Estelar", "Nenhum gol", "Vila Rubra")),
        ("Futebol", "Lobos FC x Catedral SC", "Ambos marcam?", ("Sim", "Não", "Só no segundo tempo")),
        ("Futebol", "Oceano Azul x Montanha Verde", "Total de escanteios", ("0 a 6", "7 a 10", "11 ou mais")),
        ("Basquete", "Titãs do Oeste x Falcões do Leste", "Vencedor da partida", ("Titãs do Oeste", "Prorrogação sem vencedor", "Falcões do Leste")),
        ("Basquete", "Dragões x Meteoros", "Total de pontos", ("Menos de 185", "185 a 214", "215 ou mais")),
        ("Basquete", "Raptors da Serra x Vikings", "Primeiro quarto", ("Casa vence", "Empate", "Visitante vence")),
        ("Tênis", "Luna Martins x Eva Costa", "Vencedora do jogo", ("Luna Martins", "Tie-break decisivo", "Eva Costa")),
        ("Tênis", "Rafael Prado x Kenji Mora", "Total de sets", ("2 sets", "3 sets", "Desistência")),
        ("Vôlei", "Praia Norte x Central Minas", "Vencedor", ("Praia Norte", "Quinto set", "Central Minas")),
        ("Vôlei", "Cometas x Panteras", "Total de sets", ("3 sets", "4 sets", "5 sets")),
        ("MMA", "Davi Rocha x Igor Nunes", "Método de vitória", ("Nocaute", "Finalização", "Decisão")),
        ("Boxe", "Mateo Silva x Noah Reis", "Resultado", ("Silva por pontos", "Empate", "Reis por KO")),
        ("Corrida", "Grande Prêmio das Dunas", "Vencedor", ("Carro Azul", "Carro Verde", "Carro Vermelho")),
        ("Corrida", "Sprint Noturna", "Safety car?", ("Sim", "Não", "Só na volta final")),
        ("E-sports", "Cyber Wolves x Neon Kings", "Mapa 1", ("Cyber Wolves", "Overtime", "Neon Kings")),
        ("E-sports", "Pixel Storm x Byte Force", "Total de mapas", ("2 mapas", "3 mapas", "Cancelado")),
        ("Beisebol", "Tubarões x Corvos", "Total de corridas", ("0 a 5", "6 a 9", "10 ou mais")),
        ("Hóquei", "Glaciais x Ursos", "Resultado no tempo normal", ("Glaciais", "Empate", "Ursos")),
    )

    def __init__(
        self,
        *,
        repository: DemonicBetRepository,
        economy_service: EconomyService,
    ) -> None:
        self.repository = repository
        self.economy_service = economy_service

    async def create_slip(self, guild_id: int, user_id: int, amount: int) -> DemonicBetSlip:
        if amount < self.MIN_BET:
            raise InvalidDemonicBetError("A aposta precisa ser maior que zero.")

        profile = await self.repository.ensure_profile(guild_id, user_id)
        now = int(datetime.now(tz=UTC).timestamp())
        if profile["last_bet_at"] is not None:
            retry_at = profile["last_bet_at"] + self.COOLDOWN_SECONDS
            if now < retry_at:
                raise DemonicBetCooldownError(retry_at)

        account = await self.economy_service.get_or_create_account(guild_id, user_id)
        if account.balance < amount:
            raise ValueError("Insufficient balance.")

        sport, event, market, labels = random.choice(self.SPORTS_MARKETS)
        options = tuple(
            DemonicBetOption(key=str(index + 1), label=label)
            for index, label in enumerate(labels)
        )
        correct_option = random.choice(options)
        slip = DemonicBetSlip(
            sport=sport,
            event=event,
            market=market,
            options=options,  # type: ignore[arg-type]
            correct_option_key=correct_option.key,
        )
        await self.repository.update_last_bet_at(guild_id, user_id, now)
        return slip

    async def place_stake(
        self,
        *,
        guild_id: int,
        user_id: int,
        amount: int,
        description: str,
    ) -> EconomyAccount:
        await self.economy_service.spend_user_balance(
            guild_id=guild_id,
            user_id=user_id,
            amount=amount,
            source="demonic_bet_stake",
            description=description,
        )
        return await self.economy_service.get_or_create_account(guild_id, user_id)

    async def settle_staked_bet(
        self,
        *,
        guild_id: int,
        user_id: int,
        slip: DemonicBetSlip,
        selected_option_key: str,
        amount: int,
    ) -> DemonicBetResult:
        selected_option = self.get_option(slip, selected_option_key)
        won_prediction = selected_option.key == slip.correct_option_key
        if won_prediction:
            roulette_outcome = self._roll(self.BLESSED_ROULETTE)
            payout = roulette_outcome.calculate(amount)
            account = await self.economy_service.reward_user(
                guild_id=guild_id,
                user_id=user_id,
                amount=payout,
                source="demonic_bet_blessed",
                description=f"Roleta Abencoada ({roulette_outcome.label}) na Betdemoniaca.",
            )
            return DemonicBetResult(
                slip=slip,
                selected_option=selected_option,
                amount=amount,
                won_prediction=True,
                roulette_name="Roleta Abençoada",
                roulette_outcome=roulette_outcome,
                payout=payout,
                total_loss=0,
                additional_loss=0,
                balance_after=account.balance,
            )

        roulette_outcome = self._roll(self.DEMONIC_ROULETTE)
        total_loss = roulette_outcome.calculate(amount)
        additional_loss = max(0, total_loss - amount)
        account = await self.economy_service.get_or_create_account(guild_id, user_id)
        charged_additional_loss = min(account.balance, additional_loss)
        if charged_additional_loss > 0:
            account = await self.economy_service.spend_user_balance(
                guild_id=guild_id,
                user_id=user_id,
                amount=charged_additional_loss,
                source="demonic_bet_demonic",
                description=f"Roleta Demoniaca ({roulette_outcome.label}) na Betdemoniaca.",
            )

        return DemonicBetResult(
            slip=slip,
            selected_option=selected_option,
            amount=amount,
            won_prediction=False,
            roulette_name="Roleta Demoníaca",
            roulette_outcome=roulette_outcome,
            payout=0,
            total_loss=amount + charged_additional_loss,
            additional_loss=charged_additional_loss,
            balance_after=account.balance,
        )

    @staticmethod
    def get_option(slip: DemonicBetSlip, selected_option_key: str) -> DemonicBetOption:
        selected_option = next(
            (option for option in slip.options if option.key == selected_option_key),
            None,
        )
        if selected_option is None:
            raise InvalidDemonicBetError("Opcao de aposta invalida.")
        return selected_option

    @staticmethod
    def _roll(outcomes: tuple[RouletteOutcome, ...]) -> RouletteOutcome:
        return random.choices(outcomes, weights=[outcome.weight for outcome in outcomes], k=1)[0]
