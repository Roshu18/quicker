import unittest

from quicker.observation import ObservedElement, OutputBudget, SnapshotStore


def element(key: str, description: str) -> ObservedElement:
    return ObservedElement(stable_key=key, description=description, target=key)


class SnapshotStoreTest(unittest.TestCase):
    def test_first_observation_is_full(self) -> None:
        store = SnapshotStore("w")
        self.assertEqual(store.observe([element("a", "btn Send")], wants_full=False), "w1 btn Send")

    def test_unchanged_observation_is_one_character(self) -> None:
        store = SnapshotStore("")
        store.observe([element("a", "btn Send")], wants_full=False)
        self.assertEqual(store.observe([element("a", "btn Send")], wants_full=False), "=")

    def test_delta_lists_added_changed_and_removed(self) -> None:
        store = SnapshotStore("")
        store.observe([element("a", "edit To"), element("b", "btn Old")], wants_full=False)
        delta = store.observe([element("a", "edit To =bob"), element("c", "btn New")], wants_full=False)
        self.assertEqual(delta, "-2\n+1 edit To =bob\n+3 btn New")

    def test_refs_stay_stable_and_resolve_targets(self) -> None:
        store = SnapshotStore("")
        store.observe([element("a", "btn A")], wants_full=False)
        store.observe([element("b", "btn B"), element("a", "btn A")], wants_full=False)
        self.assertEqual(store.find_target("1"), "a")


class OutputBudgetTest(unittest.TestCase):
    def test_long_output_is_cut_and_retrievable(self) -> None:
        budget = OutputBudget(limit_in_characters=20)
        text = "\n".join(f"line {number}" for number in range(10))
        cut = budget.fit(text)
        self.assertIn("more 1", cut)
        self.assertTrue(budget.take_overflow(1).startswith("line"))


if __name__ == "__main__":
    unittest.main()
