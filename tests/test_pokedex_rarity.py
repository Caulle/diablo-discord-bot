import unittest

from bot.services.pokemon.pokedex_service import PokedexService


class PokedexRarityTests(unittest.TestCase):
    def test_classifies_special_species_before_capture_rate(self):
        self.assertEqual(
            PokedexService._classify_rarity(
                {"capture_rate": 45, "is_legendary": False, "is_mythical": True}
            ),
            "mythical",
        )
        self.assertEqual(
            PokedexService._classify_rarity(
                {"capture_rate": 45, "is_legendary": True, "is_mythical": False}
            ),
            "legendary",
        )

    def test_classifies_by_capture_rate(self):
        cases = [
            (255, "common"),
            (151, "common"),
            (150, "uncommon"),
            (91, "uncommon"),
            (90, "rare"),
            (31, "rare"),
            (30, "ultra_rare"),
            (3, "ultra_rare"),
        ]
        for capture_rate, expected in cases:
            with self.subTest(capture_rate=capture_rate):
                self.assertEqual(
                    PokedexService._classify_rarity(
                        {"capture_rate": capture_rate, "is_legendary": False, "is_mythical": False}
                    ),
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
