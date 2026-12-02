import unittest

from main import build_results


class BuildResultsTests(unittest.TestCase):
    def test_identifies_non_followers_and_other_relationships(self):
        following = {
            "alice": "Alice",
            "bob": "Bob",
            "case-sensitive": "CaseSensitive",
            "shared": "Shared",
        }
        followers = {
            "bob": "bOb",
            "case-sensitive": "casesensitive",
            "shared": "Shared",
            "outsider": "Outsider",
        }

        self.assertEqual(
            build_results(following, followers),
            {
                "Not following back": ["Alice"],
                "You don't follow back": ["Outsider"],
                "Mutual": ["Bob", "CaseSensitive", "Shared"],
            },
        )

    def test_comparison_is_case_insensitive_even_when_mapping_keys_are_not_normalized(self):
        following = {"Alice": "Alice"}
        followers = {"alice": "alice"}

        self.assertEqual(
            build_results(following, followers),
            {
                "Not following back": [],
                "You don't follow back": [],
                "Mutual": ["Alice"],
            },
        )


if __name__ == "__main__":
    unittest.main()
