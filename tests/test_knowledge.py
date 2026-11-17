"""Knowledge store, load modes and the readable shortcut text."""

from __future__ import annotations

import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_linux import knowledge as kn  # noqa: E402
from ai_linux.hotkey import readable_trigger  # noqa: E402
from ai_linux.schema import is_big, loading  # noqa: E402

DAY = 86400.0


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "knowledge.json"
        self.k = kn.Knowledge(self.path)

    def test_add_dedupes_and_keeps(self):
        a, _ = self.k.add("I work night shifts")
        b, _ = self.k.add("  i work NIGHT shifts. ", kept=True)
        self.assertEqual(a.id, b.id)
        self.assertEqual([f.text for f in self.k.kept()], ["I work night shifts"])
        self.assertEqual(self.k.learned(), [])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_either_spelling_is_the_same_fact(self):  # 2026-11-08: forgotten by voice, still in Knowledge
        self.k.add("Their favorite colour is blue")
        self.k.add("Their favourite color is blue")
        self.assertEqual(len(self.k.facts()), 1)
        self.assertEqual(self.k.forget("Their favourite colour"), ["Their favorite colour is blue"])
        self.assertEqual(self.k.facts(), [])
        self.assertTrue(kn.grounded("They organise the theatre programme", "I organize the theater program"))
        self.assertNotEqual(kn._key("our hour of flour"), kn._key("or hor of flor"))  # only real word pairs

    def test_too_short_is_refused(self):
        fact, why = self.k.add("hi")
        self.assertIsNone(fact)
        self.assertTrue(why)

    def test_limits(self):
        for i in range(kn.KEPT_MAX):
            self.k.add(f"kept fact number {i}", kept=True)
        fact, why = self.k.add("one kept fact too many", kept=True)
        self.assertIsNone(fact)
        for i in range(kn.LEARNED_MAX + 3):
            self.k.add(f"learned fact number {i}")
        learned = self.k.learned()
        self.assertEqual(len(learned), kn.LEARNED_MAX)
        self.assertEqual(learned[0].text, f"learned fact number {kn.LEARNED_MAX + 2}")  # newest first

    def test_learned_facts_fade(self):
        fact, _ = self.k.add("I like tea")
        now = fact.updated
        self.assertEqual(fact.days_left(now), kn.LEARNED_DAYS)
        self.assertEqual(self.k.facts(now + kn.LEARNED_DAYS * DAY + 1), [])
        self.k.update(fact.id, kept=True)
        self.assertEqual(len(self.k.facts(now + 100 * DAY)), 1)

    def test_forget_best_match(self):
        self.k.add("I live in Pune", kept=True)
        self.k.add("My sister is called Asha")
        self.assertEqual(self.k.forget("forget that I live in Pune"), ["I live in Pune"])
        self.assertEqual(self.k.forget("something unrelated entirely"), [])
        self.assertEqual(len(self.k.facts()), 1)

    def test_prompt_is_capped_and_kept_first(self):
        self.k.add("I prefer short answers")
        self.k.add("I live in Pune", kept=True)
        prompt = self.k.prompt()
        self.assertTrue(prompt.startswith("Facts they keep: I live in Pune."))
        self.assertIn("may be out of date: I prefer short answers.", prompt)
        for i in range(kn.LEARNED_MAX):
            self.k.add(f"a long learned fact {i} " + "x" * 150)
        self.assertLessEqual(len(self.k.prompt()), kn.PROMPT_CHARS + 200)

    def test_two_processes_see_each_other(self):
        other = kn.Knowledge(self.path)
        self.k.add("I use a standing desk", kept=True)
        self.assertEqual([f.text for f in other.kept()], ["I use a standing desk"])

    def test_migrate_about_me(self):
        class S(dict):
            def get(self, k, d=None):
                return super().get(k, d)

            def reset(self, k):
                self.pop(k, None)
        s = S(about_me="I live in Pune. I have a cat.")
        kn.migrate_about_me(s, self.k)
        self.assertEqual([f.text for f in self.k.kept()], ["I live in Pune.", "I have a cat."])
        self.assertNotIn("about_me", s)

    def test_migrate_keeps_what_does_not_fit(self):
        class S(dict):
            def get(self, k, d=None):
                return super().get(k, d)

            def reset(self, k):
                self.pop(k, None)

            def set(self, k, v):
                self[k] = v
        self.k.add("I drink tea", kept=True)  # facts already exist: the old text still moves over
        s = S(about_me="I live in Pune.")
        with mock.patch.object(kn, "KEPT_MAX", 1):
            kn.migrate_about_me(s, self.k)
        self.assertEqual(s["about_me"], "I live in Pune.")  # full: kept, not lost

    def test_the_same_fact_said_two_ways_is_kept_once(self):  # 2026-10-31: "user" and the name kept both
        k = kn.Knowledge(self.path, names=lambda: "Digvijaysing")
        a, _ = k.add("the user is having trouble breathing")
        b, _ = k.add("Digvijaysing is having trouble breathing")
        c, _ = k.add("Digvijaysing is vegan")
        d, _ = k.add("They are vegan")
        self.assertEqual((a.id, c.id, len(k.facts())), (b.id, d.id, 2))
        self.assertEqual(k.forget("They are having trouble breathing"), [b.text])
        self.assertEqual([f.text for f in k.facts()], ["Digvijaysing is vegan"])

    def test_a_fact_stored_twice_is_forgotten_together(self):  # files from before the merge
        k = kn.Knowledge(self.path, names=lambda: "Digvijaysing")
        k.add("Digvijaysing is having trouble breathing")
        b, _ = k.add("They like tea")
        k.update(b.id, text="the user is having trouble breathing")
        k.add("They live in Pune", kept=True)
        self.assertEqual(len(k.forget("trouble breathing")), 2)
        self.assertEqual([f.text for f in k.facts()], ["They live in Pune"])

    def test_a_fact_about_someone_else_is_its_own(self):  # "Their sister is vegan" replaced "They are vegan"
        for mine, theirs in (("They are vegan", "Their sister is vegan"),
                             ("The user is vegan", "Their sister is vegan"),
                             ("They have two kids", "Their brother has two kids"),
                             ("They have a dog named Max", "Their sister has a dog named Max")):
            with tempfile.TemporaryDirectory() as d:
                k = kn.Knowledge(Path(d) / "k.json")
                k.add(mine, kept=True)
                k.add(theirs)
                self.assertEqual(sorted(f.text for f in k.facts()), sorted([mine, theirs]), mine)

    def test_forget_picks_the_fact_that_fits_the_request_best(self):
        for request, gone in (("my sister is vegan", "Their sister is vegan"), ("I'm vegan", "They are vegan")):
            with tempfile.TemporaryDirectory() as d:
                k = kn.Knowledge(Path(d) / "k.json")
                k.add("They are vegan", kept=True)
                k.add("Their sister is vegan", kept=True)
                self.assertEqual(k.forget(request), [gone], request)
        self.k.add("They have a dog named Max", kept=True)
        self.k.add("Their sister has a dog named Max", kept=True)
        self.assertEqual(self.k.forget("Max"), [])  # both have more than was said: ask which
        self.assertEqual(self.k.forget("my sister's dog Max"), [])  # "sister's" isn't "sister": still ask
        self.assertEqual(self.k.forget("my sister has a dog named Max"), ["Their sister has a dog named Max"])

    def test_one_request_never_forgets_several_different_facts(self):  # the model sees every fact verbatim
        for t in ("They live in Pune", "Their sister is Priya", "They like tea"):
            self.k.add(t, kept=True)
        self.assertEqual(self.k.forget("They live in Pune, their sister is Priya and they like tea"), [])
        self.assertEqual(len(self.k.facts()), 3)

    def test_a_newer_opposite_fact_replaces_the_old_one(self):
        a, _ = self.k.add("They don't eat meat")
        b, _ = self.k.add("They eat meat")
        self.assertEqual((a.id, [f.text for f in self.k.facts()]), (b.id, ["They eat meat"]))
        self.k.add("They do not eat meat")
        self.assertEqual([f.text for f in self.k.facts()], ["They do not eat meat"])

    def test_a_vague_forget_with_two_equal_matches_deletes_nothing(self):
        self.k.add("They have a dog named Max", kept=True)
        self.k.add("They have a dog named Rex", kept=True)
        self.assertEqual(self.k.forget("my dog"), [])
        self.assertEqual(len(self.k.facts()), 2)

    def test_forget_matches_the_facts_own_words(self):
        self.k.add("They like tea", kept=True)
        self.k.add("Their sister is Priya", kept=True)
        self.assertEqual(self.k.forget("They like coffee"), [])  # shares only "they": nothing deleted
        self.assertEqual(self.k.forget("their sister"), ["Their sister is Priya"])


class Grounded(unittest.TestCase):
    """A fact the model wants to save must come from what the user said, not from the model's guess."""

    def test_facts_said_are_grounded(self):
        for heard, fact in (("I live in Pune", "They live in Pune"),
                            ("my sister's name is Asha", "Their sister is Asha"),
                            ("I'm allergic to peanuts", "They are allergic to peanuts"),
                            ("I work as a data engineer at Infosys", "The user works as a data engineer at Infosys"),
                            ("call me Dee", "Their name is Dee"),
                            ("I prefer you keep the answers short", "The user prefers short answers"),
                            ("my wife's name is Sneha", "Their wife is Sneha"),
                            ("I have a dog called Max", "They have a dog named Max"),
                            ("my birthday is on March 3rd", "Their birthday is March 3"),
                            ("I usually wake up at 6", "They usually wake up at 6 am"),
                            ("I'm from Nagpur originally", "They are originally from Nagpur"),
                            ("I don't eat meat", "They don't eat meat"),
                            ("I don't eat meat", "They do not eat meat"),
                            ("I have no pets", "They have no pets"),
                            ("No I live in Pune", "They live in Pune"),
                            ("Nope, I'm not vegan", "They are not vegan"),
                            ("I live in Pune, not Mumbai", "They live in Pune"),
                            ("I don't like tea but I love coffee", "They love coffee")):
            self.assertTrue(kn.grounded(fact, heard), (heard, fact))

    def test_guesses_are_not(self):  # misheard fragments, 2026-10-31
        for heard, fact in (("I can breath", "the user is having trouble breathing"),
                            ("I hear you", "Digvijaysing is having trouble breathing"),
                            ("I can read.", "the user is having trouble breathing"),
                            ("Sure I", "the user is having trouble breathing"),
                            ("I can breath", "They have trouble breathing"),
                            ("I can breath", "They have breathing problems"),
                            ("I can sleep", "They have trouble sleeping"),
                            ("I have two kids", "They have two children")):
            self.assertFalse(kn.grounded(fact, heard, ignore={"digvijaysing"}), (heard, fact))

    def test_a_fact_that_turns_round_what_was_said_is_not(self):
        for heard, fact in (("I'm not allergic to peanuts", "They are allergic to peanuts"),
                            ("I don't have a cat", "They have a cat"),
                            ("I never drink coffee", "They drink coffee"),
                            ("I don't like tea but I love coffee", "They like tea"),
                            ("I eat meat", "They don't eat meat"),
                            ("My sister Asha, she doesn't live in Delhi", "Their sister Asha lives in Delhi")):
            self.assertFalse(kn.grounded(fact, heard), (heard, fact))

    def test_the_users_name_is_left_out_however_it_is_written(self):
        self.assertTrue(kn.grounded("Mary-Jane is vegan", "I'm vegan", ignore={"Mary-Jane"}))
        self.assertTrue(kn.grounded("Mary Jane O'Neil is vegan", "I'm vegan", ignore={"Mary Jane O'Neil"}))


class LoadModes(unittest.TestCase):
    def test_speed_to_engine_values(self):
        self.assertEqual(loading("efficient"), {"big_model_policy": "on_demand", "ollama_keep_alive": "2m"})
        self.assertEqual(loading("auto"), {"big_model_policy": "on_demand", "ollama_keep_alive": "30m"})
        self.assertEqual(loading("full"), {"big_model_policy": "instant", "ollama_keep_alive": "30m"})

    def test_is_big(self):
        self.assertTrue(is_big("Waking up the big model"))
        self.assertFalse(is_big(""))


class Shortcut(unittest.TestCase):
    def test_readable_trigger(self):
        self.assertEqual(readable_trigger("Press <Alt><Super>space"), "Press Alt+Super+Space")
        self.assertEqual(readable_trigger(""), "")


if __name__ == "__main__":
    unittest.main()
